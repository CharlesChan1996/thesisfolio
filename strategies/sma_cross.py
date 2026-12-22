"""最小日线双均线示例策略（配合 configs/examples/sma_daily.toml）"""
from typing import Dict, List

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

    def on_bars(self, bars: Dict[str, BarData]) -> None:
        self.cancel_all()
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

            pos = self.get_pos(vt_symbol)
            diff = target - pos
            if diff > 0:
                price = bar.close_price + float(self.price_add)
                if pos < 0:
                    self.cover(vt_symbol, price, abs(diff))
                else:
                    self.buy(vt_symbol, price, abs(diff))
            elif diff < 0:
                price = bar.close_price - float(self.price_add)
                if pos > 0:
                    self.sell(vt_symbol, price, abs(diff))
                else:
                    self.short(vt_symbol, price, abs(diff))
