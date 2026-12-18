"""将本地 Skill 的运行文件复制到新目录。默认只预览，--apply 才写入。"""
import argparse
import shutil
import sys
from pathlib import Path

NAME = "multi-platform-audience-scrape"
SOURCE = Path(__file__).resolve().parent.parent
TARGETS = {"dsh-project": ".dsh/skills", "codex-project": ".agents/skills"}
# 明确允许复制的文件。SKILL.md 最后写入，避免客户端发现正在复制的目录。
REQUIRED = (
    "requirements.txt", "THIRD_PARTY_NOTICES.md",
    "scripts/adapters.py", "scripts/book_output.py", "scripts/build_report.py",
    "scripts/capacity_plan.py", "scripts/doctor.py", "scripts/engine.py",
    "scripts/envpaths.py", "scripts/export.py", "scripts/inspect_db.py",
    "scripts/login_gate.py", "scripts/quality_report.py", "scripts/run.py",
    "scripts/install_platform.py", "scripts/network_check.py",
    "references/install.md", "references/network.md",
    "examples/synthetic_demo/make_synthetic.py", "examples/synthetic_demo/dimensions.example.json",
    "scripts/demo.py", "scripts/page_checks.py", "references/platforms.md", "references/pitfalls.md",
    "references/playbook.md", "references/advanced.md",
)


def plan(parent):
    if not parent.strip():
        raise ValueError("请明确指定技能父目录。")
    dest = Path(parent).expanduser().resolve() / NAME
    if dest == SOURCE or SOURCE in dest.parents:
        raise ValueError("请将技能复制到源技能之外的目录。")
    if dest.is_symlink() or dest.exists():
        raise ValueError("目标已存在，未覆盖。请检查已有版本，或指定其它技能父目录。")
    files = []
    for rel in (*REQUIRED, "SKILL.md"):
        src = SOURCE / rel
        if src.is_symlink() or src.resolve() != src:
            raise ValueError(f"源文件或父目录是链接，已停止 {rel}")
        if not src.is_file():
            raise ValueError(f"请检查解压目录，缺少文件 {rel}")
        files.append(rel)
    return dest, files


def main():
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    group = parser.add_mutually_exclusive_group()
    group.add_argument("--list", action="store_true", help="查看相对于当前工作目录的候选路径")
    group.add_argument("--target", choices=TARGETS, help="以当前工作目录为目标项目根目录")
    group.add_argument("--dest", help="指定客户端的技能父目录，会在下面新建技能目录")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--dry-run", action="store_true", help="仅预览，默认行为")
    mode.add_argument("--apply", action="store_true", help="确认后复制文件，不覆盖旧目录")
    args = parser.parse_args()
    if args.target is None and args.dest is None:
        if args.apply:
            parser.error("--apply 需同时指定 --target 或 --dest。")
        for key, value in TARGETS.items():
            print(key, f"{value}/{NAME}")
        print("以上是相对当前目录的候选位置，请以客户端设置为准。未写入。")
        return 0
    try:
        dest, files = plan(TARGETS[args.target] if args.target else args.dest)
        print("目标目录", dest)
        if not args.apply:
            print(f"预览 {len(files)} 个文件，未写入。确认目录后加 --apply 执行。")
            return 0
        dest.mkdir(parents=True, exist_ok=False)
        for rel in files:
            target = dest / rel
            target.parent.mkdir(parents=True, exist_ok=True)
            with (SOURCE / rel).open("rb") as source, target.open("xb") as output:
                shutil.copyfileobj(source, output)
        print(f"已复制 {len(files)} 个文件。请在客户端核对技能名称和来源，再试离线演示。")
        return 0
    except ValueError as exc:
        print(str(exc), file=sys.stderr)
    except (OSError, RuntimeError) as exc:
        print(f"复制未完成（{type(exc).__name__}）。请检查目录和权限。若已创建目录，其中可能只有部分文件。", file=sys.stderr)
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
