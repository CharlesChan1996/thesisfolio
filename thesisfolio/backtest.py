"""回测：组合回测引擎（磁盘缓存 / 多进程）+ 真实合约成交模拟 + 结果归档

数据来源（配置 [data] source）
- "db"（默认）：数据库 888 比例后复权主连。信号、成交、盈亏都用复权价（旧口径，复现历史结果用）。
- "continuous"：scripts/build_continuous.py 生成的主力连续（data/continuous/）。
    K线价格 = 当天主力合约的真实价格；bar.extra["adj"] = 价差复权偏移，策略在“真实价+adj”上算信号；
    换月：按换月日旧合约开盘价平仓、新合约开盘价开仓 —— 修正连续价格跳空带来的假盈亏，并计手续费和滑点；
    bar.extra 里有当日涨跌停价，可禁止封板成交（[cost] block_limit_fill）。

手续费（[cost] commission）
- "flat"：统一按成交额比例 rate
- "reference"：reference/contracts.csv 的等效费率（按手收费的品种只是近似）
- "exact"：逐笔按交易所标准：开仓 / 平昨 / 平今，按成交额或按手（需要真实价格，配合 source="continuous"）

并行（自动按 CPU 线程数和可用内存决定进程数，见 parallel.py）：
- 首次读库/读主连文件：每个合约一个进程并行生成缓存；
- 批量回测：每个配置一个进程；参数优化：每个子进程只装一次数据。
"""
from __future__ import annotations

import csv
import gc
import inspect
import json
import os
import pickle
import shutil
import time
from bisect import bisect_left
from collections import defaultdict
from concurrent.futures import ProcessPoolExecutor, as_completed
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from functools import partial
from multiprocessing import get_context
from pathlib import Path
from typing import Any, Callable

import numpy as np
import pandas as pd

from vnpy.trader.constant import Direction, Interval, Offset, Status
from vnpy.trader.database import get_database
from vnpy.trader.object import BarData
from vnpy.trader.utility import extract_vt_symbol
from vnpy_portfoliostrategy.backtesting import BacktestingEngine
from vnpy.trader.optimize import OptimizationSetting
from vnpy.trader import optimize as vt_optimize

try:
    from vnpy.trader.database import DB_TZ
except Exception:  # pragma: no cover
    from zoneinfo import ZoneInfo
    DB_TZ = ZoneInfo("Asia/Shanghai")

from .config import BacktestConfig, ROOT, load_backtest_config, load_settings
from .contracts import get_product_key, load_contract_sizes, load_fee_table, load_priceticks
from .parallel import cpu_threads, mem_available_gb, process_rss_gb, resolve_workers


NO_POOL_ENV = "QS_NO_PROCESS_POOL"     # 子进程里禁止再开进程池
_MEM_CACHE: dict[str, list] = {}       # 优化子进程内的K线缓存（同一进程只读一次磁盘）

# (vt_symbol, interval_value, start, end, cache_path, source_file)  source_file 为空 = 数据库
CacheTask = tuple


# ----------------------------------------------------------------------------
# 主连文件 / 交易日历 / 手续费 工具
# ----------------------------------------------------------------------------
def continuous_dir() -> Path:
    return load_settings().cache_dir.parent / "continuous"


def continuous_file(vt_symbol: str) -> Path:
    return continuous_dir() / f"{get_product_key(vt_symbol)}_1m.parquet"


def load_tdays() -> np.ndarray:
    p = load_settings().raw_data_dir / "database4" / "tdays.json"
    return np.array(sorted(json.loads(p.read_text(encoding="utf-8"))), dtype="datetime64[D]")


def trading_day_of(dt: datetime, tdays: np.ndarray) -> np.datetime64:
    """夜盘（18 点后、6 点前）归属下一个交易日"""
    d = np.datetime64(dt.date(), "D")
    if dt.hour >= 18:
        i = np.searchsorted(tdays, d, side="right")
    elif dt.hour < 6:
        i = np.searchsorted(tdays, d - np.timedelta64(1, "D"), side="right")
    else:
        i = np.searchsorted(tdays, d, side="left")
    return tdays[min(i, len(tdays) - 1)]


def _num(x, default: float = 0.0) -> float:
    try:
        v = float(x)
    except (TypeError, ValueError):
        return default
    return default if v != v else v


def fee_of(row: dict, kind: str, price: float, volume: float, size: float) -> float:
    """kind: open / close / closetoday"""
    return abs(volume) * (price * size * _num(row.get(f"{kind}_rate")) + _num(row.get(f"{kind}_fixed")))


def load_rolls(vt_symbols: list[str], start: datetime, end: datetime) -> pd.DataFrame:
    p = continuous_dir() / "rolls.csv"
    if not p.exists():
        return pd.DataFrame()
    df = pd.read_csv(p, encoding="utf-8-sig")
    keys = {get_product_key(v): v for v in vt_symbols}
    df["vt_symbol"] = df["product_key"].map(keys)
    df = df[df["vt_symbol"].notna()].copy()
    sw = pd.to_datetime(df["switch_dt"])
    df = df[(sw >= pd.Timestamp(start)) & (sw < pd.Timestamp(end))]
    return df.reset_index(drop=True)


# ----------------------------------------------------------------------------
# 缓存
# ----------------------------------------------------------------------------
def _bars_from_db(vt_symbol: str, interval_value: str, start: datetime, end: datetime) -> list[BarData]:
    database = get_database()
    symbol, exchange = extract_vt_symbol(vt_symbol)
    interval = Interval(interval_value)
    bars: list[BarData] = []
    cur = start
    while cur < end:  # 按年分段读
        nxt = min(datetime(cur.year + 1, 1, 1), end)
        bars.extend(database.load_bar_data(symbol, exchange, interval, cur, nxt))
        cur = nxt + timedelta(seconds=1)
    seen: set = set()
    uniq = []
    for b in bars:
        if b.datetime not in seen:
            seen.add(b.datetime)
            uniq.append(b)
    return uniq


def _read_continuous_frame(source_file: str):
    if source_file.endswith(".parquet"):
        import duckdb
        con = duckdb.connect()
        try:
            return con.execute("SELECT * FROM read_parquet(?)", [source_file]).df()
        finally:
            con.close()
    return pd.read_pickle(source_file)


