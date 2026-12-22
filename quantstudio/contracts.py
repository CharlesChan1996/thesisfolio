"""合约静态信息：乘数（index_contract.csv）与最小变动价位（priceticks.csv）

品种键统一为 "品种大写.交易所"，例如 I888.DCE / i99.DCE / i2601.DCE -> I.DCE
"""
from __future__ import annotations

import csv
from pathlib import Path

from .config import load_settings


def get_product_key(vt_symbol: str) -> str:
    symbol, exchange = vt_symbol.split(".")
    variety = "".join(ch for ch in symbol if not ch.isdigit()).upper()
    return f"{variety}.{exchange.upper()}"


def _read_map(path: Path, value_col: str) -> dict[str, float]:
    out: dict[str, float] = {}
    if not path.exists():
        return out
    with open(path, "r", encoding="utf-8-sig", newline="") as f:
        for row in csv.DictReader(f):
            key_src = row.get("vt_symbol") or row.get("product_key")
            out[get_product_key(key_src)] = float(row[value_col])
    return out


def load_contract_sizes(reference_dir: Path | None = None, path: Path | str | None = None) -> dict[str, float]:
    """path 指定时读该文件（如 reference/legacy/index_contract_2022.csv，用于复现旧回测）"""
    if path:
        return _read_map(Path(path), "contract_size")
    reference_dir = reference_dir or load_settings().reference_dir
    return _read_map(reference_dir / "index_contract.csv", "contract_size")


def load_fee_table(reference_dir: Path | None = None) -> dict[str, dict]:
    """reference/contracts.csv（由 scripts/build_reference.py 生成）：乘数、tick、交易所手续费"""
    reference_dir = reference_dir or load_settings().reference_dir
    path = reference_dir / "contracts.csv"
    out: dict[str, dict] = {}
    if not path.exists():
        return out
    with open(path, "r", encoding="utf-8-sig", newline="") as f:
        for row in csv.DictReader(f):
            out[row["product_key"]] = row
    return out


def load_priceticks(reference_dir: Path | None = None) -> dict[str, float]:
    reference_dir = reference_dir or load_settings().reference_dir
    return _read_map(reference_dir / "priceticks.csv", "pricetick")
