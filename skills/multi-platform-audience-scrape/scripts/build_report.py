"""从采集库生成通用 7-sheet 分析 Excel（可选 --dims 做主题词频统计）。

用法：
  python build_report.py --out 报告.xlsx --title "主题 · 跨平台分析"
  python build_report.py --out 报告.xlsx --dims dimensions.json --platforms douyin,weibo,bili

--platforms 不填 = 读 DB 中实际出现过的平台；--dims 不填 = 不生成「主题对比」sheet。
注意：本脚本只做通用计数/明细；专题归类等任务特定分析需另写（或复用项目内的分析脚本）。
"""

from __future__ import annotations

import argparse
import json
import os
import re
import sqlite3
from collections import Counter
from datetime import datetime
from pathlib import Path

from openpyxl import Workbook
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter

from envpaths import data_dir
DATA = data_dir()
GREEN = "2E6B4F"
THIN = Side(style="thin", color="D0D7D3")
BORDER = Border(left=THIN, right=THIN, top=THIN, bottom=THIN)
HEADFILL = PatternFill("solid", fgColor=GREEN)

PNAME = {"douyin": "抖音", "bili": "B站", "weibo": "微博", "xhs": "小红书", "zhihu": "知乎",
         "kuaishou": "快手", "toutiao": "今日头条", "tieba": "百度贴吧"}
# 主题维度（可选）：用 --dims 传入 JSON，例如 {"价格":{"贵","便宜"}}；不传则不生成「主题对比」sheet

def clean(text: str) -> str:
    text = re.sub(r"<[^>]+>", "", text or "")
    text = re.sub(r"\[[^\]]{1,6}\]", "", text)
    return re.sub(r"\s+", " ", text).strip()


def fmt_time(value: object) -> str:
    try:
        num = int(value)  # type: ignore[arg-type]
        if num > 10**12:
            return datetime.fromtimestamp(num / 1000).strftime("%Y-%m-%d %H:%M")
        if num > 10**9:
            return datetime.fromtimestamp(num).strftime("%Y-%m-%d %H:%M")
    except (TypeError, ValueError, OSError, OverflowError):
        pass
    return str(value or "")


def head(ws, row: int, ncols: int) -> None:
    for col in range(1, ncols + 1):
        cell = ws.cell(row=row, column=col)
        cell.font = Font(bold=True, color="FFFFFF", size=10)
        cell.fill = HEADFILL
        cell.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
        cell.border = BORDER


