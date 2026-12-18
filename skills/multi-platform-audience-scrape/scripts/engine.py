"""多平台采集引擎：断点续跑 / 单站隔离 / 限速 / 心跳。"""

from __future__ import annotations

import sys
import json
import os
import random
import re
import shutil
import sqlite3
import time
import traceback
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Any, Callable, Iterable



# ---- 路径与环境（可通过环境变量覆盖，便于在不同机器/目录复用） ----
VERSION = "0.3.6-rc.2"
ROOT = Path(__file__).resolve().parent
from envpaths import data_dir
from page_checks import RiskControlError, check_risk, detect_risk, data_response_blocked
DATA = data_dir()
DATA.mkdir(parents=True, exist_ok=True)
DB_PATH = DATA / "scrape.db"
STATUS_PATH = DATA / "status.json"
LOG_PATH = DATA / "engine.log"

def _locate_browser(kind: str | None = None) -> str:
    """按 SCRAPE_BROWSER / --browser 查找 Chromium 内核浏览器：Chrome → Edge → Chromium 自动探测。"""
    kind = (kind or os.environ.get("SCRAPE_BROWSER") or "auto").strip().lower()
    if kind in ("", "auto"):
        kind = "auto"
    pf = os.environ.get("ProgramFiles", r"C:\Program Files")
    pf86 = os.environ.get("ProgramFiles(x86)", r"C:\Program Files (x86)")
    la = os.environ.get("LOCALAPPDATA", "")
    chrome = [
        os.path.join(pf, "Google", "Chrome", "Application", "chrome.exe"),
        os.path.join(pf86, "Google", "Chrome", "Application", "chrome.exe"),
        os.path.join(la, "Google", "Chrome", "Application", "chrome.exe"),
        "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
        shutil.which("google-chrome"), shutil.which("chrome"), shutil.which("chromium"),
    ]
    edge = [
        os.path.join(pf, "Microsoft", "Edge", "Application", "msedge.exe"),
        os.path.join(pf86, "Microsoft", "Edge", "Application", "msedge.exe"),
        os.path.join(la, "Microsoft", "Edge", "Application", "msedge.exe"),
        "/Applications/Microsoft Edge.app/Contents/MacOS/Microsoft Edge",
        shutil.which("microsoft-edge"), shutil.which("msedge"), shutil.which("microsoft-edge-stable"),
    ]
    cands: list[str] = []
    if kind in ("auto", "chrome"):
        cands += chrome
    if kind in ("auto", "edge", "msedge"):
        cands += edge
    if kind == "chromium":
        cands += [shutil.which("chromium"), shutil.which("chromium-browser"), shutil.which("chromium.exe")]
    for c in cands:
        if c and os.path.isfile(c):
            return c
    return ""


CHROME = os.environ.get("SCRAPE_CHROME", "").strip() or _locate_browser()
if not CHROME:
    CHROME = r"C:\Program Files\Google\Chrome\Application\chrome.exe"
BROWSER_PROCESS = os.path.basename(CHROME).lower()
def _default_profile_dir() -> str:
    """默认用工作流自己的独立 profile（不再默认指向日常 Chrome/Edge 的 User Data）。"""
    la = os.environ.get("LOCALAPPDATA", "")
    if os.name == "nt" and la:
        return os.path.join(la, "comment-data-collection-workflow", "trial-browser")
    home = Path.home()
    if sys.platform == "darwin":
        return str(home / "Library" / "Application Support" / "comment-data-collection-workflow" / "trial-browser")
    return str(home / ".local" / "share" / "comment-data-collection-workflow" / "trial-browser")


PROFILE = _default_profile_dir()