def _bars_from_continuous(vt_symbol: str, start: datetime, end: datetime, source_file: str) -> list[BarData]:
    df = _read_continuous_frame(source_file)
    dt = pd.to_datetime(df["datetime"])
    df = df[(dt >= pd.Timestamp(start)) & (dt < pd.Timestamp(end))].reset_index(drop=True)
    symbol, exchange = extract_vt_symbol(vt_symbol)

    dts = [d.replace(tzinfo=DB_TZ) for d in pd.DatetimeIndex(pd.to_datetime(df["datetime"])).to_pydatetime()]
    cols = {k: df[k].to_numpy() for k in
            ("open", "high", "low", "close", "volume", "turnover", "open_interest",
             "adj", "limit_up", "limit_down", "contract", "trading_date")}
    extras: dict[str, dict] = {}   # 同一交易日的K线共用一个 extra 字典，省内存
    bars: list[BarData] = []
    for i, d in enumerate(dts):
        td = cols["trading_date"][i]
        ex = extras.get(td)
        if ex is None:
            ex = {"adj": _num(cols["adj"][i]), "contract": cols["contract"][i], "trading_date": td,
                  "limit_up": _num(cols["limit_up"][i]), "limit_down": _num(cols["limit_down"][i])}
            extras[td] = ex
        bar = BarData(
            gateway_name="DB", symbol=symbol, exchange=exchange, datetime=d, interval=Interval.MINUTE,
            volume=_num(cols["volume"][i]), turnover=_num(cols["turnover"][i]),
            open_interest=_num(cols["open_interest"][i]),
            open_price=float(cols["open"][i]), high_price=float(cols["high"][i]),
            low_price=float(cols["low"][i]), close_price=float(cols["close"][i]),
        )
        bar.extra = ex
        bars.append(bar)
    return bars


def _build_cache(vt_symbol: str, interval_value: str, start: datetime, end: datetime,
                 path_str: str, source_file: str = ""):
    """生成一个合约的缓存文件（可在子进程中运行）"""
    t0 = time.time()
    if source_file:
        bars = _bars_from_continuous(vt_symbol, start, end, source_file)
    else:
        bars = _bars_from_db(vt_symbol, interval_value, start, end)
    path = Path(path_str)
    tmp = path.with_name(path.name + f".{os.getpid()}.tmp")
    with open(tmp, "wb") as f:
        pickle.dump(bars, f, protocol=pickle.HIGHEST_PROTOCOL)
    os.replace(tmp, path)
    return vt_symbol, len(bars), time.time() - t0


def _read_cache(path: str, keep_in_memory: bool = False) -> list[BarData]:
    if keep_in_memory and path in _MEM_CACHE:
        return _MEM_CACHE[path]
    with open(path, "rb") as f:
        bars = pickle.load(f)
    if keep_in_memory:
        _MEM_CACHE[path] = bars
    return bars


def build_caches(tasks: list[CacheTask], output: Callable = print, workers: int | None = None) -> None:
    """并行生成缺失的缓存"""
    missing: dict[str, CacheTask] = {}
    for t in tasks:
        if not Path(t[4]).exists():
            missing[t[4]] = t
    if not missing:
        return

    settings = load_settings()
    if os.environ.get(NO_POOL_ENV):
        n = 1
    else:
        n = resolve_workers(
            workers or settings.load_workers, cap=len(missing),
            per_task_gb=1.5, reserve_gb=settings.reserve_mem_gb, default_cap=12,
        )

    output(f"需要生成 {len(missing)} 个合约的缓存，并行进程数 {n}")
    t0 = time.time()
    if n <= 1:
        for t in missing.values():
            vt, cnt, el = _build_cache(*t)
            output(f"{vt} 完成 {cnt:,} 根，{el:.0f}s")
    else:
        with ProcessPoolExecutor(max_workers=n, mp_context=get_context("spawn")) as ex:
            futs = [ex.submit(_build_cache, *t) for t in missing.values()]
            for f in as_completed(futs):
                vt, cnt, el = f.result()
                output(f"{vt} 完成 {cnt:,} 根，{el:.0f}s")
    output(f"生成缓存总耗时 {time.time() - t0:.0f}s")


