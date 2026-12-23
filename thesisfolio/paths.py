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


def research_root() -> Path:
    """研究知识目录（raw 快照、导出、主题页）：默认 ROOT/research，可用 QS_RESEARCH_DIR 覆盖。"""
    env = os.environ.get("QS_RESEARCH_DIR", "").strip()
    if env:
        return Path(env).expanduser().resolve()
    return ROOT / "research"


def research_db() -> Path:
    """研究数据库：默认数据根目录下 research.db。"""
    return data_root() / "research.db"
