"""统一 Parquet 数据湖：所有行情以 Parquet 存放于 data/bars，附带 _overview.json。

与 vnpy_duckdb 兼容：每个数据集含列
  symbol, exchange, interval, datetime, volume, turnover, open_interest,
  open_price, high_price, low_price, close_price, market, source, adj
文件名：data/bars/<interval>/<symbol>_<exchange>.parquet
"""
from __future__ import annotations

import json
import os
from datetime import datetime
from pathlib import Path

import duckdb
import pandas as pd

from .paths import ROOT, data_root

DATA_DIR = data_root()
BARS_DIR = DATA_DIR / "bars"
OVERVIEW_FILE = BARS_DIR / "_overview.json"

SCHEMA = ["symbol", "exchange", "interval", "datetime", "volume", "turnover", "open_interest",
          "open_price", "high_price", "low_price", "close_price", "market", "source", "adj"]


def _safe(name: str) -> str:
    return "".join(ch if (ch.isalnum() or ch in "._-") else "_" for ch in str(name))


def dataset_file(symbol: str, exchange: str, interval: str) -> Path:
    return BARS_DIR / interval / f"{_safe(symbol)}_{_safe(exchange)}.parquet"


def load_overview() -> list[dict]:
    if not OVERVIEW_FILE.exists():
        return []
    try:
        return json.loads(OVERVIEW_FILE.read_text(encoding="utf-8"))
    except Exception:
        return []


def save_overview(entries: list[dict]) -> None:
    BARS_DIR.mkdir(parents=True, exist_ok=True)
    entries = sorted(entries, key=lambda e: (e.get("interval", ""), e.get("symbol", ""), e.get("exchange", "")))
    tmp = OVERVIEW_FILE.with_suffix(".tmp")
    tmp.write_text(json.dumps(entries, ensure_ascii=False, indent=1), encoding="utf-8")
    os.replace(tmp, OVERVIEW_FILE)


def upsert_overview(entry: dict) -> None:
    entries = load_overview()
    entries = [e for e in entries if not (
        e.get("symbol") == entry["symbol"] and e.get("exchange") == entry["exchange"] and e.get("interval") == entry["interval"])]
    entries.append(entry)
    save_overview(entries)


OHLC_COLS = ("open_price", "high_price", "low_price", "close_price")
VOLUME_COLS = ("volume", "turnover", "open_interest")


def normalize(df: pd.DataFrame) -> pd.DataFrame:
    df = df.copy()
    for col in SCHEMA:
        if col not in df.columns:
            df[col] = "" if col in ("market", "source", "adj", "symbol", "exchange", "interval") else 0.0
    df = df[SCHEMA]
    df["datetime"] = pd.to_datetime(df["datetime"])
    for col in (*OHLC_COLS, *VOLUME_COLS):
        df[col] = pd.to_numeric(df[col], errors="coerce").astype("float64")
    df = df.dropna(subset=["datetime", *OHLC_COLS])
    valid = (df[list(OHLC_COLS)] > 0).all(axis=1)
    valid &= df["high_price"] >= df[["open_price", "close_price"]].max(axis=1)
    valid &= df["low_price"] <= df[["open_price", "close_price"]].min(axis=1)
    df = df[valid].copy()
    if df.empty:
        raise ValueError("没有合法的 OHLC 数据行（价格必须为正，且 high/low 覆盖 open/close）")
    for col in VOLUME_COLS:
        df[col] = df[col].fillna(0.0)
    df = df.drop_duplicates(subset=["datetime"], keep="last").sort_values("datetime")
    return df.reset_index(drop=True)


def _read_parquet(path: Path) -> pd.DataFrame:
    con = duckdb.connect()
    try:
        return con.execute("SELECT * FROM read_parquet(?)", [path.as_posix()]).df()
    finally:
        con.close()


def dataset_adjust(symbol: str, exchange: str, interval: str) -> str:
    """读取已有 Parquet 的复权口径；用于兼容旧版 _overview.json 未记录 adj 的数据集。"""
    path = dataset_file(symbol, exchange, interval)
    if not path.exists():
        return ""
    try:
        old = _read_parquet(path)
    except Exception:
        return ""
    if len(old) and "adj" in old.columns:
        value = old["adj"].iloc[0]
        return "" if pd.isna(value) else str(value or "")
    return ""