# ----------------------------------------------------------------------------
# 引擎
# ----------------------------------------------------------------------------
class CachedBacktestingEngine(BacktestingEngine):
    """带缓存的组合回测引擎；qs 选项见 build_engine_options()"""

    cache_dir: Path | None = None
    keep_in_memory: bool = False
    qs: dict | None = None
    qs_stats: dict | None = None
    qs_roll_detail: list | None = None
    blocked_order_bars: int = 0

    def __init__(self) -> None:
        super().__init__()
        self._reset_margin_account()

    def _reset_margin_account(self) -> None:
        self.account_positions: dict[str, int] = {}
        self.account_average_prices: dict[str, float] = {}
        self.account_realized_pnl = 0.0
        self.account_costs = 0.0
        self.account_last_open_td: dict[str, Any] = {}
        self.margin_rejected_orders = 0
        self.margin_partial_orders = 0
        self.margin_open_fills = 0
        self.account_roll_events = 0
        self.max_margin_used = 0.0
        self.max_margin_utilization = 0.0
        self.min_free_margin = float("inf")
        self.account_rolls_by_dt: dict[datetime, list] = defaultdict(list)
        if self._opt("apply_roll_cost", True):
            rolls = self._opt("rolls")
            if rolls is not None and len(rolls):
                for row in rolls.itertuples(index=False):
                    roll_dt = pd.Timestamp(row.switch_dt).to_pydatetime()
                    if roll_dt.tzinfo is None:
                        roll_dt = roll_dt.replace(tzinfo=DB_TZ)
                    else:
                        roll_dt = roll_dt.astimezone(DB_TZ)
                    self.account_rolls_by_dt[roll_dt].append(row)

    def run_backtesting(self) -> None:
        self._reset_margin_account()
        super().run_backtesting()

    def _opt(self, key: str, default=None):
        return (self.qs or {}).get(key, default)

    def _account_equity(self) -> float:
        unrealized = 0.0
        for vt_symbol, pos in self.account_positions.items():
            bar = self.bars.get(vt_symbol)
            if not pos or not bar:
                continue
            average = self.account_average_prices.get(vt_symbol, bar.close_price)
            sign = 1 if pos > 0 else -1
            unrealized += sign * abs(pos) * (bar.close_price - average) * self.sizes[vt_symbol]
        return self.capital + self.account_realized_pnl + unrealized - self.account_costs

    def _margin_used(self) -> float:
        margin_rates = self._opt("margin_rates", {})
        margin = 0.0
        for vt_symbol, pos in self.account_positions.items():
            bar = self.bars.get(vt_symbol)
            if not pos or not bar:
                continue
            rate = margin_rates.get(vt_symbol)
            if rate is None:
                raise KeyError(f"缺少 {vt_symbol} 的保证金率，无法执行资金约束")
            margin += abs(pos) * bar.close_price * self.sizes[vt_symbol] * rate
        return margin

    def _observe_margin(self) -> tuple[float, float, float]:
        equity = self._account_equity()
        used = self._margin_used()
        free = equity - used
        self.max_margin_used = max(self.max_margin_used, used)
        self.min_free_margin = min(self.min_free_margin, free)
        if equity > 0:
            self.max_margin_utilization = max(self.max_margin_utilization, used / equity)
        return equity, used, free

    def _affordable_open_volume(self, vt_symbol: str, fill_price: float) -> int:
        margin_rates = self._opt("margin_rates", {})
        rate = margin_rates.get(vt_symbol)
        if rate is None:
            raise KeyError(f"缺少 {vt_symbol} 的保证金率，无法执行资金约束")
        _, _, free_margin = self._observe_margin()
        size = self.sizes[vt_symbol]
        margin_per_contract = fill_price * size * rate
        if margin_per_contract <= 0:
            raise ValueError(f"{vt_symbol} 单手保证金必须大于 0，实际为 {margin_per_contract}")

        if self._opt("fee_mode", "flat") == "exact":
            fee_row = (self._opt("fees") or {}).get(get_product_key(vt_symbol))
            if fee_row is None:
                raise KeyError(f"reference/contracts.csv 缺少 {vt_symbol} 的手续费")
            fee_per_contract = fee_of(fee_row, "open", fill_price, 1, size)
        else:
            fee_per_contract = fill_price * size * self.rates.get(vt_symbol, 0.0)
        slippage_per_contract = size * self.slippages.get(vt_symbol, 0.0)
        required_per_contract = margin_per_contract + fee_per_contract + slippage_per_contract
        return int(max(0.0, free_margin) / required_per_contract)

    def _record_account_trade(self, trade) -> None:
        vt_symbol = trade.vt_symbol
        old_pos = self.account_positions.get(vt_symbol, 0)
        old_average = self.account_average_prices.get(vt_symbol, 0.0)
        signed_volume = trade.volume if trade.direction == Direction.LONG else -trade.volume
        new_pos = old_pos + signed_volume
        size = self.sizes[vt_symbol]

        if old_pos == 0 or old_pos * signed_volume > 0:
            total = abs(old_pos) + abs(signed_volume)
            average = (
                (abs(old_pos) * old_average + abs(signed_volume) * trade.price) / total
                if total else 0.0
            )
        else:
            closed = min(abs(old_pos), abs(signed_volume))
            self.account_realized_pnl += (
                closed * (trade.price - old_average) * (1 if old_pos > 0 else -1) * size
            )
            if new_pos == 0:
                average = 0.0
            elif old_pos * new_pos < 0:
                average = trade.price
            else:
                average = old_average

        self.account_positions[vt_symbol] = new_pos
        self.account_average_prices[vt_symbol] = average

        fee_mode = self._opt("fee_mode", "flat")
        if fee_mode == "exact":
            fees = self._opt("fees") or {}
            row = fees.get(get_product_key(vt_symbol))
            if row is None:
                raise KeyError(f"reference/contracts.csv 缺少 {vt_symbol} 的手续费")
            tdays = self._opt("tdays")
            td = trading_day_of(trade.datetime, tdays) if tdays is not None else trade.datetime.date()
            if trade.offset == Offset.OPEN:
                kind = "open"
                self.account_last_open_td[vt_symbol] = td
            else:
                kind = "closetoday" if self.account_last_open_td.get(vt_symbol) == td else "close"
            fee = fee_of(row, kind, trade.price, trade.volume, size)
        else:
            fee = abs(trade.volume) * trade.price * size * self.rates.get(vt_symbol, 0.0)

        slip = abs(trade.volume) * size * self.slippages.get(vt_symbol, 0.0)
        self.account_costs += fee + slip
        if trade.offset == Offset.OPEN:
            self.margin_open_fills += 1
        self._observe_margin()

    def _apply_account_rolls(self) -> None:
        for roll in self.account_rolls_by_dt.get(self.datetime, []):
            vt_symbol = roll.vt_symbol
            pos = self.account_positions.get(vt_symbol, 0)
            if not pos:
                continue

            size = self.sizes[vt_symbol]
            old_price = float(roll.old_price)
            new_price = float(roll.new_price)
            lots = abs(pos)
            average = self.account_average_prices[vt_symbol]
            self.account_realized_pnl += pos * (old_price - average) * size
            self.account_average_prices[vt_symbol] = new_price

            if self._opt("fee_mode", "flat") == "exact":
                fee_row = (self._opt("fees") or {}).get(get_product_key(vt_symbol))
                if fee_row is None:
                    raise KeyError(f"reference/contracts.csv 缺少 {vt_symbol} 的手续费")
                fee = (
                    fee_of(fee_row, "close", old_price, lots, size)
                    + fee_of(fee_row, "open", new_price, lots, size)
                )
            else:
                rate = self.rates.get(vt_symbol, 0.0)
                fee = lots * size * rate * (old_price + new_price)

            slip = 2 * lots * size * self.slippages.get(vt_symbol, 0.0)
            self.account_costs += fee + slip
            self.account_roll_events += 1
            self._observe_margin()

    @staticmethod
    def _cross_price(order, bar) -> float | None:
        if order.direction == Direction.LONG and order.price >= bar.low_price > 0:
            return min(order.price, bar.open_price)
        if order.direction == Direction.SHORT and order.price <= bar.high_price and bar.high_price > 0:
            return max(order.price, bar.open_price)
        return None

    def _cancel_for_margin(self, order) -> None:
        self.active_limit_orders.pop(order.vt_orderid, None)
        order.status = Status.CANCELLED
        self.strategy.update_order(order)
        self.margin_rejected_orders += 1

    # ---------------- 数据
    def cache_tasks(self) -> list[CacheTask]:
        if not self.end:
            self.end = datetime.now()
        cache_dir = Path(self.cache_dir or load_settings().cache_dir)
        cache_dir.mkdir(parents=True, exist_ok=True)
        tasks: list[CacheTask] = []

        if self._opt("source", "db") == "continuous":
            if self.interval != Interval.MINUTE:
                raise ValueError("continuous 数据源目前只支持 1m")
            for vt_symbol in self.vt_symbols:
                src = continuous_file(vt_symbol)
                if not src.exists():
                    self.output(f"[警告] 没有 {src.name}，请先运行 scripts/build_continuous.py；{vt_symbol} 已跳过")
                    continue
                st = src.stat()
                name = (f"{vt_symbol}_cont_{self.start:%Y%m%d}_{self.end:%Y%m%d}_"
                        f"{st.st_size}_{int(st.st_mtime)}.pkl")
                tasks.append((vt_symbol, self.interval.value, self.start, self.end, str(cache_dir / name), str(src)))
            return tasks

        overviews = {
            (o.symbol, o.exchange.value, o.interval.value): o
            for o in get_database().get_bar_overview()
        }
        for vt_symbol in self.vt_symbols:
            symbol, exchange = extract_vt_symbol(vt_symbol)
            ov = overviews.get((symbol, exchange.value, self.interval.value))
            if ov is None:
                self.output(f"[警告] 数据库中没有 {vt_symbol} {self.interval.value} 数据，已跳过")
                continue
            stamp = f"{ov.count}_{ov.end:%Y%m%d%H%M}"
            name = f"{vt_symbol}_{self.interval.value}_{self.start:%Y%m%d}_{self.end:%Y%m%d}_{stamp}.pkl"
            tasks.append((vt_symbol, self.interval.value, self.start, self.end, str(cache_dir / name), ""))
        return tasks

    def load_data(self) -> None:
        self.output("开始加载历史数据")
        if not self.end:
            self.end = datetime.now()
        if self.start >= self.end:
            self.output("起始日期必须小于结束日期")
            return

        self.history_data.clear()
        self.dts.clear()

        tasks = self.cache_tasks()
        build_caches(tasks, self.output)

        for task in tasks:
            vt_symbol, path = task[0], task[4]
            try:
                bars = _read_cache(path, self.keep_in_memory)
            except Exception as e:  # 缓存损坏/版本不兼容 -> 重建
                self.output(f"{vt_symbol} 缓存读取失败（{e}），重新生成")
                Path(path).unlink(missing_ok=True)
                _build_cache(*task)
                bars = _read_cache(path, self.keep_in_memory)

            for bar in bars:
                self.history_data[(bar.datetime, vt_symbol)] = bar
                self.dts.add(bar.datetime)

            first = bars[0].datetime if bars else None
            last = bars[-1].datetime if bars else None
            self.output(f"{vt_symbol} 加载完成：{len(bars):,} 根  {first} ~ {last}")

        self.output("所有历史数据加载完成")

    # ---------------- 撮合：涨跌停封板不成交
    def cross_limit_order(self) -> None:
        if not self._opt("enforce_margin_limit", False):
            self._cross_without_margin_limit()
            return

        self._apply_account_rolls()
        blocked = {}
        if self._opt("block_limit_fill"):
            for oid, order in list(self.active_limit_orders.items()):
                bar = self.bars.get(order.vt_symbol)
                ex = getattr(bar, "extra", None) if bar else None
                if not ex:
                    continue
                up, dn = ex.get("limit_up") or 0, ex.get("limit_down") or 0
                if order.direction == Direction.LONG and up > 0 and bar.low_price >= up - 1e-9:
                    blocked[oid] = order
                elif order.direction == Direction.SHORT and dn > 0 and bar.high_price <= dn + 1e-9:
                    blocked[oid] = order
            for oid in blocked:
                self.active_limit_orders.pop(oid)
            self.blocked_order_bars += len(blocked)

        orders = list(self.active_limit_orders.items())
        orders.sort(key=lambda item: item[1].offset == Offset.OPEN)
        for oid, order in orders:
            if oid not in self.active_limit_orders:
                continue
            bar = self.bars.get(order.vt_symbol)
            if bar is None:
                continue
            fill_price = self._cross_price(order, bar)
            if fill_price is None:
                continue

            if order.offset == Offset.OPEN:
                affordable = self._affordable_open_volume(order.vt_symbol, fill_price)
                if affordable <= 0:
                    self._cancel_for_margin(order)
                    continue
                if affordable < order.volume:
                    order.volume = affordable
                    self.margin_partial_orders += 1

            other_orders = {
                other_id: other_order
                for other_id, other_order in self.active_limit_orders.items()
                if other_id != oid
            }
            self.active_limit_orders = {oid: order}
            old_trade_count = len(self.trades)
            super().cross_limit_order()
            filled_trades = list(self.trades.values())[old_trade_count:]
            remaining = self.active_limit_orders
            self.active_limit_orders = {**other_orders, **remaining}
            for trade in filled_trades:
                self._record_account_trade(trade)

        self.active_limit_orders.update(blocked)
        self._observe_margin()

    def _cross_without_margin_limit(self) -> None:
        blocked = {}
        if self._opt("block_limit_fill"):
            for oid, order in list(self.active_limit_orders.items()):
                bar = self.bars.get(order.vt_symbol)
                ex = getattr(bar, "extra", None) if bar else None
                if not ex:
                    continue
                up, dn = ex.get("limit_up") or 0, ex.get("limit_down") or 0
                # 整根K线都在涨停价：买不进；整根都在跌停价：卖不出
                if order.direction == Direction.LONG and up > 0 and bar.low_price >= up - 1e-9:
                    blocked[oid] = order
                elif order.direction == Direction.SHORT and dn > 0 and bar.high_price <= dn + 1e-9:
                    blocked[oid] = order
            for oid in blocked:
                self.active_limit_orders.pop(oid)
            self.blocked_order_bars += len(blocked)
        super().cross_limit_order()
        if blocked:
            self.active_limit_orders.update(blocked)

    # ---------------- 逐日盈亏：逐笔手续费 + 换月修正
    def calculate_result(self):
        df = super().calculate_result()
        if df is None or not len(df) or not self.qs:
            return df

        fee_mode = self._opt("fee_mode", "flat")
        fees = self._opt("fees") or {}
        tdays = self._opt("tdays")
        df = df.copy()
        df["roll_pnl"] = 0.0
        df["roll_count"] = 0
        trades = sorted(self.trades.values(), key=lambda t: t.datetime)
        index_dates = list(df.index)

        def day_slot(d):
            i = bisect_left(index_dates, d)
            return index_dates[min(i, len(index_dates) - 1)]

        def fee_row(vt):
            row = fees.get(get_product_key(vt))
            if row is None:
                raise KeyError(f"reference/contracts.csv 缺少 {vt} 的手续费")
            return row

        if fee_mode == "exact":
            comm: dict = defaultdict(float)
            last_open_td: dict = {}
            for t in trades:
                td = trading_day_of(t.datetime, tdays) if tdays is not None else t.datetime.date()
                if t.offset == Offset.OPEN:
                    kind = "open"
                    last_open_td[t.vt_symbol] = td
                else:
                    kind = "closetoday" if last_open_td.get(t.vt_symbol) == td else "close"
                comm[t.datetime.date()] += fee_of(fee_row(t.vt_symbol), kind, t.price, t.volume,
                                                  self.sizes[t.vt_symbol])
            df["commission"] = [comm.get(d, 0.0) for d in df.index]

        stats = {"blocked_order_bars": self.blocked_order_bars, "roll_events": 0,
                 "roll_pnl_adjust": 0.0, "roll_commission": 0.0, "roll_slippage": 0.0}
        detail = []
        rolls = self._opt("rolls") if self._opt("apply_roll_cost", True) else None
        if rolls is not None and len(rolls):
            timeline: dict = {}
            for t in trades:
                sgn = 1 if t.direction == Direction.LONG else -1
                times, poses = timeline.setdefault(t.vt_symbol, ([], []))
                times.append(t.datetime)
                poses.append((poses[-1] if poses else 0) + sgn * t.volume)

            for r in rolls.itertuples(index=False):
                vt = r.vt_symbol
                if vt not in timeline:
                    continue
                sw = pd.Timestamp(r.switch_dt).to_pydatetime().replace(tzinfo=DB_TZ)
                times, poses = timeline[vt]
                i = bisect_left(times, sw)
                pos = poses[i - 1] if i > 0 else 0
                if not pos:
                    continue
                size = self.sizes[vt]
                lots = abs(pos)
                old_p, new_p = float(r.old_price), float(r.new_price)
                pnl = -pos * float(r.gap) * size           # 去掉连续价格里的换月跳空
                if fee_mode == "exact":
                    row = fee_row(vt)
                    fee = fee_of(row, "close", old_p, lots, size) + fee_of(row, "open", new_p, lots, size)
                else:
                    fee = lots * size * self.rates.get(vt, 0) * (old_p + new_p)
                slip = 2 * lots * size * self.slippages.get(vt, 0)
                d = day_slot(sw.date())
                df.at[d, "roll_pnl"] += pnl
                df.at[d, "commission"] += fee
                df.at[d, "slippage"] += slip
                df.at[d, "roll_count"] += 1
                stats["roll_events"] += 1
                stats["roll_pnl_adjust"] += pnl
                stats["roll_commission"] += fee
                stats["roll_slippage"] += slip
                detail.append({"vt_symbol": vt, "switch_dt": r.switch_dt, "old": r.old, "new": r.new,
                               "pos": pos, "old_price": old_p, "new_price": new_p, "gap": r.gap,
                               "pnl_adjust": pnl, "commission": fee, "slippage": slip})

        df["net_pnl"] = df["total_pnl"] + df["roll_pnl"] - df["commission"] - df["slippage"]
        self.daily_df = df
        if self._opt("enforce_margin_limit", False):
            _, used, free = self._observe_margin()
            account_equity = self._account_equity()
            result_equity = self.capital + float(df["net_pnl"].sum())
            stats.update({
                "margin_rejected_orders": self.margin_rejected_orders,
                "margin_partial_orders": self.margin_partial_orders,
                "margin_open_fills": self.margin_open_fills,
                "margin_roll_events": self.account_roll_events,
                "max_margin_used": self.max_margin_used,
                "max_margin_utilization_pct": self.max_margin_utilization * 100,
                "ending_account_equity": account_equity,
                "account_equity_delta": account_equity - result_equity,
                "ending_margin_used": used,
                "ending_free_margin": free,
            })
        self.qs_stats = stats
        self.qs_roll_detail = detail
        return df


