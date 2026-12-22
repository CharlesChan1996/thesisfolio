# Legacy turtle backtest configs

这 46 个 TOML 是 v0.1.1 的海龟组合策略研究配置（原基于 888/999 主力连续 1m 数据）。

它们需要仓库**未包含**的历史数据：`scripts/build_continuous.py`、`data/continuous/<product>_1m.parquet`、
`data/raw/database4/tdays.json`，或对应的 888 数据库。仅作参数与研究记录参考。

新数据从 `configs/examples/sma_daily.toml` 开始：导入 `RB0` 日线后即可运行。