def _write_parquet(df: pd.DataFrame, path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.stem + ".tmp.parquet")
    con = duckdb.connect()
    try:
        con.register("_df", df)
        con.execute(f"COPY (SELECT * FROM _df ORDER BY datetime) TO '{tmp.as_posix()}' (FORMAT PARQUET, COMPRESSION ZSTD)")
    finally:
        con.close()
    os.replace(tmp, path)


def write_bars(df: pd.DataFrame, *, symbol: str, exchange: str, interval: str, market: str,
               source: str, adjust: str = "", replace: bool = False) -> dict:
    df = df.copy()
    df["symbol"] = symbol
    df["exchange"] = exchange
    df["interval"] = interval
    df["market"] = market
    df["source"] = source
    df["adj"] = adjust or ""
    df = normalize(df)
    path = dataset_file(symbol, exchange, interval)
    if path.exists() and not replace:
        existing = next((e for e in load_overview()
                         if e.get("symbol") == symbol and e.get("exchange") == exchange
                         and e.get("interval") == interval), None)
        old_adj = existing.get("adj") if existing and "adj" in existing else None
        if old_adj is None:
            old_adj = dataset_adjust(symbol, exchange, interval)
        if old_adj != (adjust or ""):
            raise ValueError(f"复权口径不一致：已有 {old_adj or '不复权'}，新数据 {adjust or '不复权'}；拒绝合并")
        old = _read_parquet(path)
        df = normalize(pd.concat([old, df], ignore_index=True))
    _write_parquet(df, path)
    entry = dict(
        symbol=symbol, exchange=exchange, interval=interval, market=market, source=source,
        adj=adjust or "",
        count=int(len(df)),
        start=pd.Timestamp(df["datetime"].min()).strftime("%Y-%m-%d %H:%M:%S"),
        end=pd.Timestamp(df["datetime"].max()).strftime("%Y-%m-%d %H:%M:%S"),
        files=[path.relative_to(BARS_DIR).as_posix()],
    )
    upsert_overview(entry)
    return entry


def query_bars(symbol: str | None = None, interval: str | None = None, start: str | None = None,
               end: str | None = None, limit: int | None = None, exchange: str | None = None,
               market: str | None = None) -> pd.DataFrame:
    entries = load_overview()
    sel = [e for e in entries
           if (symbol is None or e["symbol"].upper() == str(symbol).upper())
           and (interval is None or e["interval"] == interval)
           and (exchange is None or e["exchange"].upper() == str(exchange).upper())
           and (market is None or e.get("market") == market)]
    files = [(BARS_DIR / rel).as_posix() for e in sel for rel in e.get("files", []) if (BARS_DIR / rel).exists()]
    if not files:
        return pd.DataFrame(columns=SCHEMA)
    where = ["1=1"]
    params: list = [files]
    if symbol is not None:
        where.append("upper(symbol) = ?")
        params.append(str(symbol).upper())
    if interval is not None:
        where.append("interval = ?")
        params.append(interval)
    if start:
        where.append("datetime >= ?")
        params.append(pd.Timestamp(start).to_pydatetime())
    if end:
        where.append("datetime <= ?")
        params.append(pd.Timestamp(end).to_pydatetime())
    con = duckdb.connect()
    try:
        sql = f"SELECT * FROM read_parquet(?) WHERE {' AND '.join(where)} ORDER BY datetime"
        df = con.execute(sql, params).df()
    finally:
        con.close()
    if limit and len(df) > int(limit):
        df = df.tail(int(limit)).reset_index(drop=True)
    return df


def summary() -> list[dict]:
    rows = []
    for e in load_overview():
        rows.append(dict(symbol=e.get("symbol"), exchange=e.get("exchange"), interval=e.get("interval"),
                         market=e.get("market", ""), source=e.get("source", ""), count=e.get("count", 0),
                         start=e.get("start", ""), end=e.get("end", "")))
    return rows