# ----------------------------------------------------------------------------
# 配置 -> 引擎参数
# ----------------------------------------------------------------------------
def load_object(path: str):
    """'strategies.turtle_strategy:TurtleStrategy' -> class"""
    import importlib
    import sys

    if str(ROOT) not in sys.path:
        sys.path.insert(0, str(ROOT))
    module_name, _, attr = path.partition(":")
    module = importlib.import_module(module_name)
    module = importlib.reload(module)  # Notebook 里改了策略代码可直接重跑
    return getattr(module, attr)


def resolve_end(cfg: BacktestConfig) -> datetime:
    """end 为空/latest 时，取这些合约数据的最早截止日 + 1 天"""
    if cfg.end:
        return cfg.end
    ends = []
    if cfg.data_source == "continuous":
        p = continuous_dir() / "meta.json"
        if p.exists():
            meta = json.loads(p.read_text(encoding="utf-8"))
            ends = [pd.Timestamp(meta[k]["end"]).to_pydatetime() for k in
                    (get_product_key(v) for v in cfg.vt_symbols) if k in meta]
    else:
        wanted = set(cfg.vt_symbols)
        for o in get_database().get_bar_overview():
            if f"{o.symbol}.{o.exchange.value}" in wanted and o.interval.value == cfg.interval:
                ends.append(o.end.replace(tzinfo=None))
    if not ends:
        return datetime.now()
    return datetime(*(min(ends) + timedelta(days=1)).timetuple()[:3])


