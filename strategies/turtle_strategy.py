"""
海龟组合策略（PortfolioStrategy）

来源：Codex_futures/50/50/turtle_strategy.py（v50：唐奇安通道 + CCI 过滤 + 名义市值上限）
整理到 thesisfolio 后的改动（交易逻辑保持不变）：
1. 单文件自包含：DailyBarGenerator / MinuteBarsGenerator 内置，不再依赖同目录的 generator.py，
   这样复制到你的策略目录就能直接被 VeighNa Trader 加载。
2. index_contract.csv 不再按“当前工作目录”读取，而是按顺序查找：
   本文件同目录 -> ../reference/ -> 当前工作目录。找不到会给出明确报错。
3. on_tick 接入 MinuteBarsGenerator（来自课程第53课），实盘才能由 Tick 合成分钟K线并触发 on_bars。
   回测是 K 线模式，不会调用 on_tick，对回测结果无影响。
4. 新增参数 am_size / init_days（默认值 = 旧版行为，保证回测可复现）。
   实盘建议 init_days 设到 150 左右，否则 ArrayManager 需要等 ~100 个交易日才初始化完成。
5. 日K合成增加兜底（参数 daily_fallback=1）：若某天缺少 14:59 那根分钟K线，在下一交易时段开始时
   补推当日日K，避免两天被合成一根。设 daily_fallback=0 可逐笔复现 v50 旧结果。
6. portfolio_allocation=True 时，将总资金按配置品种数均分为各品种的风险/名义额度预算；
   默认关闭以保持旧回测行为。
"""
from datetime import datetime, time, timedelta
from pathlib import Path
from typing import Callable, Dict, List, Optional
import csv

from vnpy.trader.constant import Interval
from vnpy.trader.object import BarData, TickData
from vnpy.trader.utility import ArrayManager
from vnpy_portfoliostrategy import StrategyEngine, StrategyTemplate


CONTRACT_FILE_NAME = "index_contract.csv"


class TurtleStrategy(StrategyTemplate):
    """海龟策略"""

    author: str = "用Python的交易员 / thesisfolio"

    # 参数
    entry_window: int = 20
    exit_window: int = 10
    cci_window: int = 14
    cci_signal: int = 20
    n_window: int = 20
    unit_limit: int = 4
    trading_size: int = 1
    price_add: int = 10
    capital: int = 10_000_000
    risk_level: float = 0.002
    max_notional_ratio: float = 0.05
    portfolio_allocation: bool = False
    am_size: int = 100        # 日K线缓存长度（ArrayManager.size），需 >= 最大窗口
    init_days: int = 20       # 初始化加载的历史天数（自然日）
    daily_fallback: int = 1   # 1=缺收盘分钟K时自动切日（修正）；0=完全复现 v50 旧行为
    contract_file: str = ""   # 合约乘数表路径；空 = 自动查找 index_contract.csv

    parameters = [
        "entry_window",
        "exit_window",
        "cci_window",
        "cci_signal",
        "n_window",
        "unit_limit",
        "trading_size",
        "price_add",
        "capital",
        "risk_level",
        "max_notional_ratio",
        "portfolio_allocation",
        "am_size",
        "init_days",
        "daily_fallback",
        "contract_file",
    ]
    variables = []

    def __init__(
        self,
        strategy_engine: "StrategyEngine",
        strategy_name: str,
        vt_symbols: List[str],
        setting: dict
    ):
        """构造函数"""
        super().__init__(strategy_engine, strategy_name, vt_symbols, setting)

        # 加载合约乘数
        self.contracts_sizes: Dict[str, float] = load_contract_sizes(
            Path(self.contract_file) if self.contract_file else None)

        # 初始化信号字典
        self.signals: Dict[str, TurtleSignal] = {}
        symbol_capital = (
            self.capital / max(len(vt_symbols), 1)
            if self.portfolio_allocation
            else self.capital
        )
        for vt_symbol in vt_symbols:
            key = get_product_key(vt_symbol)
            if key not in self.contracts_sizes:
                raise KeyError(f"{CONTRACT_FILE_NAME} 中找不到 {vt_symbol}（品种键 {key}）的合约乘数")
            contract_size = self.contracts_sizes[key]

            self.signals[vt_symbol] = TurtleSignal(
                vt_symbol,
                self.entry_window,
                self.exit_window,
                self.cci_window,
                self.cci_signal,
                self.n_window,
                self.unit_limit,
                self.trading_size,
                contract_size,
                symbol_capital,
                self.risk_level,
                self.max_notional_ratio,
                self.am_size,
                bool(self.daily_fallback),
            )

        # 目标仓位
        self.targets: Dict[str, int] = {}

        # 实盘：Tick -> 分钟K线截面
        self.mbg = MinuteBarsGenerator(self.on_bars)

    def on_init(self):
        """初始化"""
        self.write_log("策略初始化")
        self.load_bars(self.init_days)

    def on_start(self):
        """启动"""
        self.write_log("策略启动")

    def on_stop(self):
        """停止"""
        self.write_log("策略停止")

    def on_tick(self, tick: TickData):
        """Tick推送（仅实盘）"""
        self.mbg.update_tick(tick)

    def on_bars(self, bars: Dict[str, BarData]):
        """K线截面推送"""
        self.cancel_all()
        self.calculate_targets(bars)
        self.send_orders(bars)

    def calculate_targets(self, bars: Dict[str, BarData]) -> None:
        """计算每个合约的目标"""
        for vt_symbol, bar in bars.items():
            signal: TurtleSignal = self.signals[vt_symbol]
            signal.on_bar(bar)
            self.targets[vt_symbol] = signal.get_target()

    def send_orders(self, bars: Dict[str, BarData]) -> None:
        """发送委托"""
        for vt_symbol, bar in bars.items():
            target = self.targets[vt_symbol]
            pos = self.get_pos(vt_symbol)
            diff: int = target - pos

            # 海龟所有开平仓都会先回到 0 仓位，只需判断本次是开仓还是平仓
            if diff > 0:
                price: float = bar.close_price + self.price_add
                if pos < 0:
                    self.cover(vt_symbol, price, abs(diff))
                else:
                    self.buy(vt_symbol, price, abs(diff))
            elif diff < 0:
                price: float = bar.close_price - self.price_add
                if pos > 0:
                    self.sell(vt_symbol, price, abs(diff))
                else:
                    self.short(vt_symbol, price, abs(diff))


