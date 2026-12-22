"""统一路径：数据根目录可用 QS_DATA_DIR 覆盖（默认项目/安装目录下的 data/）。"""
from __future__ import annotations

import os
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def data_root() -> Path:
    env = os.environ.get("QS_DATA_DIR", "").strip()
    if env:
        return Path(env).expanduser().resolve()
    return ROOT / "data"