def contract_file_path(cfg: BacktestConfig) -> Path | None:
    if not cfg.contract_file:
        return None
    p = Path(cfg.contract_file)
    return p if p.is_absolute() else ROOT / p


def build_engine_params(cfg: BacktestConfig) -> dict[str, Any]:
    sizes_map = load_contract_sizes(path=contract_file_path(cfg))
    ticks_map = load_priceticks() if cfg.use_real_priceticks else {}
    fee_map = load_fee_table() if cfg.commission in ("reference", "exact") else {}
    if cfg.commission == "exact" and cfg.data_source != "continuous":
        print("[警告] commission=exact 需要真实价格；当前用的是 888 复权价，按手收费会失真")

    sizes, priceticks, slippages, rates = {}, {}, {}, {}
    missing_tick = []
    for s in cfg.vt_symbols:
        key = get_product_key(s)
        if key not in sizes_map:
            raise KeyError(f"合约乘数表缺少 {s}（{key}）")
        sizes[s] = sizes_map[key]
        tick = ticks_map.get(key)
        if cfg.use_real_priceticks and tick is None:
            missing_tick.append(s)
        priceticks[s] = tick or cfg.default_pricetick
        slippages[s] = cfg.slippage_ticks * priceticks[s]
        if cfg.commission in ("reference", "exact"):
            fee = fee_map.get(key)
            if not fee or fee.get("open_rate") in (None, ""):
                raise KeyError(f"reference/contracts.csv 缺少 {s}（{key}）的手续费，请先运行 scripts/build_reference.py")
            rates[s] = 0.0 if cfg.commission == "exact" else float(fee["equiv_rate_ref"])
        else:
            rates[s] = cfg.rate
    if missing_tick:
        print(f"[警告] reference/priceticks.csv 缺少 {missing_tick}，使用默认 {cfg.default_pricetick}")

    return dict(
        vt_symbols=list(cfg.vt_symbols),
        interval=Interval(cfg.interval),
        start=cfg.start,
        end=resolve_end(cfg),
        rates=rates,
        slippages=slippages,
        sizes=sizes,
        priceticks=priceticks,
        capital=cfg.capital,
    )


