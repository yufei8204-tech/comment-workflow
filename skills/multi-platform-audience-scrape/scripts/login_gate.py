# -*- coding: utf-8 -*-
"""登录门（Login Gate）：打开平台首页 → 用户在 Chrome/Edge 里登录 → 用户回复「已登录」→ check → 才开跑。

推荐流程（Agent 必须停下等用户消息）：
  1) python login_gate.py open --platforms bili
     - 连上 / 拉起 Chrome/Edge/Chromium，为每个平台打开首页（如果已有常驻首页就复用）
     - 打印 已登录 / 未登录；把「请登录」话术发给用户
     - **本轮到此为止**：不要调用 run.py，等用户回复「已登录」
  2) 用户回复「已登录」后：python login_gate.py check --platforms bili
     - exit 0 且 ALL_LOGIN_OK → 可以进入 容量估算 → 启动采集
     - 有 MISSING_LOGIN → 把缺的站告诉用户继续登录，继续等用户回复
  3) 可选自动轮询：python login_gate.py open --platforms bili --wait 1800  （每 10s 检查，全是 0 退出）

说明：仅按 cookie 名判断登录迹象，不保存或打印其值。
登录态在用户自己的浏览器 profile（Chrome/Edge）里；绝不把 profile、cookie、scrape.db 发给别人。
"""
import argparse
import os
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)
# 未指定数据目录时，落在当前工作目录的 scrape-data/（不会写 skill 包内）
if not os.environ.get("SCRAPE_DATA_DIR"):
    os.environ["SCRAPE_DATA_DIR"] = os.path.join(os.getcwd(), "scrape-data")

DEFAULT_PLATFORMS = ["douyin", "weibo", "bili", "zhihu", "xhs", "kuaishou", "toutiao", "tieba"]
LABEL = {
    "douyin": "抖音", "weibo": "微博", "bili": "B站", "zhihu": "知乎", "xhs": "小红书",
    "kuaishou": "快手", "toutiao": "今日头条", "tieba": "百度贴吧",
}


class _ConsoleLog:
    def info(self, platform, message):
        print(f"[{platform}] {message}")

    def warn(self, platform, message):
        print(f"[{platform}] WARN {message}")

    def error(self, platform, message):
        print(f"[{platform}] ERROR {message}")


def _parse_platforms(text):
    if not text or not text.strip():
        raise SystemExit("请指定试用平台")
    chosen = [x.strip() for x in text.split(",") if x.strip()]
    if not chosen:
        raise SystemExit("请指定试用平台")
    allowed = set(DEFAULT_PLATFORMS)
    bad = [x for x in chosen if x not in allowed]
    if bad:
        raise SystemExit(f"未知平台: {bad}；可选: {','.join(DEFAULT_PLATFORMS)}")
    return chosen


def _status(browser, platforms):
    from engine import LOGIN_KEYS, check_login
    st = {}
    for p in platforms:
        try:
            ok = bool(check_login(browser, p))
        except Exception:
            ok = False
        missing = []
        if not ok:
            try:
                names = {c["name"] for c in browser.contexts[0].cookies(LOGIN_KEYS[p][1])}
                missing = [k for k in LOGIN_KEYS[p][0] if k not in names]
            except Exception:
                missing = LOGIN_KEYS[p][0]
        st[p] = {"ok": ok, "missing": missing}
    return st


def _print_status(st, platforms):
    from engine import HOME_URLS
    print("=" * 72)
    for p in platforms:
        mark = "OK  检测到登录迹象" if st[p]["ok"] else "MISS 未检测到登录迹象"
        print(f"  [{mark}] {LABEL.get(p, p):<6} {HOME_URLS.get(p, '')}")
    n_ok = sum(1 for p in platforms if st[p]["ok"])
    print(f"  {n_ok}/{len(platforms)} 检测到登录迹象")
    print("=" * 72)
    return n_ok