def configure_browser(browser: str | None = None, profile: str | None = None) -> None:
    """在 ensure_chrome 之前应用 --browser。browser 可为 auto|chrome|edge|chromium|<exe 路径>。"""
    global CHROME, BROWSER_PROCESS, PROFILE
    choice = (profile or os.environ.get("SCRAPE_PROFILE") or "").strip()
    if choice:
        folder = Path(os.path.expandvars(choice)).expanduser().absolute()
        if folder.is_symlink() or (folder.exists() and not folder.is_dir()):
            raise RuntimeError("专用浏览器目录不可用。")
        folder = folder.resolve()
        # 明确拒绝日常浏览器目录，避免附加到已有的普通用户会话。
        normalized = folder.as_posix().lower().rstrip("/")
        common = ("/google/chrome/user data", "/microsoft/edge/user data", "/chromium/user data",
                  "/.config/google-chrome", "/.config/chromium", "/.config/microsoft-edge",
                  "/library/application support/google/chrome", "/library/application support/microsoft edge",
                  "/library/application support/chromium")
        if (folder == Path.home() or folder.parent == folder or folder.name.lower() == "default"
                or any(v + "/" in normalized + "/" for v in common)):
            raise RuntimeError("请使用独立工作流目录，不能使用日常浏览器目录。")
        if folder.is_dir() and any(folder.iterdir()):
            known = folder in (Path(_default_profile_dir()).resolve(),
                               Path(_default_profile_dir()).with_name("browser-profile").resolve())
            if not (known or (folder / ".comment-workflow").is_file() or (folder / "DevToolsActivePort").is_file()
                    or (folder / "Local State").is_file()):
                raise RuntimeError("该非空目录无法确认为浏览器专用目录。")
        PROFILE = str(folder)
    if browser:
        b = browser.strip()
        path = b if os.path.isfile(b) else _locate_browser(b)
        if not path:
            raise RuntimeError(f"找不到浏览器: {b}（请装 Chrome/Edge，或用 --browser 传 msedge.exe 的完整路径）")
        CHROME = path
        BROWSER_PROCESS = os.path.basename(path).lower()

LOGIN_KEYS = {
    "douyin": (["sessionid"], "https://www.douyin.com"),
    "weibo": (["SUB"], "https://weibo.com"),
    "zhihu": (["z_c0"], "https://www.zhihu.com"),
    "xhs": (["web_session"], "https://www.xiaohongshu.com"),
    "bili": (["SESSDATA"], "https://www.bilibili.com"),
    "kuaishou": (["kuaishou.server.webday7_st"], "https://www.kuaishou.com"),
    "toutiao": (["sessionid"], "https://www.toutiao.com"),
    "tieba": (["BDUSS"], "https://tieba.baidu.com"),
}


def esc(value: Any, limit: int = 120) -> str:
    return str(value).encode("unicode_escape").decode("ascii")[:limit]


def now() -> str:
    return datetime.now().strftime("%Y-%m-%d %H:%M:%S")


class Log:
    def __init__(self) -> None:
        self.fh = open(LOG_PATH, "a", encoding="utf-8")

    def write(self, level: str, platform: str, message: str) -> None:
        line = f"{now()}\t{level}\t{platform}\t{message}"
        self.fh.write(line + "\n")
        self.fh.flush()
        print(f"{now()} {level} {platform} {message}"[:220], flush=True)

    def info(self, platform: str, message: str) -> None:
        self.write("INFO", platform, message)

    def warn(self, platform: str, message: str) -> None:
        self.write("WARN", platform, message)

    def error(self, platform: str, message: str) -> None:
        self.write("ERROR", platform, message)


@dataclass
class State:
    platforms: dict[str, dict] = field(default_factory=dict)
    started_at: str = field(default_factory=now)

    def slot(self, platform: str) -> dict:
        return self.platforms.setdefault(
            platform,
            {
                "state": "idle",
                "items_done": 0,
                "items_failed": 0,
                "comments": 0,
                "current": "",
                "last_ok": "",
                "last_error": "",
                "paused_reason": "",
            },
        )

    def dump(self) -> None:
        payload = {"version": VERSION, "updated_at": now(), "started_at": self.started_at, "platforms": self.platforms}
        tmp = STATUS_PATH.with_suffix(".tmp")
        tmp.write_text(json.dumps(payload, ensure_ascii=False, indent=1), encoding="utf-8")
        tmp.replace(STATUS_PATH)


