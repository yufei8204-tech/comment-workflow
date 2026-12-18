"""采集调度器：多关键词矩阵、断点续跑、单站隔离、限速、心跳。"""

from __future__ import annotations

import argparse
import math
import signal
import sqlite3
import time
from datetime import datetime

from adapters import ADAPTERS
from page_checks import report_transitions, LIMITS
from engine import VERSION, DB_PATH, Log, Pacer, RiskControlError, State, Store, check_login, ensure_chrome, ensure_home_pages, configure_browser

PACING = {
    "douyin": (5, 10, 90),
    "weibo": (3, 6, 150),
    "zhihu": (4, 8, 100),
    "xhs": (8, 15, 30),
    "bili": (3, 6, 150),
    "kuaishou": (8, 15, 60),
    "toutiao": (4, 8, 120),
    "tieba": (5, 10, 100),
}

# 只接受引擎的明确限流标志。网址、验证、拒绝、混合或含义不明的信号一律停站。
TEMPORARY_LIMITS = frozenset(LIMITS)
COOLDOWN_MINUTES = (15, 30, 60)
STOP = {"now": False}


def on_signal(signum: int, frame: object) -> None:
    STOP["now"] = True


def _title_tokens(keyword: str) -> list[str]:
    """标题相关性筛选用：关键词按空格拆 token；较长 token 也加前两字。"""
    toks: set[str] = set()
    for t in (keyword or "").split():
        if t:
            toks.add(t)
            if len(t) >= 4:
                toks.add(t[:2])
    return sorted(x for x in toks if len(x) >= 2)


def parse_args() -> argparse.Namespace:
    ap = argparse.ArgumentParser(allow_abbrev=False)
    ap.add_argument("--version", action="version", version=VERSION)
    ap.add_argument("--platforms", default="")
    ap.add_argument("--keywords", default="")
    ap.add_argument("--items", type=int, default=15, help="每个 平台×关键词 组合的内容配额")
    ap.add_argument("--comments", type=int, default=60, help="每条内容目标评论数")
    ap.add_argument("--minutes", type=float, default=10, help="运行时长上限，0=跑完即止")
    ap.add_argument("--report", action="store_true", help="只打印统计")
    ap.add_argument("--target-total", type=int, default=0, help="达到目标总条数（全部内容+评论，含待采）后自动收尾；0=不限")
    ap.add_argument("--target-done-total", type=int, default=0, help="按「已完成内容+评论」计的目标总条数；达标自动收尾；0=不限")
    ap.add_argument("--target-comments", type=int, default=0, help="独立评论数量目标（按 comments 主键去重计数）；达标自动收尾；0=不限")
    ap.add_argument("--title-filter", choices=["off", "any-token"], default="off", help="标题相关性筛选：off=不过滤（默认）；any-token=标题需含关键词 token（会降召回，先小样本确认）")
    ap.add_argument("--browser", default="", help="auto|chrome|edge|chromium|<exe路径>；不填则自动探测 Chrome→Edge→Chromium")
    ap.add_argument("--profile", default="", help="专用浏览器资料目录")
    ap.add_argument("--save-region", action="store_true", help="保存评论页面公开显示的属地，默认关闭")
    ap.add_argument("--save-names", action="store_true", help="保存内容作者和评论昵称，默认关闭")
    ap.add_argument("--limit-policy", choices=("stop", "cooldown"), default="stop",
                    help="遇到临时限流默认停站。cooldown 允许同站依次等待 15、30、60 分钟，其他访问限制仍停站。")
    ap.add_argument("--max-cooldown-wait", type=float, default=30, metavar="N",
                    help="只剩冷却平台时，下一次可继续仍需超过 N 分钟则提前收尾。默认 30，0 不另设限，仍受 --minutes 限制。")
    args = ap.parse_args()
    if not all(math.isfinite(v) and v >= 0 for v in (args.minutes, args.max_cooldown_wait)):
        ap.error("时间上限必须是非负有限数。")
    if min(args.target_total, args.target_done_total, args.target_comments) < 0:
        ap.error("目标条数不能为负。")
    return args