class TurtleSignal:
    """海龟信号（单合约）"""

    def __init__(
        self,
        vt_symbol: str,
        entry_window: int,
        exit_window: int,
        cci_window: int,
        cci_signal: int,
        n_window: int,
        unit_limit: int,
        trading_size: int,
        contract_size: float,
        capital: int,
        risk_level: float,
        max_notional_ratio: float,
        am_size: int = 100,
        daily_fallback: bool = True,
    ) -> None:
        self.vt_symbol: str = vt_symbol
        self.unit_limit: int = unit_limit
        self.contract_size: float = contract_size
        self.capital: int = capital
        self.risk_level: float = risk_level
        self.max_notional_ratio: float = max_notional_ratio

        self.target: int = 0
        self.unit: float = 0

        self.factor = TurtleFactor(
            entry_window=entry_window,
            exit_window=exit_window,
            cci_window=cci_window,
            cci_signal=cci_signal,
            n_window=n_window,
            trading_size=trading_size,
            unit_limit=unit_limit,
            am_size=am_size,
            daily_fallback=daily_fallback,
        )

    def on_bar(self, bar: BarData) -> None:
        """K线推送。bar 是真实价格；回测 continuous 数据里 bar.extra["adj"] 是价差复权偏移，
        信号在 真实价+adj 上计算（换月不产生假跳空）；实盘/888 数据没有 extra，adj=0"""
        extra = getattr(bar, "extra", None)
        adj = float(extra.get("adj", 0.0)) if extra else 0.0
        self.factor.on_bar(bar, adj)

        # 无仓位时更新 unit：风险预算 与 名义市值上限 取小
        if not self.target:
            if self.factor.n and bar.close_price > 0:
                risk_unit = (self.capital * self.risk_level) / (self.factor.n * self.contract_size)
                notional_unit = (
                    self.capital
                    * self.max_notional_ratio
                    / (bar.close_price * self.contract_size * self.unit_limit)
                )
                self.unit = min(risk_unit, notional_unit)
            self.unit = max(self.unit, 1)

        self.target = int(self.factor.get_target() * self.unit)

    def get_target(self) -> int:
        return self.target