class Store:
    def __init__(self, path: Path = DB_PATH, *, save_region: bool = False, save_names: bool = False) -> None:
        self.save_names = save_names
        self.save_region = save_region
        self.con = sqlite3.connect(path, check_same_thread=False)
        self.con.row_factory = sqlite3.Row
        self.con.executescript(
            """
            CREATE TABLE IF NOT EXISTS items(
                platform TEXT, item_id TEXT, keyword TEXT, title TEXT, author TEXT,
                url TEXT, comments_done INTEGER DEFAULT 0, status TEXT DEFAULT 'pending',
                created_at TEXT, updated_at TEXT, PRIMARY KEY(platform, item_id)
            );
            CREATE TABLE IF NOT EXISTS comments(
                platform TEXT, comment_id TEXT, item_id TEXT, text TEXT, nickname TEXT,
                likes INTEGER, ip TEXT, time TEXT, raw TEXT, PRIMARY KEY(platform, comment_id)
            );
            CREATE TABLE IF NOT EXISTS meta(k TEXT PRIMARY KEY, v TEXT);
            """
        )
        self.con.commit()

    def upsert_item(self, platform: str, item: dict) -> bool:
        cur = self.con.execute(
            "SELECT status FROM items WHERE platform=? AND item_id=?", (platform, item["item_id"])
        )
        row = cur.fetchone()
        if row:
            return False
        self.con.execute(
            "INSERT INTO items(platform,item_id,keyword,title,author,url,created_at,updated_at) VALUES(?,?,?,?,?,?,?,?)",
            (platform, item["item_id"], item.get("keyword", ""), item.get("title", ""),
             item.get("author", "") if self.save_names else "", item.get("url", ""), now(), now()),
        )
        self.con.commit()
        return True

    def pending_items(self, platform: str, keyword: str, limit: int) -> list[sqlite3.Row]:
        return self.con.execute(
            "SELECT * FROM items WHERE platform=? AND keyword=? AND status='pending' ORDER BY created_at LIMIT ?",
            (platform, keyword, limit),
        ).fetchall()

    def count_keyword(self, platform: str, keyword: str) -> int:
        return self.con.execute(
            "SELECT COUNT(*) FROM items WHERE platform=? AND keyword=?", (platform, keyword)
        ).fetchone()[0]

    def pending_total(self, platform: str) -> int:
        return self.con.execute(
            "SELECT COUNT(*) FROM items WHERE platform=? AND status='pending'", (platform,)
        ).fetchone()[0]

    def mark_item(self, platform: str, item_id: str, status: str, comments_done: int = 0) -> None:
        self.con.execute(
            "UPDATE items SET status=?, comments_done=comments_done+?, updated_at=? WHERE platform=? AND item_id=?",
            (status, comments_done, now(), platform, item_id),
        )
        self.con.commit()

    def add_comment(self, platform: str, item_id: str, c: dict) -> bool:
        try:
            if not str(c.get("comment_id") or "").strip():
                return False
            self.con.execute(
                "INSERT OR IGNORE INTO comments(platform,comment_id,item_id,text,nickname,likes,ip,time,raw) VALUES(?,?,?,?,?,?,?,?,?)",
                (platform, c["comment_id"], item_id, c.get("text", ""), c.get("nickname", "") if self.save_names else "",
                 c.get("likes", 0), str(c.get("ip") or "") if self.save_region else "", c.get("time", ""),
                 "{}"),
            )
            added = self.con.execute("SELECT changes()").fetchone()[0]
            self.con.commit()
            return bool(added)
        except Exception:
            self.con.rollback()
            raise

    def count(self, table: str, platform: str) -> int:
        return self.con.execute(f"SELECT COUNT(*) FROM {table} WHERE platform=?", (platform,)).fetchone()[0]

    def all_items(self, platform: str) -> list[sqlite3.Row]:
        return self.con.execute("SELECT * FROM items WHERE platform=?", (platform,)).fetchall()


class Pacer:
    """每平台独立限速：最小间隔 + 抖动 + 每小时上限。"""

    def __init__(self, min_gap: float, max_gap: float, per_hour: int) -> None:
        self.min_gap = min_gap
        self.max_gap = max_gap
        self.per_hour = per_hour
        self.stamps: list[float] = []

    def wait(self, sleep=time.sleep) -> None:
        now_ts = time.time()
        self.stamps = [s for s in self.stamps if now_ts - s < 3600]
        if len(self.stamps) >= self.per_hour:
            sleep_for = 3600 - (now_ts - self.stamps[0]) + 2
            sleep(max(sleep_for, 1))
            self.stamps = [s for s in self.stamps if time.time() - s < 3600]
        gap = random.uniform(self.min_gap, self.max_gap)
        sleep(gap)
        self.stamps.append(time.time())


def _trial_endpoint():
    """只识别专用目录的临时调试实例，不附加到第三方已有调试端口。"""
    import http.client
    try:
        lines = (Path(PROFILE) / "DevToolsActivePort").read_text(encoding="ascii").splitlines()
        port = int(lines[0])
        if not (1024 <= port <= 65535) or not re.fullmatch(r"/devtools/browser/[a-zA-Z0-9-]+", lines[1]):
            return None
        endpoint = f"ws://127.0.0.1:{port}{lines[1]}"
        conn = http.client.HTTPConnection("127.0.0.1", port, timeout=1)
        try:
            conn.request("GET", "/json/version")
            resp = conn.getresponse()
            if resp.status == 200 and json.loads(resp.read(65536)).get("webSocketDebuggerUrl") == endpoint:
                return endpoint
        finally:
            conn.close()
    except (OSError, ValueError, IndexError, AttributeError, http.client.HTTPException):
        pass
    return None