def report(connection: sqlite3.Connection, state: State) -> None:
    print("== 统计 ==", flush=True)
    seen = list(state.platforms)
    for row in connection.execute("SELECT DISTINCT platform FROM items"):
        if row[0] not in seen:
            seen.append(row[0])
    for platform in seen:
        row = connection.execute(
            "SELECT COUNT(*), SUM(CASE WHEN status='done' THEN 1 ELSE 0 END), SUM(CASE WHEN status='failed' THEN 1 ELSE 0 END) FROM items WHERE platform=?",
            (platform,),
        ).fetchone()
        comments = connection.execute("SELECT COUNT(*) FROM comments WHERE platform=?", (platform,)).fetchone()[0]
        print(f"{platform:8s} items={row[0] or 0:4d} done={row[1] or 0:4d} failed={row[2] or 0:3d} comments={comments:6d}", flush=True)
    zero_rows = connection.execute("SELECT platform, COUNT(*) FROM items WHERE status='done' AND COALESCE(comments_done,0)=0 GROUP BY platform ORDER BY 2 DESC").fetchall()
    if zero_rows:
        print("零评论完成（done 且 comments_done=0）：" + ", ".join(f"{r[0]}={r[1]}" for r in zero_rows), flush=True)


def main() -> None:
    args = parse_args()
    state = State()
    if args.report:
        if not DB_PATH.is_file():
            raise SystemExit("未找到任务数据库，请核对 SCRAPE_DATA_DIR。")
        connection = sqlite3.connect(DB_PATH.resolve().as_uri() + "?mode=ro", uri=True)
        try:
            report(connection, state)
        finally:
            connection.close()
        return

    platforms = [p.strip() for p in args.platforms.split(",") if p.strip()]
    keywords = [k.strip() for k in args.keywords.split(",") if k.strip()]
    if not keywords or not platforms or any(p not in ADAPTERS for p in platforms):
        raise SystemExit("请指定 --platforms 和 --keywords，检查平台代号。")
    if args.items < 1 or args.comments < 1:
        raise SystemExit("每组内容数和每条评论数须为正。")
    try:
        configure_browser(args.browser or None, args.profile or None)
    except Exception as exc:
        print(f"浏览器配置错误: {exc}", flush=True)
        raise SystemExit(2)
    signal.signal(signal.SIGINT, on_signal)
    signal.signal(signal.SIGTERM, on_signal)
    store = Store(save_region=args.save_region, save_names=args.save_names)
    pairs = [(p, k) for p in platforms for k in keywords]
    deadline = time.monotonic() + args.minutes * 60 if args.minutes else None

    log = Log()
    log.info("engine", f"版本 {VERSION} · 启动 pairs={len(pairs)} items={args.items} comments={args.comments} keywords={len(keywords)} target_total={args.target_total} target_done_total={args.target_done_total} target_comments={args.target_comments} title_filter={args.title_filter} limit_policy={args.limit_policy} max_cooldown_wait={args.max_cooldown_wait:g}")

    def total_records():
        return store.con.execute("SELECT COUNT(*) FROM items").fetchone()[0] + store.con.execute("SELECT COUNT(*) FROM comments").fetchone()[0]

    def done_records():
        return store.con.execute("SELECT COUNT(*) FROM items WHERE status='done'").fetchone()[0] + store.con.execute("SELECT COUNT(*) FROM comments").fetchone()[0]

    def comment_records():
        return store.con.execute("SELECT COUNT(*) FROM comments").fetchone()[0]

    initial_comments = comment_records()
    log.info("engine", f"启动时总条数 {total_records()}（done内容+评论 {done_records()}）")

    def interrupted() -> str:
        if STOP["now"]:
            return "用户中止"
        if deadline is not None and time.monotonic() >= deadline:
            return "达到 --minutes 运行时限"
        return ""

    def stop_reason() -> str:
        reason = interrupted()
        if reason:
            return reason
        if args.target_total and total_records() >= args.target_total:
            return "达到内容和评论合计目标（含待采内容）"
        if args.target_done_total and done_records() >= args.target_done_total:
            return "达到已完成内容和评论合计目标"
        if args.target_comments and comment_records() >= args.target_comments:
            return "达到评论目标"
        return ""

    def wait(seconds: float, label: str = "常规节流") -> None:
        start = time.monotonic()
        end = start + seconds
        if deadline is not None:
            end = min(end, deadline)
        heartbeat = start + 60
        while not interrupted():
            now = time.monotonic()
            if now >= end:
                return
            if now >= heartbeat:
                log.info("engine", f"{label}心跳，预计还需 {(end - now) / 60:.1f} 分钟")
                state.dump()
                heartbeat = now + 60
            time.sleep(min(1.0, end - now, heartbeat - now))

    pacers = {p: Pacer(*PACING[p]) for p in platforms}
    paused_until: dict[str, float] = {}
    finished: set[tuple[str, str]] = set()
    zero_search: dict[str, int] = {}

    def pause(platform: str, reason: str) -> None:
        state.slot(platform).update(state="paused", paused_reason=reason, current="")
        log.warn(platform, reason)
        state.dump()

    def transient(p, stage, hit):
        slot = state.slot(p)
        slot["transitions_resolved"] = slot.get("transitions_resolved", 0) + 1
        tag = "LOGIN_TRANSIENT" if hit.code == "LOGIN_REQUIRED" else "PAGE_READY"
        log.info(p, f"{stage} · {tag} · {hit.source} · {hit.rule} · 已自行恢复，继续当前页")

    def handle_limit(platform: str, error: RiskControlError, stage: str) -> None:
        slot = state.slot(platform)
        slot["last_issue"] = {"stage": stage, "code": error.code, "source": error.source,
                              "rule": error.rule, "action": "paused"}
        detail = f"{stage} · {error.summary()}"
        if error.code != "TEMPORARY_LIMIT" or error.rule not in TEMPORARY_LIMITS:
            action = {"LOGIN_REQUIRED": "请在专用窗口核对登录状态",
                      "VERIFICATION": "页面要求人工验证",
                      "DENIED": "请核对访问权限",
                      "HTTP_429": "服务器限制请求频率",
                      "PAGE_UNSTABLE": "页面未能稳定加载",
                      "HTTP_ERROR": "检查服务或网络状态",
                      "RESPONSE_ERROR": "检查数据接口响应格式"}.get(error.code, "请核对页面状态")
            pause(platform, f"{detail} · 暂停该平台，{action}")
            return
        if args.limit_policy == "stop":
            pause(platform, f"{detail} · 按 stop 策略暂停该平台")
            return
        rounds = slot.get("cooldown_rounds", 0)
        if rounds >= len(COOLDOWN_MINUTES):
            pause(platform, f"{detail} · 三轮冷却后仍限流，已停站")
            return
        minutes = COOLDOWN_MINUTES[rounds]
        paused_until[platform] = time.monotonic() + minutes * 60
        slot["last_issue"]["action"] = "cooldown"
        msg = f"{detail} · 第 {rounds + 1} 轮冷却 {minutes} 分钟"
        slot.update(state="cooldown", cooldown_rounds=rounds + 1, paused_reason=msg, current="")
        log.warn(platform, msg)
        state.dump()

    def login_ok(platform: str) -> bool:
        try:
            if check_login(browser, platform):
                return True
            handle_limit(platform, RiskControlError("登录迹象缺失", code="LOGIN_REQUIRED", source="登录检查"), "登录检查")
        except Exception:
            pause(platform, "登录检查异常，已停站")
        return False

    # 续跑前若目标早已达到，直接收尾，不再启动浏览器。
    reason = stop_reason()
    if not reason:
        browser = ensure_chrome(log)
        reason = interrupted()
    if not reason:
        homes = ensure_home_pages(browser, platforms)
        log.info("engine", f"常驻页面 {len(homes)} 个")
        for platform in platforms:
            if interrupted():
                break
            login_ok(platform)

    while not reason:
        for pair_no, (platform, keyword) in enumerate(pairs, 1):
            reason = stop_reason()
            if reason:
                break
            if (platform, keyword) in finished:
                continue
            slot = state.slot(platform)
            if slot["state"] == "paused":
                continue
            if platform in paused_until:
                if paused_until[platform] > time.monotonic():
                    continue
                del paused_until[platform]
                if not login_ok(platform) or interrupted():
                    continue
                slot.update(state="idle", paused_reason="", current="")

            pending = store.pending_items(platform, keyword, 1)
            if not pending:
                have = store.count_keyword(platform, keyword)
                if have >= args.items:
                    finished.add((platform, keyword))
                    continue
                slot["state"] = "searching"
                slot["current"] = "search"
                state.dump()
                try:
                    if interrupted():
                        break
                    with report_transitions(lambda hit: transient(platform, "搜索", hit)):
                        found = ADAPTERS[platform][0](browser, keyword, args.items - have)
                    if args.title_filter == "any-token":
                        toks = _title_tokens(keyword)
                        if toks:
                            before = len(found)
                            found = [it for it in found if any(t in (it.get("title") or "") for t in toks)]
                            log.info(platform, f"任务组合 {pair_no} · 标题相关过滤 {before}→{len(found)}")
                    if found:
                        zero_search[platform] = 0
                    else:
                        zero_search[platform] = zero_search.get(platform, 0) + 1
                        if zero_search[platform] >= 2:
                            log.warn(platform, f"连续 {zero_search[platform]} 个关键词搜索 0 条 → 可能选择器失效、被限流或该词无结果；请人工看搜索首页")
                    added = sum(1 for it in found if store.upsert_item(platform, {**it, "keyword": keyword}))
                    log.info(platform, f"任务组合 {pair_no} · 搜索 {len(found)} 条，新增 {added}")
                except RiskControlError as exc:
                    handle_limit(platform, exc, "搜索")
                    continue
                except Exception as exc:
                    slot["state"] = "paused"
                    slot["paused_reason"] = "搜索失败 " + type(exc).__name__
                    log.error(platform, slot["paused_reason"])
                    state.dump()
                    continue
                pending = store.pending_items(platform, keyword, 1)
                if not pending:
                    finished.add((platform, keyword))
                    continue

            item = pending[0]
            slot["state"] = "running"
            slot["current"] = "processing"
            state.dump()
            reason = stop_reason()
            if reason:
                break
            pacers[platform].wait(sleep=wait)
            reason = stop_reason()
            if reason:
                break
            try:
                with report_transitions(lambda hit: transient(platform, "评论", hit)):
                    comments = ADAPTERS[platform][1](browser, {k: item[k] for k in item.keys()}, args.comments)
                added = sum(1 for c in comments if store.add_comment(platform, item["item_id"], c))
                store.mark_item(platform, item["item_id"], "done", added)
                slot["items_done"] += 1
                slot["comments"] += added
                slot["last_ok"] = datetime.now().strftime("%H:%M:%S")
                log.info(platform, f"新增 {added}（累计 {slot['comments']}）")
            except RiskControlError as exc:
                # 限制下保留 pending，避免把本条当作已完成或永久失败。
                handle_limit(platform, exc, "评论")
                continue
            except Exception as exc:  # noqa: BLE001
                slot["items_failed"] += 1
                slot["last_error"] = type(exc).__name__
                store.mark_item(platform, item["item_id"], "failed")
                log.error(platform, f"记录失败 {slot['last_error']}")
                paused_until[platform] = time.monotonic() + 120
                slot.update(state="backoff", paused_reason="记录出错，暂停两分钟", current="")
            state.dump()

        reason = reason or stop_reason()
        if reason:
            break
        remaining = {p for p, k in pairs if (p, k) not in finished and state.slot(p)["state"] != "paused"}
        if not remaining:
            reason = ("剩余平台已停站" if any(state.slot(p)["state"] == "paused" for p in platforms)
                      else "本轮可处理的任务已结束")
            break
        delay = min(paused_until.get(p, 0) for p in remaining) - time.monotonic()
        if delay <= 0:
            continue
        cooling = all(state.slot(p)["state"] == "cooldown" for p in remaining)
        # 两个浮点时间戳相减可能让恰好 30 或 60 分钟的等待多出不足一微秒。
        if cooling and args.max_cooldown_wait and delay > args.max_cooldown_wait * 60 + 1e-6:
            reason = f"最近可继续的平台仍需等待 {delay / 60:.1f} 分钟，超过 --max-cooldown-wait {args.max_cooldown_wait:g} 分钟"
            break
        wait(delay, "冷却等待" if cooling else "空闲等待")

    for platform in platforms:
        slot = state.slot(platform)
        if slot["state"] != "paused":
            slot.update(state="stopped", current="")
        slot["stop_reason"] = slot["paused_reason"] if slot["state"] == "paused" else reason
        if slot["state"] == "paused":
            log.warn(platform, f"本轮结果 · {slot['stop_reason']} · 新增评论 {slot['comments']}")
    state.dump()
    log.info("engine", f"停止原因：{reason}")
    if (args.target_total and total_records() < args.target_total) or (args.target_done_total and done_records() < args.target_done_total) or (args.target_comments and comment_records() < args.target_comments):
        log.warn("engine", f"运行结束，尚有目标未达成：全部({total_records()}) done+评论({done_records()}) 评论({comment_records()})；target_total={args.target_total} target_done_total={args.target_done_total} target_comments={args.target_comments}。请核对停止原因和授权范围")
    final_comments = comment_records()
    goal = f"，目标 {args.target_comments}，还差 {max(0, args.target_comments-final_comments)}" if args.target_comments else ""
    log.info("engine", f"原有评论 {initial_comments}，本轮新增 {final_comments-initial_comments}，库内累计 {final_comments}{goal}")
    log.info("engine", "结束")
    report(store.con, state)


if __name__ == "__main__":
    main()