def main() -> None:
    ap = argparse.ArgumentParser(allow_abbrev=False)
    ap.add_argument("--db", default=str(DATA / "scrape.db"))
    ap.add_argument("--out", required=True)
    ap.add_argument("--title", default="客群分析")
    ap.add_argument("--platforms", default="", help="逗号分隔；省略=从 DB 的 items 表读出全部平台")
    ap.add_argument("--dims", default="", help="可选：主题维度 JSON 文件 {维度: [关键词,...]}；不填则跳过「主题对比」")
    ap.add_argument("--note", default="")
    ap.add_argument("--region-summary", action="store_true", help="只在汇总区域输出属地统计")
    ap.add_argument("--include-region", action="store_true", help="同时输出逐条属地及属地分布")
    ap.add_argument("--include-names", action="store_true", help="评论明细中列出已有昵称")
    args = ap.parse_args()
    region_stats = args.region_summary or args.include_region

    con = sqlite3.connect(Path(args.db).resolve().as_uri()+"?mode=ro", uri=True)
    con.row_factory = sqlite3.Row
    platforms = [p.strip() for p in args.platforms.split(",") if p.strip()]
    platforms = list(dict.fromkeys(platforms))
    if not platforms:
        platforms = sorted(r[0] for r in con.execute("SELECT DISTINCT platform FROM items").fetchall())
    con.execute("CREATE TEMP TABLE scope(p TEXT)")
    con.executemany("INSERT INTO scope VALUES (?)", [(p,) for p in platforms])
    dims: dict[str, list[str]] = {}
    if args.dims:
        try:
            raw = json.loads(Path(args.dims).read_text(encoding="utf-8"))
            if not isinstance(raw, dict) or not all(isinstance(v, list) for v in raw.values()):
                raise ValueError("必须是 {维度: [关键词,...]} 的 JSON")
            dims = raw
        except Exception as e:  # noqa: BLE001
            raise SystemExit(f"--dims 读取失败: {e}")

    stats: dict[str, dict] = {}
    for p in platforms:
        rows = con.execute("SELECT * FROM comments WHERE platform=?", (p,)).fetchall()
        texts = [clean(r["text"]) for r in rows if (r["text"] or "").strip()]
        ip = Counter(re.sub(r"^IP属地[:：]", "", (r["ip"] or "")).strip() or "未知" for r in rows if (r["ip"] or "").strip()) if region_stats else Counter()
        stats[p] = {
            "comments": len(rows),
            "avg_len": sum(len(t) for t in texts) // max(len(texts), 1),
            "ip": ip.most_common(10), "coverage": sum(ip.values()),
            "texts": texts,
            "top": sorted((r for r in rows if (r["likes"] or 0) > 0), key=lambda r: -r["likes"])[:5],
        }

    total_comments = sum(v["comments"] for v in stats.values())
    total_items = sum(con.execute("SELECT COUNT(*) FROM items WHERE platform=?", (p,)).fetchone()[0] for p in platforms)

    wb = Workbook()

    # 总览
    ws = wb.active
    ws.title = "总览"
    ws.sheet_view.showGridLines = False
    ws.merge_cells("A1:F1")
    ws["A1"] = args.title
    ws["A1"].font = Font(bold=True, size=15, color=GREEN)
    ws.merge_cells("A2:F2")
    ws["A2"] = f"{total_comments} 条评论、{total_items} 条内容" + (f"｜{args.note}" if args.note else "")
    ws["A2"].font = Font(size=9, color="6B7B73")
    for i, h in enumerate(["平台", "评论数", "内容数", "平均字数", "IP覆盖", "占比"], 1):
        ws.cell(row=4, column=i, value=h)
    head(ws, 4, 6)
    r = 5
    for p in platforms:
        v = stats[p]
        items = con.execute("SELECT COUNT(*) FROM items WHERE platform=?", (p,)).fetchone()[0]
        ip_sum = v["coverage"]
        vals = [PNAME.get(p, p), v["comments"], items, v["avg_len"], f"{ip_sum}/{v['comments']}" if region_stats else "未启用",
                f"{v['comments'] / max(total_comments, 1):.1%}"]
        for i, val in enumerate(vals, 1):
            cell = ws.cell(row=r, column=i, value=val)
            cell.border = BORDER
            cell.font = Font(size=9, bold=(i == 1))
            cell.alignment = Alignment(horizontal="center" if i > 1 else "left")
        r += 1
    for col, width in zip("ABCDEF", [12, 10, 10, 10, 12, 10]):
        ws.column_dimensions[col].width = width

    # 主题对比（可选，--dims）
    if dims:
        ws = wb.create_sheet("主题对比")
        ws.append(["主题"] + [PNAME.get(p, p) for p in platforms])
        head(ws, 1, len(platforms) + 1)
        for dim, words in dims.items():
            row = [dim]
            for p in platforms:
                v = stats[p]
                n = sum(1 for t in stats[p].get("texts", []) if any(w in t for w in words))
                row.append(f"{n}（{n / max(v['comments'], 1):.1%}）" if v["comments"] else "—")
            ws.append(row)
        for row in ws.iter_rows(min_row=2, max_row=1 + len(dims), min_col=1, max_col=len(platforms) + 1):
            for cell in row:
                cell.border = BORDER
                cell.font = Font(size=9, bold=(cell.column == 1))
                cell.alignment = Alignment(horizontal="left" if cell.column == 1 else "center")
        ws.column_dimensions["A"].width = 14
        for idx in range(len(platforms)):
            ws.column_dimensions[get_column_letter(idx + 2)].width = 15

    # IP 分布
    ws = wb.create_sheet("IP属地分布")
    ws.append(["平台", "属地（前10）", "评论数", "占比"])
    head(ws, 1, 4)
    for p in platforms:
        v = stats[p]
        if not v["ip"]:
            continue
        total = max(v["comments"], 1)
        for idx, (prov, cnt) in enumerate(v["ip"]):
            ws.append([PNAME.get(p, p) if idx == 0 else "", prov, cnt, round(cnt / total, 3)])
    if ws.max_row == 1:
        ws.append(["未启用属地统计" if not region_stats else "无可用属地"])
    for row in ws.iter_rows(min_row=2, max_row=ws.max_row, min_col=1, max_col=4):
        for cell in row:
            cell.border = BORDER
            cell.font = Font(size=9)
            if cell.column in (3, 4):
                cell.alignment = Alignment(horizontal="center")
            if cell.column == 4:
                cell.number_format = "0.0%"
    for col, width in zip("ABCD", [21, 18, 10, 10]):
        ws.column_dimensions[col].width = width

    # 高赞原声
    ws = wb.create_sheet("高赞原声")
    ws.append(["平台", "点赞", "IP属地", "评论原文（清洗）"])
    head(ws, 1, 4)
    for p in platforms:
        for t in stats[p]["top"]:
            ws.append([PNAME.get(p, p), t["likes"],
                       (re.sub(r"^IP属地[:：]", "", (t["ip"] or "")).strip() or "未知") if args.include_region else "",
                       clean(t["text"])[:220]])
    for row in ws.iter_rows(min_row=2, max_row=ws.max_row, min_col=1, max_col=4):
        for cell in row:
            cell.border = BORDER
            cell.font = Font(size=9)
            if cell.column == 4:
                cell.alignment = Alignment(wrap_text=True, vertical="top")
    for col, width in zip("ABCD", [10, 9, 12, 90]):
        ws.column_dimensions[col].width = width

    # 关键词产出
    ws = wb.create_sheet("关键词产出")
    ws.append(["关键词", "内容数", "评论数"])
    head(ws, 1, 3)
    for row in con.execute(
        """SELECT keyword, COUNT(*), SUM(n) FROM (SELECT i.keyword, i.platform, i.item_id, COUNT(c.comment_id) AS n FROM items i LEFT JOIN comments c ON c.platform=i.platform AND c.item_id=i.item_id WHERE i.platform IN (SELECT p FROM scope) GROUP BY i.platform, i.item_id, i.keyword) GROUP BY keyword ORDER BY 3 DESC"""
    ):
        ws.append(list(row))
    for row in ws.iter_rows(min_row=2, max_row=ws.max_row, min_col=1, max_col=3):
        for cell in row:
            cell.border = BORDER
            cell.font = Font(size=9)
            if cell.column > 1:
                cell.alignment = Alignment(horizontal="center")
    for col, width in zip("ABC", [24, 12, 12]):
        ws.column_dimensions[col].width = width

    # 评论明细
    ws = wb.create_sheet("评论明细")
    headers = ["平台", "关键词", "内容标题", "评论内容", "昵称", "点赞", "IP属地", "时间", "内容ID"]
    ws.append(headers)
    head(ws, 1, len(headers))
    rows = con.execute(
        """SELECT c.platform, i.keyword, i.title, c.text, c.nickname, c.likes, c.ip, c.time, c.item_id
           FROM comments c LEFT JOIN items i ON i.platform=c.platform AND i.item_id=c.item_id
           WHERE c.platform IN (SELECT p FROM scope) ORDER BY c.platform, c.likes DESC"""
    ).fetchall()
    for row in rows:
        ws.append([PNAME.get(row["platform"], row["platform"]), row["keyword"], row["title"], clean(row["text"]),
                   row["nickname"] if args.include_names else "", row["likes"],
                   (re.sub(r"^IP属地[:：]", "", (row["ip"] or "")).strip() or "未知") if args.include_region else "",
                   fmt_time(row["time"]), row["item_id"]])
    for row in ws.iter_rows(min_row=2, max_row=ws.max_row, min_col=1, max_col=9):
        for cell in row:
            cell.font = Font(size=9)
        row[3].alignment = Alignment(wrap_text=True, vertical="top")
    ws.freeze_panes = "A2"
    ws.auto_filter.ref = f"A1:I{ws.max_row}"
    for col, width in zip("ABCDEFGHI", [10, 16, 40, 70, 16, 8, 10, 16, 24]):
        ws.column_dimensions[col].width = width

    # 内容列表
    ws = wb.create_sheet("内容列表")
    ws.append(["平台", "关键词", "内容ID", "标题", "状态", "抓到评论数"])
    head(ws, 1, 6)
    for row in con.execute(
        "SELECT platform, keyword, item_id, title, status, comments_done FROM items WHERE platform IN (SELECT p FROM scope) ORDER BY platform, comments_done DESC"
    ):
        ws.append([PNAME.get(row["platform"], row["platform"]), row["keyword"], row["item_id"],
                   clean(row["title"])[:120], row["status"], row["comments_done"]])
    for row in ws.iter_rows(min_row=2, max_row=ws.max_row, min_col=1, max_col=6):
        for cell in row:
            cell.font = Font(size=9)
    for col, width in zip("ABCDEF", [10, 18, 24, 60, 10, 12]):
        ws.column_dimensions[col].width = width
    ws.freeze_panes = "A2"

    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    from book_output import save_xlsx
    save_xlsx(wb, out)
    print(f"saved: {out}\ncomments: {total_comments} items: {total_items}")


if __name__ == "__main__":
    main()