def ensure_chrome(log: Log) -> Any:
    """只在本机专用试用目录打开浏览器。"""
    import subprocess
    from patchright.sync_api import sync_playwright
    folder = Path(PROFILE)
    if folder.is_symlink():
        raise RuntimeError("专用目录指向了别处，已停止。")
    requested = os.environ.get("SCRAPE_CDP", "").strip().rstrip("/")
    if requested:
        m = re.fullmatch(r"http://(?:127[.]0[.]0[.]1|localhost):([0-9]{1,5})", requested)
        if not m:
            raise RuntimeError("SCRAPE_CDP 只接受本机回环 HTTP 地址和专用端口。")
    endpoint = _trial_endpoint()
    if requested and (not endpoint or not endpoint.startswith("ws://127.0.0.1:" + str(int(m.group(1))) + "/")):
        raise RuntimeError("指定的本机端口与专用目录下的活动浏览器不匹配。请退出该配置并用专用窗口重新登录。")
    if not endpoint:
        if not os.path.isfile(CHROME):
            raise RuntimeError("未找到浏览器，请检查 Chrome、Edge 或 Chromium。")
        folder.mkdir(parents=True, exist_ok=True, mode=0o700)
        (folder / ".comment-workflow").touch(exist_ok=True)
        log.info("chrome", "正在启动工作流专用窗口")
        subprocess.Popen(
            [CHROME, "--remote-debugging-port=0", "--remote-debugging-address=127.0.0.1",
             f"--user-data-dir={PROFILE}", "--no-first-run", "--no-default-browser-check", "about:blank"],
            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        for _ in range(40):
            time.sleep(0.5)
            endpoint = _trial_endpoint()
            if endpoint:
                break
    if not endpoint:
        raise RuntimeError("无法确认试用窗口。请关闭试用的独立浏览器窗口后重试。")
    pw = sync_playwright().start()
    try:
        browser = pw.chromium.connect_over_cdp(endpoint, timeout=15000)
    except Exception:
        pw.stop()
        raise RuntimeError("无法连接试用窗口。请关闭试用窗口后重试。") from None
    log.info("chrome", "已连接试用专用窗口")
    return browser


class Capturer:
    """在页面上下文里收集匹配的 JSON 响应。"""

    def __init__(self, page: Any, pattern: str) -> None:
        self.page = page
        self.pattern = re.compile(pattern)
        self.payloads: list[dict] = []
        page.on("response", self._on_response)

    def _on_response(self, resp: Any) -> None:
        try:
            from urllib.parse import urlsplit
            if self.pattern.search(urlsplit(resp.url).path):
                if data_response_blocked(self.page, resp):
                    return
                data = resp.json()
                if isinstance(data, (dict, list)):
                    self.payloads.append(data)
        except Exception:
            return

    def drain(self) -> list[dict]:
        check_risk(self.page)
        out, self.payloads = self.payloads, []
        return out


def scroll(page: Any, times: int = 4, step: int = 1600, wait: float = 1.3, x: int = 1200, y: int = 500) -> None:
    page.mouse.move(x, y)
    for _ in range(times):
        check_risk(page)
        page.mouse.wheel(0, step)
        page.wait_for_timeout(int(wait * 1000))
    check_risk(page)


HOME_URLS = {
    "douyin": "https://www.douyin.com/jingxuan",
    "weibo": "https://weibo.com/",
    "bili": "https://www.bilibili.com/",
    "zhihu": "https://www.zhihu.com/",
    "xhs": "https://www.xiaohongshu.com/explore",
    "kuaishou": "https://www.kuaishou.com/new-reco",
    "toutiao": "https://www.toutiao.com/",
    "tieba": "https://tieba.baidu.com/",
}


def ensure_home_pages(browser: Any, platforms: list[str]) -> dict[str, Any]:
    """每个平台保留一个常驻页面，维持登录态，不参与采集。"""
    ctx = browser.contexts[0]
    homes: dict[str, Any] = {}
    for platform in platforms:
        url = HOME_URLS.get(platform)
        if not url:
            continue
        found = None
        for page in ctx.pages:
            try:
                if page.url.rstrip("/") == url.rstrip("/"):
                    found = page
                    break
            except Exception:
                continue
        if found is None:
            found = ctx.new_page()
            try:
                found.goto(url, wait_until="domcontentloaded", timeout=45000)
                found.wait_for_timeout(1500)
            except Exception:
                pass
        homes[platform] = found
    return homes


def check_login(browser: Any, platform: str) -> bool:
    keys, url = LOGIN_KEYS[platform]
    cookies = browser.contexts[0].cookies(url)
    names = {c["name"] for c in cookies}
    return all(k in names for k in keys)
