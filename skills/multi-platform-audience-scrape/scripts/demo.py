"""本地合成数据演示。每次独立生成样例，不访问平台、不登录、不安装依赖。"""
import json
import os
import shutil
import subprocess
import sys
import tempfile
from importlib.util import find_spec
from pathlib import Path

SCRIPTS = Path(__file__).resolve().parent
EXAMPLE = SCRIPTS.parent / "examples" / "synthetic_demo"


def check_book(path, expected):
    from openpyxl import load_workbook

    book = load_workbook(path, read_only=True, data_only=True)
    try:
        rows = {s.title: s.max_row for s in book}
        if rows != expected:
            raise ValueError(f"{path.name} 工作表或行数不符，读到 {rows}")
    finally:
        book.close()


def main():
    root = Path.cwd() / "demo-output"
    root.mkdir(exist_ok=True)
    out = Path(tempfile.mkdtemp(prefix="demo-", dir=root)).resolve()
    print("合成数据演示 · 本次输出目录", out, flush=True)

    def run(script, *args):
        env = dict(os.environ, SCRAPE_DATA_DIR=str(out), PYTHONIOENCODING="utf-8")
        subprocess.run([sys.executable, "-B", script, *args], cwd=out, env=env,
                       check=True, stdout=subprocess.DEVNULL)

    make = out / "make_synthetic.py"
    shutil.copyfile(EXAMPLE / make.name, make)
    run(make)
    db = out / "scrape.db"
    (out / "synthetic_scrape.db").rename(db)
    make.unlink()
    quality = out / "quality.json"
    run(SCRIPTS / "quality_report.py", "--db", db, "--out-json", quality)
    data = json.loads(quality.read_text(encoding="utf-8"))
    expected = dict(items_total=3, comments_total=4, items_done=1, items_pending=1,
                    items_failed=1, comments_dup_text_groups=1)
    for key, value in expected.items():
        if data.get(key) != value:
            raise ValueError(f"合成数据校验失败，{key} 预期 {value}，实际 {data.get(key)}")
    print("质检通过 · 3 条合成内容（完成、待处理、失败各 1 条），4 条评论，重复文本 1 组。")
    if find_spec("openpyxl") is None:
        print("已生成 scrape.db 和 quality.json。当前 Python 缺少可选依赖 openpyxl，已跳过 Excel 导出。")
        return

    detail, summary = out / "明细.xlsx", out / "汇总.xlsx"
    run(SCRIPTS / "export.py", detail)
    run(SCRIPTS / "build_report.py", "--db", db, "--out", summary,
        "--region-summary", "--dims", EXAMPLE / "dimensions.example.json", "--title", "合成演示")
    common = {"评论明细": 5, "内容列表": 4}
    check_book(detail, {**common, "平台统计": 3})
    check_book(summary, {**common, "总览": 6, "主题对比": 3, "IP属地分布": 2,
                         "高赞原声": 3, "关键词产出": 3})
    print("Excel 检查通过 · 明细.xlsx 3 张工作表，汇总.xlsx 7 张工作表，行数均符合预期。")


if __name__ == "__main__":
    try:
        main()
    except subprocess.CalledProcessError as exc:
        sys.exit(f"演示中断，{Path(exc.cmd[2]).name} 返回 {exc.returncode}，请查看上方报错。")
    except (OSError, ValueError, ImportError) as exc:
        sys.exit(f"演示未完成，{exc}")
