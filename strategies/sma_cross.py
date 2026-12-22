"""最小日线双均线示例策略（配合 configs/examples/sma_daily.toml）"""
from typing import Dict, List

from vnpy.trader.constant import Direction
from vnpy.trader.object import BarData
from vnpy.trader.utility import ArrayManager
from vnpy_portfoliostrategy import StrategyTemplate


class SmaCrossStrategy(StrategyTemplate):
    """日线双均线：快线在慢线上方持多，下方持空。"""

    author = "thesisfolio"

    fast_window: int = 5
    slow_window: int = 20
    trading_size: int = 1
    price_add: float = 0.0

    parameters = ["fast_window", "slow_window", "trading_size", "price_add"]
    variables = []

    def __init__(
        self,
        strategy_engine,
        strategy_name: str,
        vt_symbols: List[str],
        setting: dict,
    ) -> None:
        super().__init__(strategy_engine, strategy_name, vt_symbols, setting)
        size = max(int(self.fast_window), int(self.slow_window)) + 1
        self.ams: Dict[str, ArrayManager] = {
            vt_symbol: ArrayManager(size=max(size, 20)) for vt_symbol in vt_symbols
        }
        self.targets: Dict[str, int] = {vt_symbol: 0 for vt_symbol in vt_symbols}

    def on_init(self) -> None:
        self.write_log("示例双均线策略初始化")

    def on_start(self) -> None:
        self.write_log("示例双均线策略启动")

    def on_stop(self) -> None:
        self.write_log("示例双均线策略停止")

    def calculate_price(self, vt_symbol: str, direction: Direction, reference: float) -> float:
        if direction == Direction.LONG:
            return reference + float(self.price_add)
        return reference - float(self.price_add)

    def on_bars(self, bars: Dict[str, BarData]) -> None:
        for vt_symbol, bar in bars.items():
            am = self.ams[vt_symbol]
            am.update_bar(bar)
            if not am.inited:
                continue

            fast = am.sma(int(self.fast_window))
            slow = am.sma(int(self.slow_window))
            if fast > slow:
                target = int(self.trading_size)
            elif fast < slow:
                target = -int(self.trading_size)
            else:
                target = 0
            self.targets[vt_symbol] = target
            self.set_target(vt_symbol, target)

        # vn.py 组合模板会把反手拆成“平旧仓 + 开新仓”，保证手续费与成交记录口径正确
        self.rebalance_portfolio(bars)