def build_engine_options(cfg: BacktestConfig, params: dict) -> dict:
    keys = {get_product_key(s) for s in cfg.vt_symbols}
    opts: dict = {
        "source": cfg.data_source,
        "fee_mode": cfg.commission,
        "block_limit_fill": cfg.block_limit_fill,
        "apply_roll_cost": cfg.apply_roll_cost,
        "enforce_margin_limit": cfg.enforce_margin_limit,
    }
    if cfg.enforce_margin_limit:
        fee_table = load_fee_table()
        margin_rates = {}
        for vt_symbol in cfg.vt_symbols:
            key = get_product_key(vt_symbol)
            raw_rate = fee_table.get(key, {}).get("margin_rate_rq")
            try:
                margin_rate = float(raw_rate)
            except (TypeError, ValueError):
                raise KeyError(f"reference/contracts.csv 缺少 {key} 的 margin_rate_rq，无法执行资金约束")
            if margin_rate <= 0:
                raise ValueError(f"{key} 的 margin_rate_rq 必须大于 0，实际为 {margin_rate}")
            margin_rates[vt_symbol] = margin_rate
        opts["margin_rates"] = margin_rates
    if cfg.commission == "exact":
        opts["fees"] = {k: v for k, v in load_fee_table().items() if k in keys}
        opts["tdays"] = load_tdays()
    if cfg.data_source == "continuous":
        opts["rolls"] = load_rolls(cfg.vt_symbols, params["start"], params["end"])
    if cfg.block_limit_fill and cfg.data_source != "continuous":
        print("[警告] block_limit_fill 需要 continuous 数据里的涨跌停价，888 数据下不生效")
    return opts


def make_engine(cfg: BacktestConfig, params: dict | None = None, opts: dict | None = None) -> CachedBacktestingEngine:
    params = params or build_engine_params(cfg)
    engine = CachedBacktestingEngine()
    engine.cache_dir = load_settings().cache_dir
    engine.qs = opts if opts is not None else build_engine_options(cfg, params)
    engine.set_parameters(**params)
    return engine


def strategy_setting(cfg: BacktestConfig, override: dict | None = None) -> dict:
    setting = {**cfg.setting, **(override or {})}
    if contract_file_path(cfg):
        setting.setdefault("contract_file", str(contract_file_path(cfg)))
    return setting


@dataclass
class BacktestResult:
    engine: CachedBacktestingEngine
    daily: pd.DataFrame
    statistics: dict
    output_dir: Path | None
    summary_row: dict = field(default_factory=dict)


def run_backtest(
    cfg: BacktestConfig,
    setting_override: dict | None = None,
    save: bool = True,
    tag: str = "",
    write_summary: bool = True,
    verbose: bool = True,
) -> BacktestResult:
    strategy_class = load_object(cfg.strategy)
    params = build_engine_params(cfg)
    setting = strategy_setting(cfg, setting_override)

    engine = make_engine(cfg, params)
    if not verbose:
        engine.output = lambda msg: None
    engine.add_strategy(strategy_class, setting)
    engine.load_data()
    engine.run_backtesting()
    daily = engine.calculate_result()
    stats = engine.calculate_statistics(output=verbose)
    if engine.qs_stats:
        stats.update(engine.qs_stats)
        if verbose and (engine.qs_stats.get("roll_events") or engine.qs_stats.get("blocked_order_bars")):
            q = engine.qs_stats
            print(f"换月 {q['roll_events']} 次：跳空修正 {q['roll_pnl_adjust']:,.0f}，"
                  f"换月手续费 {q['roll_commission']:,.0f}，换月滑点 {q['roll_slippage']:,.0f}；"
                  f"因封板未成交的委托·K线 {q['blocked_order_bars']} 次")

    out_dir, row = (None, {})
    if save:
        out_dir, row = save_result(cfg, engine, daily, stats, params, setting, tag, write_summary)
    return BacktestResult(engine, daily, stats, out_dir, row)


