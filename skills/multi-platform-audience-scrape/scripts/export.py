"""导出数据库为 Excel：python export.py [输出文件名]"""

import argparse
import re
import sqlite3
import sys
from datetime import datetime
from pathlib import Path

from openpyxl import Workbook
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter

from envpaths import data_dir
DATA = data_dir()

METRIC_TITLE_RE = re.compile(r"^\s*[\d.,]+\s*[万亿wW]?\s+[\d.,]+\s+\d{1,2}:\d{2}(?::\d{2})?\s*$")
DATA.mkdir(parents=True, exist_ok=True)
parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
parser.add_argument("output", nargs="?", default=f"export_{datetime.now():%Y%m%d_%H%M%S}.xlsx")
parser.add_argument("--db", default=str(DATA / "scrape.db"))
parser.add_argument("--include-region", action="store_true", help="列出库内已有的逐条属地")
parser.add_argument("--include-names", action="store_true", help="列出库内已有的作者和昵称")
args = parser.parse_args()
DB = Path(args.db)
OUT = DATA / args.output

con = sqlite3.connect(DB.resolve().as_uri()+"?mode=ro", uri=True)
con.row_factory = sqlite3.Row

wb = Workbook()
ws = wb.active
ws.title = "评论明细"
headers = ["平台", "内容标题", "评论内容", "昵称", "点赞", "IP属地", "时间", "内容ID"]
ws.append(headers)
for cell in ws[1]:
    cell.font = Font(bold=True, color="FFFFFF")
    cell.fill = PatternFill("solid", fgColor="2E6B4F")

rows = con.execute(
    """SELECT c.platform, i.title, c.text, c.nickname, c.likes, c.ip, c.time, c.item_id
       FROM comments c LEFT JOIN items i ON i.platform=c.platform AND i.item_id=c.item_id
       ORDER BY c.platform, c.likes DESC"""
).fetchall()
for row in rows:
    ws.append([row["platform"], row["title"], row["text"], row["nickname"] if args.include_names else "", row["likes"], row["ip"] if args.include_region else "", row["time"], row["item_id"]])
for col, width in zip("ABCDEFGH", [10, 40, 70, 16, 8, 10, 16, 22]):
    ws.column_dimensions[col].width = width
for row in ws.iter_rows(min_row=2):
    row[2].alignment = Alignment(wrap_text=True, vertical="top")
ws.freeze_panes = "A2"
ws.auto_filter.ref = f"A1:H{ws.max_row}"

ws2 = wb.create_sheet("内容列表")
ws2.append(["平台", "内容ID", "标题", "作者", "状态", "抓到评论数", "链接"])
for cell in ws2[1]:
    cell.font = Font(bold=True, color="FFFFFF")
    cell.fill = PatternFill("solid", fgColor="2E6B4F")
for row in con.execute("SELECT platform,item_id,title,author,status,comments_done,url FROM items ORDER BY platform, comments_done DESC"):
    from urllib.parse import urlsplit
    try:
        parts = urlsplit(row["url"] or "")
        link = parts._replace(query="",fragment="").geturl() if (
            parts.scheme in ("http", "https") and parts.hostname and not parts.username and not parts.password) else ""
    except ValueError:
        link = ""
    data = list(row)
    if not args.include_names:
        data[3] = ""
    data[-1] = link
    ws2.append(data)
for col, width in zip("ABCDEFG", [10, 24, 46, 16, 10, 12, 50]):
    ws2.column_dimensions[col].width = width
ws2.freeze_panes = "A2"

ws3 = wb.create_sheet("平台统计")
ws3.append(["平台", "内容数", "已抓评论"])
for cell in ws3[1]:
    cell.font = Font(bold=True, color="FFFFFF")
    cell.fill = PatternFill("solid", fgColor="2E6B4F")
for row in con.execute(
    """SELECT i.platform, COUNT(DISTINCT i.item_id),
              (SELECT COUNT(*) FROM comments c WHERE c.platform=i.platform)
       FROM items i GROUP BY i.platform"""
):
    ws3.append(list(row))
ws3.column_dimensions["A"].width = 12
ws3.column_dimensions["B"].width = 12
ws3.column_dimensions["C"].width = 14

# 导出前自检：B站等平台可能把「播放量 弹幕数 时长」误当标题（例：4.5万 3 05:43）
_bad = [(r[0], r[1], r[2]) for r in con.execute("SELECT platform, item_id, title FROM items")
        if METRIC_TITLE_RE.match((r[2] or "").strip())]
if _bad:
    print("WARN 标题疑似播放量/弹幕/时长（导出前自检）:", len(_bad), "条")
    print("     请先修 selector（B站当前取 h3.bili-video-card__info--tit），否则标题字段不可用。")
else:
    print("标题自检: OK（未发现 播放量/弹幕/时长 样式的标题）")

from book_output import save_xlsx
save_xlsx(wb, OUT)
print("saved:", OUT)
print("comments:", len(rows))
