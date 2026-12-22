"""vnpy_duckdb — read-only Parquet/DuckDB bar database adapter for vnpy 4.x.

Settings (vt_setting.json):
  database.name     = "duckdb"
  database.database = <directory with _overview.json + parquet shards; relative to the
                       .vntrader parent directory (i.e. install root) is accepted>
  database.timezone = "Asia/Shanghai"   (recommended, deterministic on any machine)

Layout expected under database.database:
  _overview.json  : [{symbol, exchange, interval, count, start, end, files:[relative parquet paths]}]
  1m/<symbol>/*.parquet, d/<symbol>/*.parquet
"""
from __future__ import annotations

import json
from datetime import datetime
from pathlib import Path

import duckdb

from vnpy.trader.constant import Exchange, Interval
from vnpy.trader.database import DB_TZ, BarOverview, BaseDatabase, TickOverview
from vnpy.trader.object import BarData, TickData
from vnpy.trader.setting import SETTINGS

_COLS = "datetime, volume, turnover, open_interest, open_price, high_price, low_price, close_price"


def _resolve_root(value: str) -> Path:
    p = Path(value)
    if p.is_absolute():
        return p
    # 相对路径：优先相对 .vntrader 的父目录（安装根目录），其次相对当前工作目录
    for base in (Path(__file__).resolve(),):
        del base
    try:
        from vnpy.trader.utility import TRADER_DIR
        cand = Path(TRADER_DIR) / p
        if (cand / "_overview.json").exists():
            return cand
    except Exception:
        pass
    return p.resolve()


class Database(BaseDatabase):
    """Parquet 分片只读适配器；接口语义对齐 vnpy_postgresql。"""

    def __init__(self) -> None:
        self.root = _resolve_root(str(SETTINGS["database.database"]))
        self._entries: list[dict] | None = None
        self._stamp: float | None = None

    # ---------- 元数据 ----------
    def _overview_entries(self) -> list[dict]:
        path = self.root / "_overview.json"
        stamp = path.stat().st_mtime if path.exists() else None
        if self._entries is None or stamp != self._stamp:
            self._entries = json.loads(path.read_text(encoding="utf-8")) if path.exists() else []
            self._stamp = stamp
        return self._entries

    def _files_for(self, symbol: str, exchange: Exchange, interval: Interval) -> list[str]:
        files: list[str] = []
        for e in self._overview_entries():
            if e["symbol"] == symbol and e["exchange"] == exchange.value and e["interval"] == interval.value:
                files.extend((self.root / rel).as_posix() for rel in e["files"])
        return files

    # ---------- 读取 ----------
    def load_bar_data(self, symbol: str, exchange: Exchange, interval: Interval,
                      start: datetime, end: datetime) -> list[BarData]:
        files = self._files_for(symbol, exchange, interval)
        if not files:
            return []
        con = duckdb.connect()
        try:
            df = con.execute(
                f"SELECT {_COLS} FROM read_parquet(?) "
                "WHERE symbol = ? AND exchange = ? AND interval = ? "
                "AND datetime >= ? AND datetime <= ? ORDER BY datetime",
                [files, symbol, exchange.value, interval.value, start, end],
            ).df()
        finally:
            con.close()
        bars: list[BarData] = []
        for r in df.itertuples(index=False):
            dt = r.datetime.to_pydatetime() if hasattr(r.datetime, "to_pydatetime") else r.datetime
            bars.append(BarData(
                gateway_name="DB",
                symbol=symbol, exchange=exchange, interval=interval,
                datetime=dt.replace(tzinfo=DB_TZ),
                volume=float(r.volume), turnover=float(r.turnover),
                open_interest=float(r.open_interest),
                open_price=float(r.open_price), high_price=float(r.high_price),
                low_price=float(r.low_price), close_price=float(r.close_price),
            ))
        return bars

    def load_tick_data(self, symbol, exchange, start, end) -> list[TickData]:
        return []

    def get_bar_overview(self) -> list[BarOverview]:
        out: list[BarOverview] = []
        for e in self._overview_entries():
            try:
                ex = Exchange(e["exchange"])
                iv = Interval(e["interval"])
            except ValueError:
                continue  # 自定义/非 vnpy 交易所或周期：仅数据湖工具可见
            out.append(BarOverview(
                symbol=e["symbol"], exchange=ex, interval=iv,
                count=int(e["count"]), start=datetime.fromisoformat(e["start"]), end=datetime.fromisoformat(e["end"]),
            ))
        return out

    def get_tick_overview(self) -> list[TickOverview]:
        return []

    # ---------- 写入（只读适配器，保留接口） ----------
    def save_bar_data(self, bars, stream=False) -> bool:
        raise NotImplementedError("vnpy_duckdb is a read-only adapter")

    def save_tick_data(self, ticks, stream=False) -> bool:
        raise NotImplementedError("vnpy_duckdb is a read-only adapter")

    def delete_bar_data(self, symbol, exchange, interval) -> int:
        raise NotImplementedError("vnpy_duckdb is a read-only adapter")

    def delete_tick_data(self, symbol, exchange) -> int:
        raise NotImplementedError("vnpy_duckdb is a read-only adapter")