# ----------------------------------------------------------------------------
# 批量回测（多个配置并行）
# ----------------------------------------------------------------------------
def warm_caches(cfgs: list[BacktestConfig]) -> dict[str, list[CacheTask]]:
    """先在主进程里并行把所有配置要用的缓存建好，子进程只读缓存"""
    all_tasks: dict[str, list[CacheTask]] = {}
    for cfg in cfgs:
        all_tasks[cfg.name] = make_engine(cfg).cache_tasks()
    build_caches([t for ts in all_tasks.values() for t in ts])
    return all_tasks


def run_config_worker(cfg_path: str, override: dict | None, tag: str) -> dict:
    """子进程：跑一个配置，返回 summary 行（summary.csv 由主进程统一写入）"""
    os.environ[NO_POOL_ENV] = "1"
    cfg = load_backtest_config(cfg_path)
    res = run_backtest(cfg, override, save=True, tag=tag, write_summary=False, verbose=False)
    return res.summary_row


def run_batch(cfgs: list[BacktestConfig], override: dict | None = None, tag: str = "", jobs: int = 0) -> pd.DataFrame:
    settings = load_settings()
    tasks = warm_caches(cfgs)

    # 估算单个配置的内存：缓存文件大小 × 8 + 0.8GB
    per_gb = max(
        sum(Path(t[4]).stat().st_size for t in ts if Path(t[4]).exists()) * 8 / 2**30 + 0.8
        for ts in tasks.values()
    )
    n = resolve_workers(jobs, cap=len(cfgs), per_task_gb=per_gb, reserve_gb=settings.reserve_mem_gb)
    print(f"批量回测 {len(cfgs)} 个配置：每个约 {per_gb:.1f} GB，可用内存 {mem_available_gb() or 0:.1f} GB，"
          f"并行 {n} 个进程")

    rows = []
    with ProcessPoolExecutor(max_workers=n, mp_context=get_context("spawn")) as ex:
        futs = {ex.submit(run_config_worker, str(c.source_file), override, tag): c.name for c in cfgs}
        for f in as_completed(futs):
            name = futs[f]
            try:
                row = f.result()
            except Exception as e:
                print(f"[失败] {name}: {e!r}")
                continue
            append_summary(row)
            rows.append(row)
            print(f"[完成] {name}: 收益 {row.get('total_return')}%  回撤 {row.get('max_ddpercent')}%  "
                  f"Sharpe {row.get('sharpe_ratio')}  -> {row.get('output_dir')}")
    df = pd.DataFrame(rows)
    if len(df):
        cols = ["config", "total_return", "annual_return", "max_ddpercent", "sharpe_ratio",
                "total_net_pnl", "total_commission", "total_slippage", "total_trade_count"]
        print(df[[c for c in cols if c in df]].to_string(index=False))
    return df


# ----------------------------------------------------------------------------
# 结果归档
# ----------------------------------------------------------------------------
SUMMARY_FIELDS = [
    "run_at", "config", "tag", "start", "end", "symbols",
    "total_return", "annual_return", "max_ddpercent", "sharpe_ratio",
    "return_drawdown_ratio", "total_net_pnl", "total_commission", "total_slippage",
    "total_trade_count", "setting", "output_dir",
]


def append_summary(row: dict) -> None:
    if not row:
        return
    summary = load_settings().results_dir / "summary.csv"
    new_file = not summary.exists()
    with open(summary, "a", encoding="utf-8-sig", newline="") as f:
        w = csv.DictWriter(f, fieldnames=SUMMARY_FIELDS)
        if new_file:
            w.writeheader()
        w.writerow({k: row.get(k) for k in SUMMARY_FIELDS})


def save_result(cfg, engine, daily, stats, params, setting, tag="", write_summary=True) -> tuple[Path, dict]:
    settings = load_settings()
    run_at = datetime.now().strftime("%Y%m%d_%H%M%S")
    out_dir = settings.results_dir / cfg.name / (run_at + (f"_{tag}" if tag else ""))
    if out_dir.exists():  # 并行时同一秒可能重名
        out_dir = out_dir.with_name(out_dir.name + f"_{os.getpid()}")
    out_dir.mkdir(parents=True, exist_ok=True)

    if cfg.source_file and Path(cfg.source_file).exists():
        shutil.copy(cfg.source_file, out_dir / "config.toml")
    module_file = inspect.getsourcefile(engine.strategy_class)
    if module_file:
        shutil.copy(module_file, out_dir / Path(module_file).name)

    from . import dataflow, datalake
    import hashlib
    manifest = dataflow.dataset_manifest(cfg, datalake.load_overview()) if cfg.data_source == "db" else {}
    fingerprint = hashlib.sha256(
        json.dumps(manifest, sort_keys=True, ensure_ascii=False, default=str).encode("utf-8")
    ).hexdigest()[:16] if manifest else ""
    meta = {
        "setting": setting,
        "start": str(params["start"]), "end": str(params["end"]),
        "data_manifest": manifest,
        "data_fingerprint": fingerprint,
        "sizes": params["sizes"], "priceticks": params["priceticks"],
        "slippages": params["slippages"], "rates": params["rates"],
        "capital": params["capital"],
        "data_source": cfg.data_source, "commission": cfg.commission, "block_limit_fill": cfg.block_limit_fill,
        "apply_roll_cost": cfg.apply_roll_cost,
        "enforce_margin_limit": cfg.enforce_margin_limit,
        "margin_rates": engine._opt("margin_rates", {}),
    }
    (out_dir / "run_meta.json").write_text(json.dumps(meta, ensure_ascii=False, indent=2, default=str), encoding="utf-8")

    if daily is not None and len(daily):
        daily.to_csv(out_dir / "daily.csv", encoding="utf-8-sig")
    pd.Series(stats, dtype=object).to_csv(out_dir / "statistics.csv", header=["value"], encoding="utf-8-sig")
    if engine.qs_roll_detail:
        pd.DataFrame(engine.qs_roll_detail).to_csv(out_dir / "rolls_applied.csv", index=False, encoding="utf-8-sig")

    trades = engine.get_all_trades() if hasattr(engine, "get_all_trades") else []
    if trades:
        roll_df = engine._opt("rolls") if hasattr(engine, "_opt") else None
        trade_rows = []
        for t in trades:
            contract = (
                getattr(engine.history_data.get((t.datetime, t.vt_symbol)), "extra", {}) or {}
            ).get("contract", "")
            if not contract and roll_df is not None and len(roll_df):
                rows = roll_df[roll_df["vt_symbol"] == t.vt_symbol].copy()
                if len(rows):
                    td = pd.Timestamp(t.datetime)
                    if td.tz is not None:
                        td = td.tz_convert(None)
                    sd = pd.to_datetime(rows["switch_dt"])
                    sd = pd.DatetimeIndex(sd).tz_localize(None) if pd.DatetimeIndex(sd).tz is None else pd.DatetimeIndex(sd).tz_convert(None)
                    passed_positions = [i for i, dt in enumerate(sd) if dt.to_pydatetime() <= td.to_pydatetime()]
                    if passed_positions:
                        contract = str(rows.iloc[max(passed_positions)]["new"])
                    else:
                        contract = str(rows.sort_values("switch_dt").iloc[0]["old"])
            trade_rows.append({
                "datetime": t.datetime, "vt_symbol": t.vt_symbol, "direction": t.direction.value,
                "offset": t.offset.value, "price": t.price, "volume": t.volume,
                "contract": contract,
            })
        pd.DataFrame(trade_rows).to_csv(out_dir / "trades.csv", index=False, encoding="utf-8-sig")

    row = {
        "run_at": run_at, "config": cfg.name, "tag": tag,
        "start": params["start"], "end": params["end"], "symbols": len(params["vt_symbols"]),
        **{k: stats.get(k) for k in SUMMARY_FIELDS if k in stats},
        "setting": json.dumps(setting, ensure_ascii=False),
        "output_dir": str(out_dir.relative_to(ROOT)) if out_dir.is_relative_to(ROOT) else str(out_dir),
    }
    if write_summary:
        append_summary(row)
        print(f"结果已保存：{out_dir}")
    return out_dir, row


