# -*- coding: utf-8 -*-
"""环境诊断：Python / 依赖 / 浏览器 / CDP / 数据目录 / 已有数据库。

不打印任何 cookie、token、密码或环境变量原值，只显示「已配置/未配置」与版本。
退出码：0=核心项 OK；2=核心项缺失；--strict 时分析依赖缺失也返回 2。
"""
from __future__ import annotations

import argparse
import importlib.metadata as md
import importlib
import json
import os
import sqlite3
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SCRIPTS = Path(__file__).resolve().parent


def _ver(dist: str) -> str:
    try:
        return md.version(dist)
    except Exception:
        return ""


def _import_error(mod: str) -> str:
    try:
        importlib.import_module('patchright.sync_api' if mod == 'patchright' else mod)
        return ""
    except Exception as exc:
        # 异常文本可能包含用户名、客户端安装路径或其他本机信息。
        return type(exc).__name__


def _project_environment() -> str:
    """只检查当前工作目录，不启动找到的解释器，也不输出目录位置。"""
    folder = Path.cwd() / ".venv"
    try:
        if not folder.exists():
            return "当前目录未发现 .venv"
        executable = folder / ("Scripts/python.exe" if os.name == "nt" else "bin/python")
        if not executable.is_file():
            return "当前目录的 .venv 未找到可用解释器文件"
        if Path(sys.prefix).resolve() == folder.resolve():
            return "正在使用当前目录的 .venv"
        return "当前目录有 .venv，本次使用了其他解释器"
    except (OSError, RuntimeError):
        return "无法确认当前目录的 .venv"


def main() -> int:
    ap = argparse.ArgumentParser(description="多平台采集工作流环境诊断")
    ap.add_argument("--json", action="store_true", help="机器可读 JSON")
    ap.add_argument("--strict", action="store_true", help="分析依赖缺失也算失败")
    a = ap.parse_args()

    deps = [
        ("patchright", "patchright", "scrape", False),
        ("openpyxl", "openpyxl", "report", True),
    ]
    out = {
        "python": sys.version.split()[0],
        "python_executable": Path(sys.executable).name,
        "in_venv": sys.prefix != sys.base_prefix,
        "project_environment": _project_environment(),
        "hints": [],
        "dependencies": {},
        "browser": None,
        "cdp": None,
        "data_dir": None,
        "db": None,
        "issues": [],
    }
    missing_core = []
    for mod, dist, kind, optional in deps:
        error = _import_error(mod)
        ok = not error
        version = _ver(dist)
        out["dependencies"][mod] = {"ok": ok, "version": version, "kind": kind, "import_error": error}
        if not ok:
            if optional:
                out["issues"].append(f"无法导入 {dist}（{kind}，{error}）")
            else:
                missing_core.append(dist)

    if any(not info["ok"] for info in out["dependencies"].values()):
        out["hints"].append(
            "若 WorkBuddy 等客户端升级后出现导入错误，先核对当前使用的 Python。"
            "用同一解释器执行 -m pip check 和 scripts/doctor.py --strict，再运行任务。"
            "旧解释器无法启动时，见 references/install.md 的 Windows 恢复步骤。"
        )

    # browser detection: use engine's locator if patchright importable, else simple path probes
    try:
        if str(SCRIPTS) not in sys.path:
            sys.path.insert(0, str(SCRIPTS))
        import engine as _eng  # noqa: PLC0415

        out["browser"] = {"path": _eng.BROWSER_PROCESS, "ok": Path(_eng.CHROME).is_file(),
                          "profile": "试用专用目录", "profile_env": "独立窗口"}
        if not Path(_eng.CHROME).is_file():
            missing_core.append("browser")
        out["data_dir"] = "已配置"
        out["db"] = "存在" if _eng.DB_PATH.is_file() else "待创建"
        if _eng.DB_PATH.is_file():
            try:
                c = sqlite3.connect(_eng.DB_PATH.resolve().as_uri() + '?mode=ro', uri=True)
                try:
                    ic = c.execute("SELECT COUNT(*), COALESCE(SUM(status='done'),0), COALESCE(SUM(status='pending'),0), COALESCE(SUM(status='failed'),0) FROM items").fetchone()
                    cc = c.execute("SELECT COUNT(*) FROM comments").fetchone()[0]
                    out["db_counts"] = {"items": ic[0], "done": ic[1], "pending": ic[2], "failed": ic[3], "comments": cc}
                finally:
                    c.close()
            except Exception as e:  # noqa: BLE001
                out["issues"].append(f"读取 DB 失败: {type(e).__name__}")
    except Exception as e:  # noqa: BLE001
        out["browser"] = {"ok": False, "error": type(e).__name__}
        if not missing_core:
            missing_core.append("patchright/engine")
    try:
        from envpaths import data_dir
        data_dir().mkdir(exist_ok=True,parents=True)
        out["data_dir_writable"] = os.access(data_dir(),os.W_OK)
    except Exception:
        out["data_dir_writable"] = False
    if not out["data_dir_writable"]:
        missing_core.append("数据目录不可写")
    out["cdp"] = "仅在真实任务的登录步骤连接试用窗口"
    out["missing_core"] = missing_core
    if a.json:
        print(json.dumps(out, ensure_ascii=False, indent=2))
    else:
        print("== 多平台采集工作流 · 环境诊断 ==")
        print(f"Python {out['python']}  ({out['python_executable']})")
        print("  " + out["project_environment"])
        for mod, v in out["dependencies"].items():
            label = "OK " + v["version"] if v["ok"] else "导入失败 " + v["import_error"]
            if not v["ok"] and v["version"]:
                label += "（发现版本记录 " + v["version"] + "）"
            print(f"  {mod:10s} {label}  [{v['kind']}]")
        b = out.get("browser") or {}
        print(f"  浏览器     {b.get('path', '?')}  [{'OK' if b.get('ok') else 'MISSING'}]")
        print("  浏览器连接  " + out["cdp"])
        print(f"  profile    {b.get('profile', '')}  ({b.get('profile_env', '')})")
        print(f"  数据目录   {out.get('data_dir')}  [可写={out.get('data_dir_writable')}]")
        if out.get("db_counts"):
            print(f"  已有数据库  items={out['db_counts']['items']} done={out['db_counts']['done']} pending={out['db_counts']['pending']} failed={out['db_counts']['failed']} comments={out['db_counts']['comments']}")
        print("-- 提示 --")
        for hint in out["hints"]:
            print("  " + hint)
        if missing_core:
            print("  核心项不可用 " + ", ".join(missing_core))
            print("  检查本技能目录的 requirements.txt，并确认浏览器和数据目录可用。")
        if out["issues"]:
            for x in out["issues"]:
                print("  WARN " + x)
        if not missing_core and not out["issues"]:
            print("  核心环境 OK。仅在真实任务中继续登录检查。")
        elif not missing_core:
            print("  核心项可用，请检查上述警告。")

    core_ok = not missing_core and out.get("browser", {}).get("ok", False)
    if not core_ok:
        return 2
    if a.strict and out["issues"]:
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
