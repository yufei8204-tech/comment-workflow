# -*- coding: utf-8 -*-
"""样本量容量测算 / 扩容门（multi-platform-audience-scrape 配套脚本）。

用法（在 scripts 目录或任意目录）：
  python capacity_plan.py --target 10000 --db <scrape.db> \
      --platforms 5 --keywords 14 --items 5 --minutes 120

输出：目标 / 现状 / 平均评论每内容 / 当前参数容量 / 缺口 / 建议：
  只提 items 要多少、要加几个平台、是否该请用户登录。
"""
from __future__ import annotations

import argparse
import math
import os
import sqlite3
from datetime import datetime
from pathlib import Path

from envpaths import data_dir

DATA = data_dir()

def _parse_dt(s):
    try:
        return datetime.strptime(str(s), "%Y-%m-%d %H:%M:%S")
    except Exception:
        return None


SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS items(
  platform TEXT, item_id TEXT, keyword TEXT, title TEXT, author TEXT,
  url TEXT, comments_done INTEGER DEFAULT 0, status TEXT DEFAULT 'pending',
  created_at TEXT, updated_at TEXT, PRIMARY KEY(platform, item_id));
CREATE TABLE IF NOT EXISTS comments(
  platform TEXT, comment_id TEXT, item_id TEXT, text TEXT, nickname TEXT,
  likes INTEGER, ip TEXT, time TEXT, raw TEXT, PRIMARY KEY(platform, comment_id));
CREATE TABLE IF NOT EXISTS meta(k TEXT PRIMARY KEY, v TEXT);
"""


def read_db(db):
    """读库；若文件/表还没初始化，则建空表并返回 initialized=True（不伪造数据）。"""
    db = Path(db)
    existed = db.exists()
    db.parent.mkdir(parents=True, exist_ok=True)
    con = sqlite3.connect(str(db))
    try:
        has = con.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='items'").fetchone()
        if not has:
            con.executescript(SCHEMA_SQL)
            con.commit()
            return {"contents": 0, "comments": 0, "per": [], "hours": 0.0,
                    "initialized": True, "created": not existed}
        contents = con.execute("SELECT COUNT(*) FROM items").fetchone()[0]
        comments = con.execute("SELECT COUNT(*) FROM comments").fetchone()[0]
        per = con.execute("SELECT platform, COUNT(*), COALESCE(SUM(comments_done),0) FROM items GROUP BY platform").fetchall()
        row = con.execute("SELECT MIN(created_at), MAX(updated_at) FROM items").fetchone()
        hours = 0.0
        if row and row[0] and row[1]:
            a, b = _parse_dt(row[0]), _parse_dt(row[1])
            if a and b:
                hours = max(0.0, (b - a).total_seconds() / 3600)
        return {"contents": contents, "comments": comments, "per": per, "hours": hours}
    except sqlite3.OperationalError as e:
        return {"contents": 0, "comments": 0, "per": [], "hours": 0.0,
                "initialized": False, "db_error": str(e)[:160]}
    finally:
        con.close()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--target", type=int, default=0, help="目标样本量（口径见 --unit；0=只看现状）")
    ap.add_argument("--unit", choices=["total", "comments", "contents"], default="total",
                    help="目标口径：total=内容+评论（默认）; comments=只要评论; contents=只要内容")
    ap.add_argument("--db", default=str(DATA / "scrape.db"))
    ap.add_argument("--platforms", type=int, default=5, help="当前参与平台数")
    ap.add_argument("--keywords", type=int, default=14, help="当前关键词数")
    ap.add_argument("--items", type=int, default=5, help="当前每个 平台×关键词 的内容配额")
    ap.add_argument("--minutes", type=float, default=120, help="本轮计划可用分钟")
    ap.add_argument("--avg-comments", type=float, default=0,
                    help="预计平均评论/内容；0=优先用 DB 实测，无 DB 时用 5")
    args = ap.parse_args()

    info = read_db(args.db)
    if info and info.get("initialized"):
        print("提示：DB 尚未初始化（缺 items 表）→ 已自动创建空表。" + ("（新建文件）" if info.get("created") else "") + "这不是已采数据；按参数估算。")
    if info and info.get("db_error"):
        print("提示：DB 读取问题：" + info["db_error"] + "；按空库估算。")
    if info:
        contents, comments, hours, per = info["contents"], info["comments"], info["hours"], info["per"]
        avg = comments / contents if contents else (args.avg_comments or 5.0)
        source = f"DB {args.db}" + ("（空库/已初始化）" if info.get("initialized") else "")
    else:
        contents = comments = 0
        hours = 0.0
        per = []
        avg = args.avg_comments or 5.0
        source = f"无 DB（用 --avg-comments={avg:g}）"

    if args.unit == "comments":
        current = comments
    elif args.unit == "contents":
        current = contents
    else:
        current = contents + comments

    print("=" * 62)
    print("样本量容量测算 / 扩容门")
    print("=" * 62)
    print(f"目标口径：{args.unit}；目标：{args.target if args.target else '未指定'}")
    print(f"数据：{source}")
    print(f"已采：内容 {contents} 条，评论 {comments} 条，合计 {contents + comments} 条")
    print(f"平均评论/内容：{avg:.2f}；采集历时：{hours:.2f} h")
    if per:
        print("分平台：")
        for p, n, c in per:
            print(f"  {p:8s} 内容 {n:4d}  评论 {c:5d}  ({c / max(n, 1):.1f}/条)")
    if hours > 0 and contents:
        print(f"实际产出：{(contents + comments) / hours:.1f} 条/小时；内容 {contents / hours:.1f} 条/小时")

    cap_content = args.platforms * args.keywords * args.items
    cap_comments = cap_content * avg
    cap_total = cap_content + cap_comments
    print("-" * 62)
    print(f"当前参数：平台 {args.platforms} × 关键词 {args.keywords} × items {args.items}")
    print(f"内容容量上限：{cap_content} 条；按均值预计评论 {cap_comments:.0f} 条；预计合计 {cap_total:.0f} 条")

    if not args.target:
        print("未给 --target，只做现状报告。")
        print("下一步：拿任务书的目标样本量重跑，例如 --target 10000。")
        return

    if current >= args.target:
        print(f"达成：已采 {current} >= 目标 {args.target}（{100 * current / args.target:.0f}%）")
        return

    short = args.target - current
    print(f"已达成目标 {100 * current / args.target:.1f}%；缺口 {short} 条")
    print("以上是容量估计，实际条数取决于可用数据。仅按本次约定的范围执行。")


if __name__ == "__main__":
    main()