# ----------------------------------------------------------------------------
# 参数优化
# ----------------------------------------------------------------------------
def _evaluate(target_name: str, strategy_path: str, params: dict, cache_dir: str, opts: dict, setting: dict):
    """多进程评估函数（必须是模块级函数，Windows spawn 才能 pickle）"""
    os.environ[NO_POOL_ENV] = "1"
    strategy_class = load_object(strategy_path)
    engine = CachedBacktestingEngine()
    engine.cache_dir = Path(cache_dir)
    engine.keep_in_memory = True          # 同一个子进程只从磁盘读一次
    engine.qs = opts
    engine.output = lambda msg: None
    engine.set_parameters(**params)
    engine.add_strategy(strategy_class, setting)
    engine.load_data()
    engine.run_backtesting()
    engine.calculate_result()
    stats = engine.calculate_statistics(output=False)
    return (str(setting), stats.get(target_name, 0), stats)


def _target(result: tuple) -> float:
    return result[1]


def _call_with_supported(func: Callable, *args, **kwargs):
    sig = inspect.signature(func)
    accepted = {k: v for k, v in kwargs.items() if k in sig.parameters}
    return func(*args, **accepted)


def run_optimization(cfg: BacktestConfig, method: str = "ga", max_workers: int | None = None):
    """按配置文件 [optimization] 段做参数优化。method: ga / bf"""
    opt = cfg.optimization
    if not opt.get("parameters"):
        raise ValueError("配置文件里没有 [optimization.parameters]")

    settings = load_settings()
    params = build_engine_params(cfg)
    opts = build_engine_options(cfg, params)
    fixed = strategy_setting(cfg)

    # 1) 主进程并行建缓存，并实测一份数据占多少内存
    rss0 = process_rss_gb()
    warm = make_engine(cfg, params, opts)
    warm.add_strategy(load_object(cfg.strategy), fixed)
    warm.load_data()
    bars = len(warm.history_data)
    rss1 = process_rss_gb()
    if rss0 is not None and rss1 is not None and rss1 > rss0:
        per_gb = (rss1 - rss0) * 1.25 + 0.5
        how = "实测"
    else:
        per_gb = bars * 1.5e3 / 2**30 + 0.5
        how = "估算"
    del warm
    gc.collect()

    # 2) 决定进程数
    n = resolve_workers(max_workers or settings.opt_workers, per_task_gb=per_gb, reserve_gb=settings.reserve_mem_gb)
    print(f"优化并行：{bars:,} 根K线，单进程约 {per_gb:.1f} GB（{how}），可用内存 {mem_available_gb() or 0:.1f} GB，"
          f"CPU 线程 {cpu_threads()} -> {n} 个进程")
    if n < cpu_threads() // 2:
        print("  提示：进程数受内存限制。可以缩短区间/减少品种，或在 settings.toml 里设 opt_workers 手动指定。")

    # 3) 参数空间
    setting = OptimizationSetting()
    setting.set_target(opt.get("target", "sharpe_ratio"))
    for name, rng in opt["parameters"].items():
        if isinstance(rng, list) and len(rng) == 3:
            setting.add_parameter(name, rng[0], rng[1], rng[2])
        else:
            setting.add_parameter(name, rng)
    for k, v in fixed.items():
        if k not in opt["parameters"]:
            setting.add_parameter(k, v)

    evaluate = partial(_evaluate, setting.target_name, cfg.strategy, params, str(settings.cache_dir), opts)
    func = vt_optimize.run_ga_optimization if method == "ga" else vt_optimize.run_bf_optimization
    t0 = time.time()
    results = _call_with_supported(
        func, evaluate, setting, _target,
        max_workers=n, output=print,
        pop_size=opt.get("population_size", 30), ngen_size=opt.get("ngen_size", 10),
    )
    print(f"优化耗时 {time.time() - t0:.0f}s")

    out = settings.results_dir / cfg.name / f"opt_{method}_{datetime.now():%Y%m%d_%H%M%S}.csv"
    out.parent.mkdir(parents=True, exist_ok=True)
    rows = [{"setting": r[0], "target": r[1], **{k: r[2].get(k) for k in SUMMARY_FIELDS if k in r[2]}} for r in results]
    pd.DataFrame(rows).to_csv(out, index=False, encoding="utf-8-sig")
    print(f"优化结果已保存：{out}")
    return results
