# -*- coding: utf-8 -*-
"""生成明确声明的合成演示数据库（不含任何真实采集数据）。

输出：本目录 synthetic_scrape.db
可配合：请用 scripts/demo.py 在新建的演示目录运行。
"""
import sqlite3
from pathlib import Path

OUT = Path(__file__).resolve().parent / "synthetic_scrape.db"
SCHEMA = """
CREATE TABLE items(
  platform TEXT, item_id TEXT, keyword TEXT, title TEXT, author TEXT,
  url TEXT, comments_done INTEGER DEFAULT 0, status TEXT DEFAULT 'pending',
  created_at TEXT, updated_at TEXT, PRIMARY KEY(platform, item_id));
CREATE TABLE comments(
  platform TEXT, comment_id TEXT, item_id TEXT, text TEXT, nickname TEXT,
  likes INTEGER, ip TEXT, time TEXT, raw TEXT, PRIMARY KEY(platform, comment_id));
CREATE TABLE meta(k TEXT PRIMARY KEY, v TEXT);
"""
items = [
    ("douyin", "synthetic-0001", "示例主题A", "合成样例：示例主题A 的公开讨论（不是真实帖子）", "合成作者A",
     "https://example.invalid/synthetic-0001", 4, "done", "2026-01-01 09:00:00", "2026-01-01 09:10:00"),
    ("weibo", "synthetic-0002", "示例主题A", "合成样例：另一条公开讨论（未抓完）", "合成作者B",
     "https://example.invalid/synthetic-0002", 0, "pending", "2026-01-01 10:00:00", ""),
    ("weibo", "synthetic-0003", "示例主题B", "合成样例：失败示例", "合成作者C",
     "https://example.invalid/synthetic-0003", 0, "failed", "2026-01-01 11:00:00", ""),
]
comments = [
    ("douyin", "synthetic-c1", "synthetic-0001", "合成评论：希望增加无障碍通道", "合成用户1", 3, "示例省", "2026-01-01 09:01:00", "{}"),
    ("douyin", "synthetic-c2", "synthetic-0001", "合成评论：价格有点贵，希望有补贴", "合成用户2", 1, "示例省", "2026-01-01 09:02:00", "{}"),
    ("douyin", "synthetic-c3", "synthetic-0001", "合成评论：期待更多说明", "合成用户3", 0, "示例省", "2026-01-01 09:03:00", "{}"),
    ("douyin", "synthetic-c4", "synthetic-0001", "合成评论：期待更多说明", "合成用户4", 0, "示例省", "2026-01-01 09:04:00", "{}"),
]
if OUT.exists():
    raise SystemExit("目录下已有样本库，请选择新的演示目录。")
c = sqlite3.connect(OUT)
c.executescript(SCHEMA)
c.executemany("INSERT INTO items VALUES (?,?,?,?,?,?,?,?,?,?)", items)
c.executemany("INSERT INTO comments VALUES (?,?,?,?,?,?,?,?,?)", comments)
c.execute("INSERT INTO meta VALUES ('synthetic','true')")
c.commit(); c.close()
print("wrote synthetic", OUT, "items", len(items), "comments", len(comments))
