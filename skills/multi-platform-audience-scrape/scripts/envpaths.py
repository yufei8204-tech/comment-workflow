# -*- coding: utf-8 -*-
"""统一数据目录：SCRAPE_DATA_DIR 优先；未设置时用 <当前工作目录>/scrape-data。

这样 skill 安装目录只读时也能运行：不要依赖 skill 目录本身可写。
"""
from __future__ import annotations

import os
from pathlib import Path


def data_dir() -> Path:
    raw = os.environ.get("SCRAPE_DATA_DIR", "").strip()
    if raw:
        return Path(raw).expanduser()
    return Path.cwd() / "scrape-data"