def _user_message(platforms, st):
    """给 Agent 直接转发给用户的登录话术。"""
    missing = [p for p in platforms if not st[p]["ok"]]
    print("")
    if missing:
        print(">>> 把下面这段话发给用户，然后【结束本轮，等用户回复「已登录」】；现在不要启动 run.py：")
    else:
        print(">>> 检测到登录迹象。发送确认话术，【等用户回复「已登录」/「开始」后再启动 run.py】：")
    print("-" * 72)
    print("已打开以下平台首页（同一浏览器窗口：Chrome/Edge 均可）。请依次扫码 / 短信 / 账号登录：")
    for p in platforms:
        print(f"  - {LABEL.get(p, p)}：{HOME_URLS_GET(p)}" + ("" if st[p]["ok"] else "   ← 待登录"))
    print("全部登录好后，直接回复我一句「已登录」；在你回复之前我不会开始采集。")
    print("请保持浏览器窗口开着；登录完成后不要关闭。若某平台打不开/要验证，请告诉我平台名。")
    print("-" * 72)
    print("")


def HOME_URLS_GET(p):
    from engine import HOME_URLS
    return HOME_URLS.get(p, "")


def _connect():
    from engine import ensure_chrome
    try:
        return ensure_chrome(_ConsoleLog())
    except Exception as exc:  # noqa: BLE001
        raise SystemExit(
            f"无法启动或连接试用窗口：{exc}"
        )


def cmd_open(args):
    from engine import ensure_home_pages
    platforms = args._platforms
    browser = _connect()
    try:
        ensure_home_pages(browser, platforms)  # 复用已有常驻首页，缺的才新开
    except Exception as exc:  # noqa: BLE001
        print(f"打开首页时出现问题: {exc}")
    st = _status(browser, platforms)
    n_ok = _print_status(st, platforms)
    _user_message(platforms, st)
    print("NEXT: 请把上方话术发给用户；**收到用户「已登录」回复之前不得执行 run.py**。")
    print("用户回复「已登录」后，请保持相同的专用目录和浏览器参数，再执行 login_gate.py check --platforms " + ",".join(platforms))
    if args.wait and n_ok < len(platforms):
        deadline = time.time() + args.wait
        while time.time() < deadline and n_ok < len(platforms):
            time.sleep(10)
            st = _status(browser, platforms)
            n_ok = sum(1 for p in platforms if st[p]["ok"])
            print(f"[wait] {time.strftime('%H:%M:%S')} {n_ok}/{len(platforms)} 检测到登录迹象")
        if n_ok == len(platforms):
            print("ALL_LOGIN_OK " + f"{n_ok}/{len(platforms)}")
            return 0
        print("WAIT_TIMEOUT " + f"{n_ok}/{len(platforms)}")
        return 2
    return 0 if n_ok == len(platforms) else 2


def cmd_check(args):
    platforms = args._platforms
    browser = _connect()
    st = _status(browser, platforms)
    n_ok = _print_status(st, platforms)
    if n_ok == len(platforms):
        print("ALL_LOGIN_OK " + f"{n_ok}/{len(platforms)}")
        print("NEXT: 仅已核对登录迹象，具体页面是否可访问以实际返回为准。")
        return 0
    print("MISSING_LOGIN " + "、".join(LABEL.get(p, p) for p in platforms if not st[p]["ok"]))
    print("NEXT: 把缺的站告诉用户，请其继续登录；等用户再回「已登录」后再跑 check。")
    return 2


def main():
    ap = argparse.ArgumentParser(allow_abbrev=False, description="登录门：打开平台首页并校验用户登录态")
    ap.add_argument("mode", choices=["open", "check"], help="open=打开首页并发登录话术；check=校验登录态")
    ap.add_argument("--platforms", required=True, help="只填本次授权的平台，英文逗号分隔")
    ap.add_argument("--wait", type=int, default=0, help="仅 open：自动轮询等登录的秒数（0=不等，推荐用户回复后再 check）")
    ap.add_argument("--browser", default="", help="auto|chrome|edge|chromium|<exe路径>；不填自动探测（Chrome→Edge→Chromium）")
    ap.add_argument("--profile", default="", help="仅限自己的独立工作流目录，三步需保持一致")
    args = ap.parse_args()
    from engine import configure_browser
    try:
        configure_browser(args.browser or None, args.profile or None)
    except (RuntimeError, OSError) as exc:
        raise SystemExit(str(exc)) from None
    args._platforms = _parse_platforms(args.platforms)
    rc = cmd_open(args) if args.mode == "open" else cmd_check(args)
    raise SystemExit(rc)


if __name__ == "__main__":
    main()
