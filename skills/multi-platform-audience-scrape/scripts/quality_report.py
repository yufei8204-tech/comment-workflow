# -*- coding: utf-8 -*-
"""有效评论识别 / 数据质量小报告（不修改原始库）。

口径：
  - 去表情（形如 [赞] 的方括号短串）+ 去空白 后，剩余 >=2 字 = substantive（有效评论）。
  - 重复文本：同一平台、规范化后相同的 comments（不同 comment_id）只分组统计，不删。
  - 时间空 / IP 空：只统计，不补。
用法：python quality_report.py [--db path] [--json] [--out-json f] [--out-csv f]
"""
from __future__ import annotations

import argparse
import csv
import json
import re
import sqlite3
import sys
from collections import defaultdict
from pathlib import Path

from envpaths import data_dir

BRACKET = re.compile(r"\[[^\[\]]{1,12}\]")
WS = re.compile(r"\s+")
METRIC_TITLE_RE = re.compile(r"^\s*[\d.,]+\s*[万亿wW]?\s+[\d.,]+\s+\d{1,2}:\d{2}(?::\d{2})?\s*$")


def norm_text(s: str) -> str:
    return WS.sub("", BRACKET.sub("", s or "")).strip()


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--db", default=str(data_dir() / "scrape.db"))
    ap.add_argument("--json", action="store_true")
    ap.add_argument("--out-json", default="")
    ap.add_argument("--out-csv", default="", help="可选：逐条输出 quality flags")
    ap.add_argument("--log", default="", help="engine.log 路径；默认 <db 所在目录>/engine.log，存在才解析错误计数")
    a = ap.parse_args()
    db = Path(a.db)
    if not db.is_file():
        print(f"找不到数据库: {db}", file=sys.stderr)
        return 2
    con = sqlite3.connect(db.resolve().as_uri()+"?mode=ro",uri=True)
    con.row_factory = sqlite3.Row

    rows = list(con.execute("SELECT platform, comment_id, item_id, text, likes, ip, time FROM comments"))
    groups: dict[tuple[str, str], list[int]] = defaultdict(list)
    flags = []
    for i, r in enumerate(rows):
        n = norm_text(r["text"])
        if n:
            groups[(r["platform"], n)].append(i)
    dup_idx = set()
    for idxs in groups.values():
        if len(idxs) > 1:
            dup_idx.update(idxs[1:])

    norm_empty = 0
    substantive = 0
    time_missing = 0
    ip_missing = 0
    for i, r in enumerate(rows):
        n = norm_text(r["text"])
        if not n:
            norm_empty += 1
        if len(n) >= 2:
            substantive += 1
        if not (r["time"] or "").strip():
            time_missing += 1
        if not (r["ip"] or "").strip():
            ip_missing += 1
        flags.append({"platform": r["platform"], "comment_id": r["comment_id"], "item_id": r["item_id"],
                      "substantive": int(len(n) >= 2), "duplicate_text": int(i in dup_idx),
                      "time_missing": int(not (r["time"] or "").strip()),
                      "ip_missing": int(not (r["ip"] or "").strip()), "norm_len": len(n)})

    it = con.execute("SELECT COUNT(*), COALESCE(SUM(status='done'),0), COALESCE(SUM(status='pending'),0), COALESCE(SUM(status='failed'),0) FROM items").fetchone()
    trows = list(con.execute("SELECT platform, item_id, title FROM items"))
    sus = [r for r in trows if METRIC_TITLE_RE.match((r[2] or "").strip())]
    out = {
        "db": db.name,
        "items_total": it[0], "items_done": it[1], "items_pending": it[2], "items_failed": it[3],
        "comments_total": len(rows),
        "comments_unique_id": len({(r["platform"], r["comment_id"]) for r in rows}),
        "comments_norm_empty": norm_empty,
        "comments_substantive": substantive,
        "comments_dup_text_rows": len(dup_idx),
        "comments_dup_text_groups": sum(1 for v in groups.values() if len(v) > 1),
        "comments_time_missing": time_missing,
        "comments_ip_missing": ip_missing,
        "suspicious_metric_title_total": len(sus),
        "suspicious_metric_title_by_platform": {p: sum(1 for x in sus if x[0] == p) for p in sorted({x[0] for x in sus})},
        "empty_title_total": sum(1 for r in trows if not (r[2] or "").strip()),
    }
    zrows = con.execute("SELECT platform, COUNT(*) FROM items WHERE status='done' AND COALESCE(comments_done,0)=0 GROUP BY platform ORDER BY 2 DESC").fetchall()
    frows = con.execute("SELECT platform, COUNT(*) FROM items WHERE status='failed' GROUP BY platform ORDER BY 2 DESC").fetchall()
    out["zero_comment_done_total"] = sum(x[1] for x in zrows)
    out["zero_comment_done_by_platform"] = {k: n for k, n in zrows}
    out["failed_items_by_platform"] = {k: n for k, n in frows}
    con.close()

    # 从 engine.log 聚合错误原因（不推断未记录的原因）
    lpath = Path(a.log) if a.log else Path(a.db).parent / "engine.log"
    errs = {}
    if lpath.is_file():
        for line in lpath.read_text(encoding="utf-8", errors="ignore").splitlines():
            parts = line.split("\t")
            if len(parts) < 4 or parts[1] != "ERROR":
                continue
            platform = parts[2]
            msg = "\t".join(parts[3:])
            if "失败 " in msg:
                reason = msg.split("失败 ", 1)[1].strip().split("\n")[0][:80]
            else:
                reason = msg.strip().split("\n")[0][:80]
            match = re.search(r"\b[A-Za-z]{0,36}(?:Error|Exception|Timeout)\b", reason)
            reason = match[0] if match else "其他错误（详情仅见本机日志）"
            key = (platform, reason)
            errs[key] = errs.get(key, 0) + 1
    out["log_error_counts"] = [{"platform": p, "reason": r, "count": n}
                                for (p, r), n in sorted(errs.items(), key=lambda kv: -kv[1])[:20]]
    if a.out_json:
        with Path(a.out_json).open("x",encoding="utf-8") as f:
            json.dump(out, f, ensure_ascii=False, indent=2)
    if a.out_csv:
        with open(a.out_csv, "x", newline="", encoding="utf-8-sig") as f:
            w = csv.DictWriter(f, fieldnames=list(flags[0]) if flags else ["platform","comment_id","item_id","substantive","duplicate_text","time_missing","ip_missing","norm_len"])
            w.writeheader(); w.writerows(flags)
    if a.json:
        print(json.dumps(out, ensure_ascii=False, indent=2))
    else:
        print("== 评论质量摘要 ==")
        for k, v in out.items():
            if k != "db":
                print(f"  {k}: {v}")
        print("疑似标题异常（播放量/弹幕/时长，如 4.5万 3 05:43）：" + str(out["suspicious_metric_title_total"]) + " 条 " + str(out["suspicious_metric_title_by_platform"]))
        print("零评论完成（done 且 comments_done=0）：" + (", ".join(f"{k}={v}" for k, v in out["zero_comment_done_by_platform"].items()) or "无"))
        print("失败内容：" + (", ".join(f"{k}={v}" for k, v in out["failed_items_by_platform"].items()) or "无"))
        if out.get("log_error_counts"):
            print("日志 ERROR 原因（前 5）：")
            for e in out["log_error_counts"][:5]:
                print(f"  {e['platform']} x{e['count']}  {e['reason']}")
        print("注：有效评论=去 [表情] 与空白后>=2字；重复文本只分组统计，不删除。")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
