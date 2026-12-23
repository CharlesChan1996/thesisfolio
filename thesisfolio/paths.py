"""统一路径：数据根目录可用 THESISFOLIO_DATA_DIR 覆盖（兼容 QS_DATA_DIR）；默认项目/安装目录下的 data/。"""
from __future__ import annotations

import os
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def env_value(name: str, legacy: str | None = None) -> str:
    """读取新名称环境变量；未设置时兼容旧 QS_* 名称。"""
    value = os.environ.get(name, "").strip()
    if not value and legacy:
        value = os.environ.get(legacy, "").strip()
    return value


def data_root() -> Path:
    env = env_value("THESISFOLIO_DATA_DIR", "QS_DATA_DIR")
    if env:
        return Path(env).expanduser().resolve()
    return ROOT / "data"


def research_root() -> Path:
    """研究知识目录（raw 快照、导出、主题页）：默认 ROOT/research，可用 THESISFOLIO_RESEARCH_DIR 覆盖（兼容 QS_RESEARCH_DIR）。"""
    env = env_value("THESISFOLIO_RESEARCH_DIR", "QS_RESEARCH_DIR")
    if env:
        return Path(env).expanduser().resolve()
    return ROOT / "research"


def research_db() -> Path:
    """研究数据库：默认数据根目录下 research.db。"""
    return data_root() / "research.db"
