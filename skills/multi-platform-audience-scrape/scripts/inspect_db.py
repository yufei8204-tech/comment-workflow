"""查库小工具：python inspect_db.py [platform]"""

import os
import sqlite3
import sys
from pathlib import Path

from envpaths import data_dir
DATA = data_dir()
DB = DATA / "scrape.db"
if not DB.is_file(): raise SystemExit("尚无数据库。")
con = sqlite3.connect(DB.resolve().as_uri()+"?mode=ro", uri=True)


def esc(text: str, n: int = 60) -> str:
    return str(text).encode("unicode_escape").decode("ascii")[:n]


platforms = [r[0] for r in con.execute("SELECT DISTINCT platform FROM items")]
target = sys.argv[1] if len(sys.argv) > 1 else None

print(f"DB: {DB}")
print(f"{'平台':<8}{'内容':>6}{'完成':>6}{'失败':>6}{'评论':>8}")
for p in platforms:
    if target and p != target:
        continue
    total = con.execute("SELECT COUNT(*) FROM items WHERE platform=?", (p,)).fetchone()[0]
    done = con.execute("SELECT COUNT(*) FROM items WHERE platform=? AND status='done'", (p,)).fetchone()[0]
    failed = con.execute("SELECT COUNT(*) FROM items WHERE platform=? AND status='failed'", (p,)).fetchone()[0]
    comm = con.execute("SELECT COUNT(*) FROM comments WHERE platform=?", (p,)).fetchone()[0]
    print(f"{p:<8}{total:>6}{done:>6}{failed:>6}{comm:>8}")


_where = " WHERE platform=?" if target else ""
_par = (target,) if target else ()
_a = con.execute("SELECT COUNT(*), SUM(status='done'), SUM(status='failed'), SUM(COALESCE(comments_done,0)) FROM items" + _where, _par).fetchone()
_b = con.execute("SELECT COUNT(*) FROM comments" + _where, _par).fetchone()[0]
_total, _done, _failed, _cd = _a[0] or 0, _a[1] or 0, _a[2] or 0, _a[3] or 0
print("-" * 52)
print(f"合计     内容={_total} 完成={_done} 失败={_failed} 待采={_total-_done-_failed} 评论={_b} 已抓评论数={_cd}")
print("提示：待采 = 内容 - 完成 - 失败；engine 结束≠达标，请对照 target 并报告停止原因。")
con.close()