class TurtleFactor:
    """海龟因子：唐奇安通道突破 + CCI 过滤 + 2N 止损，日K计算、分钟K触发"""

    def __init__(
        self,
        entry_window: int,
        exit_window: int,
        cci_window: int,
        cci_signal: int,
        n_window: int,
        trading_size: int,
        unit_limit: int,
        am_size: int = 100,
        daily_fallback: bool = True,
    ) -> None:
        self.entry_window: int = entry_window
        self.exit_window: int = exit_window
        self.cci_window: int = cci_window
        self.cci_signal: int = cci_signal
        self.n_window: int = n_window
        self.trading_size: int = trading_size
        self.unit_limit: int = unit_limit

        self.entry_up: float = 0.0
        self.entry_down: float = 0.0
        self.exit_up: float = 0.0
        self.exit_down: float = 0.0
        self.cci: float = 0.0
        self.n: float = 0.0
        self.long_entry: float = 0.0
        self.short_entry: float = 0.0

        self.target: int = 0
        self.traded: bool = False        # 当日已交易

        self.am = ArrayManager(size=am_size)
        self.bg = DailyBarGenerator(self.on_daily_bar, time(14, 59), daily_fallback)

    def on_bar(self, bar: BarData, adj: float = 0.0):
        """分钟K线推送（adj：价差复权偏移，信号在复权价上计算）"""
        high: float = bar.high_price + adj
        low: float = bar.low_price + adj
        # 每日只允许交易一次
        if self.am.inited and not self.traded:
            old_target = self.target

            if not self.target:
                self.check_long_target(high)
                self.check_short_target(low)
            elif self.target > 0:
                self.check_long_target(high)
                long_stop: float = max(self.long_entry - 2 * self.n, self.exit_down)
                if low <= long_stop:
                    self.target = 0
            elif self.target < 0:
                self.check_short_target(low)
                short_stop: float = min(self.short_entry + 2 * self.n, self.exit_up)
                if high >= short_stop:
                    self.target = 0

            if old_target != self.target:
                self.traded = True

        self.bg.update_bar(bar, adj)

    def on_daily_bar(self, bar: BarData):
        """日K线推送"""
        self.am.update_bar(bar)
        if not self.am.inited:
            return

        # 只有无持仓时，才更新入场通道和 N
        if not self.target:
            self.entry_up, self.entry_down = self.am.donchian(self.entry_window)
            self.n = self.am.atr(self.n_window)

        self.exit_up, self.exit_down = self.am.donchian(self.exit_window)
        self.cci = self.am.cci(self.cci_window)

        self.traded = False

    def check_long_target(self, high: float):
        level: int = self.unit_limit
        while level > 0:
            level_limit: int = level * self.trading_size
            level_price = self.entry_up + self.n * (level - 1) * 0.5
            if self.target < level_limit and high >= level_price and self.cci > self.cci_signal:
                self.target = level_limit
                self.long_entry = level_price
            level -= 1

    def check_short_target(self, low: float):
        level: int = self.unit_limit
        while level > 0:
            level_limit: int = -level * self.trading_size
            level_price = self.entry_down - self.n * (level - 1) * 0.5
            if self.target > level_limit and low <= level_price and self.cci < -self.cci_signal:
                self.target = level_limit
                self.short_entry = level_price
            level -= 1

    def get_target(self) -> int:
        return self.target


# ----------------------------------------------------------------------------
# K线合成工具（原 generator.py，内置以便单文件部署）
# ----------------------------------------------------------------------------
class DailyBarGenerator:
    """日K线合成器：分钟K线 -> 日K线（以 end_time 那根分钟K为收盘）"""

    def __init__(self, on_daily_bar: Callable, end_time: time, fallback: bool = True) -> None:
        self.on_daily_bar: Callable = on_daily_bar
        self.fallback: bool = fallback
        self.end_time: time = end_time
        self.daily_bar: Optional[BarData] = None
        self.last_dt: Optional[datetime] = None

    @staticmethod
    def _session_closed(prev: datetime, cur: datetime) -> bool:
        """上一根K在下午盘、且与当前K相隔 3 小时以上 -> 日盘已结束（缺了收盘那根K）"""
        return (cur - prev) > timedelta(hours=3) and time(13, 0) <= prev.time() < time(16, 0)

    def _emit(self) -> None:
        self.daily_bar.datetime = self.daily_bar.datetime.replace(hour=0, minute=0)
        self.on_daily_bar(self.daily_bar)
        self.daily_bar = None

    def update_bar(self, bar: BarData, adj: float = 0.0) -> None:
        # 兜底：缺少收盘分钟K时，先把上一交易日的日K推出去
        if self.fallback and self.daily_bar and self.last_dt and self._session_closed(self.last_dt, bar.datetime):
            self._emit()

        if not self.daily_bar:
            self.daily_bar = BarData(
                gateway_name=bar.gateway_name,
                symbol=bar.symbol,
                exchange=bar.exchange,
                datetime=bar.datetime.replace(hour=0, minute=0),
                interval=Interval.DAILY,
                volume=bar.volume,
                turnover=bar.turnover,
                open_interest=bar.open_interest,
                open_price=bar.open_price + adj,
                high_price=bar.high_price + adj,
                low_price=bar.low_price + adj,
                close_price=bar.close_price + adj
            )
        else:
            daily_bar = self.daily_bar
            daily_bar.volume += bar.volume
            daily_bar.turnover += bar.turnover
            daily_bar.open_interest = bar.open_interest
            daily_bar.high_price = max(daily_bar.high_price, bar.high_price + adj)
            daily_bar.low_price = min(daily_bar.low_price, bar.low_price + adj)
            daily_bar.close_price = bar.close_price + adj
            daily_bar.datetime = bar.datetime

        self.last_dt = bar.datetime

        if bar.datetime.time() == self.end_time:
            self._emit()


