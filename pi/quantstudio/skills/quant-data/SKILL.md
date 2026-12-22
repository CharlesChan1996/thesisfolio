---
name: quant-data
description: 查询或下载本地 Parquet 数据湖中的行情数据（期货/A股/指数/ETF），使用 AKShare 免 Key 数据源；需要 K 线、实时报价、自选股、查看数据覆盖范围或下载新数据时使用。
---

# 行情数据（本地 Parquet 数据湖 + AKShare）

数据全部存成 Parquet 于 `data/bars/<interval>/<symbol>_<exchange>.parquet`，索引在 `data/bars/_overview.json`。
工具命令（在项目根目录执行）：

```bash
python/python.exe -X utf8 scripts/quant_api.py overview            # 数据湖里有哪些数据集
python/python.exe -X utf8 scripts/quant_api.py catalog             # 常用期货/指数/ETF 代码
python/python.exe -X utf8 scripts/quant_api.py bars RB0 --limit 30  # 读 K 线（默认日线）
python/python.exe -X utf8 scripts/quant_api.py quote 600519 000300 RB0
python/python.exe -X utf8 scripts/quant_api.py watchlist list
```

也可以直接调用对话里的工具：`market_data_status`、`market_bars`、`market_quote`、`market_catalog`、`watchlist_*`。

## 下载 / 增量更新（AKShare 免 Key）

```bash
python/python.exe -X utf8 scripts/data_import.py import --market futures --symbols RB0,I0,JM0 --interval d --start 2020-01-01
python/python.exe -X utf8 scripts/data_import.py import --market stock  --symbols 600519,000001 --interval d --adjust qfq
python/python.exe -X utf8 scripts/data_import.py import --market index  --symbols 000300,000905 --interval d
python/python.exe -X utf8 scripts/data_import.py import --market etf    --symbols 510300 --interval d
python/python.exe -X utf8 scripts/data_import.py update              # 对已有数据集增量更新
python/python.exe -X utf8 scripts/data_import.py status              # 数据湖状态
```
- 分钟线（1m/5m/15m/30m/60m）免费源只有近期数据，且期货分钟线需具体合约代码（如 RB2605、IF2506）。
- 东财接口偶尔限流（`Push2RateLimitError`），代码已内置新浪等回退源；失败可稍后重试。
- 用户想用图形界面下载：双击 `数据导入向导.cmd`，或在 pi-web 里输入 `/data` 打开数据面板。
- 导入本地 CSV/Excel：`python/python.exe -X utf8 scripts/data_import.py file --path my.csv --symbol MY --exchange CUSTOM`。

## 用数据做分析

用 `python/python.exe` 里的 pandas 读取数据湖（`from quantstudio import datalake; datalake.query_bars(symbol="RB0", interval="d")`），
分析前先确认数据覆盖区间（`overview`），结论里注明数据截止日期与来源（akshare）。
