"""v0.4.9-01/05：默认入口开关（可回退）。

config/entry.json 的 default 决定「启动量化工作台.cmd」打开新工作台
（workbench）还是旧版 pi-web（legacy）。切换失败或排障时改回 legacy
即可回退，不动任何用户资料；坏配置/缺文件按新工作台默认且不改原件。
"""
from __future__ import annotations

import json
import os
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CHOICES = ("workbench", "legacy")
DEFAULT = "workbench"


def config_path() -> Path:
    env = os.environ.get("THESISFOLIO_ENTRY_CONFIG", "").strip()
    return Path(env).expanduser() if env else ROOT / "config" / "entry.json"


def read_default(path: Path | None = None) -> str:
    p = Path(path) if path else config_path()
    try:
        data = json.loads(p.read_text(encoding="utf-8"))
    except Exception:
        return DEFAULT
    value = str(data.get("default", "")).strip() if isinstance(data, dict) else ""
    return value if value in CHOICES else DEFAULT


def set_default(path: Path | None, choice: str) -> Path:
    if choice not in CHOICES:
        raise ValueError(f"default 只能是 {CHOICES}，收到 {choice!r}")
    p = Path(path) if path else config_path()
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp = p.with_suffix(p.suffix + ".tmp")
    tmp.write_text(json.dumps({"default": choice}, ensure_ascii=False, indent=2) + "\n",
                   encoding="utf-8")
    tmp.replace(p)  # 原子替换，中途失败保留旧配置
    return p