class MinuteBarsGenerator:
    """分钟K线截面生成器（实盘：多合约 Tick -> 分钟K线截面）"""

    def __init__(self, on_bars: Callable):
        self.on_bars: Callable = on_bars
        self.bars: Dict[str, BarData] = {}
        self.ticks: Dict[str, TickData] = {}
        self.dt_symbol: Optional[str] = None
        self.last_dt: Optional[datetime] = None

    def check_finished(self, tick: TickData) -> bool:
        return bool(self.last_dt and self.last_dt.minute != tick.datetime.minute)

    def update_tick(self, tick: TickData) -> None:
        if not self.dt_symbol:
            self.dt_symbol = tick.vt_symbol

        if tick.vt_symbol == self.dt_symbol and self.check_finished(tick):
            for bar in self.bars.values():
                bar.datetime = self.last_dt.replace(second=0, microsecond=0)
            if self.bars:
                self.on_bars(self.bars)
            self.bars = {}

        bar = self.bars.get(tick.vt_symbol, None)
        if not bar:
            bar = BarData(
                symbol=tick.symbol,
                exchange=tick.exchange,
                interval=Interval.MINUTE,
                datetime=tick.datetime,
                gateway_name=tick.gateway_name,
                open_price=tick.last_price,
                high_price=tick.last_price,
                low_price=tick.last_price,
                close_price=tick.last_price,
                open_interest=tick.open_interest
            )
            self.bars[bar.vt_symbol] = bar
        else:
            bar.high_price = max(bar.high_price, tick.last_price)
            bar.low_price = min(bar.low_price, tick.last_price)
            bar.close_price = tick.last_price
            bar.open_interest = tick.open_interest
            bar.datetime = tick.datetime

        last_tick = self.ticks.get(tick.vt_symbol, None)
        if last_tick:
            bar.volume += max(tick.volume - last_tick.volume, 0)
            bar.turnover += max(tick.turnover - last_tick.turnover, 0)

        self.ticks[tick.vt_symbol] = tick

        if tick.vt_symbol == self.dt_symbol:
            self.last_dt = tick.datetime


# ----------------------------------------------------------------------------
# 合约信息
# ----------------------------------------------------------------------------
def get_product_key(vt_symbol: str) -> str:
    """I888.DCE / i99.DCE / i2601.DCE 统一转成 I.DCE"""
    symbol, exchange = vt_symbol.split(".")
    variety = "".join(char for char in symbol if not char.isdigit()).upper()
    return f"{variety}.{exchange.upper()}"


def find_contract_file() -> Path:
    here = Path(__file__).resolve().parent
    candidates = [
        here / CONTRACT_FILE_NAME,                       # 实盘部署：与策略文件放在一起
        here.parent / "reference" / CONTRACT_FILE_NAME,  # thesisfolio 项目内
        Path.cwd() / CONTRACT_FILE_NAME,                 # 兼容旧用法
    ]
    for path in candidates:
        if path.exists():
            return path
    raise FileNotFoundError(
        f"找不到 {CONTRACT_FILE_NAME}，已查找：" + "; ".join(str(p) for p in candidates)
    )


def load_contract_sizes(path: Optional[Path] = None) -> Dict[str, float]:
    path = path or find_contract_file()
    sizes: Dict[str, float] = {}
    with open(path, "r", encoding="utf-8-sig", newline="") as f:
        for row in csv.DictReader(f):
            sizes[get_product_key(row["vt_symbol"])] = float(row["contract_size"])
    return sizes
