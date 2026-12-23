# 数据

## 数据湖位置与结构

数据根目录默认是项目/安装目录下的 `data/`，可用环境变量 `THESISFOLIO_DATA_DIR` 覆盖（例如 `%LOCALAPPDATA%\thesisfolio\data`）。数据湖、回测缓存/结果、自选列表都跟随这个根目录。

```
data/bars/
├── _overview.json                  # 索引：[{symbol, exchange, interval, market, source, count, start, end, files}]
├── d/<symbol>_<exchange>.parquet    # 日线（interval = "d"）
└── <interval>/<symbol>_<exchange>.parquet   # 如 1m/5m/15m/30m/60m
```

统一 schema（14 列）：

| 列 | 类型 | 说明 |
|---|---|---|
| `symbol` | str | `RB0`（主力连续）/`RB2510`（合约）/`600519`/`000300`/`510300` |
| `exchange` | str | `SHFE/DCE/CZCE/CFFEX/INE/GFEX/SSE/SZSE/BSE`（vn.py `Exchange` 枚举） |
| `interval` | str | `d`、`1m`、`5m`、`15m`、`30m`、`60m` |
| `datetime` | timestamp（无 tz，按北京时间） | 日线为当日 00:00；分钟线为 K 线起点 |
| `open_price/high_price/low_price/close_price` | float | |
| `volume` / `turnover` / `open_interest` | float | 单位随数据源（A股成交量：手；期货成交量：手） |
| `market` | str | `futures/stock/index/etf/custom` |
| `source` | str | `akshare` / `file` |
| `adj` | str | `qfq/hfq/''`（股票/ETF 复权口径） |

`timezone`：`.vntrader/vt_setting.json` 中 `database.timezone = "Asia/Shanghai"`；Parquet 存 naive 时间（北京时间），`vnpy_duckdb` 读取时统一附加 `Asia/Shanghai`。

## 支持的市场与限制（AKShare 免费源）

| 市场 | 函数（akshare 1.20.82） | 历史范围 | 说明 |
|---|---|---|---|
| 期货主力连续 | `futures_main_sina(symbol="RB0")` | 全历史日线 | `futures_display_main_sina()` 列 85 个主连 |
| 期货具体合约 | `futures_zh_daily_sina(symbol="RB2510")` | 该合约存续期日线 | |
| 期货分钟 | `futures_zh_min_sina(symbol, period)` | 近期 | 需具体合约代码（如 `IF2506`） |
| A股日线 | `stock_zh_a_hist_em`（回退 `stock_zh_a_hist_sina` 不复权） | 全历史 | `--adjust qfq/hfq/''` |
| A股分钟 | `stock_zh_a_hist_min_em` | 近期 | 1/5/15/30/60 分钟 |
| 指数日线 | `index_zh_hist_em`（回退 `index_zh_daily_sina`） | 全历史 | 代码如 `000300`（SSE）、`399001`（SZSE） |
| ETF日线 | `fund_etf_hist_em`（回退 `fund_etf_hist_sina`） | 全历史 | |
| 实时报价 | `stock_zh_a_spot_em` → `stock_zh_a_spot_sina`；`index_zh_spot_sina` | — | 期货实时暂不提供，回退数据湖近两日 |

> 东财（`*_em`）接口可能临时限流（`Push2RateLimitError`），代码自动回退新浪源；稍后重试即可。回退后数据为不复权，元数据 `adj` 会如实记为 `""`，不会冒充 `qfq/hfq`。
>
> 复权日线更新采用“从起始日全量重取并替换”；若数据源回退为不复权，更新会被拒绝，不会覆盖已有复权数据。复权分钟线不支持增量更新，请用 `import --replace` 重新导入。
>
> OHLC 价格必须为正且 high/low 覆盖 open/close，非法行会在写入前被丢弃；全部非法则报错。

## 统一数据工作流（ensure）

回测配置的 `[data]` 就是数据需求声明（`vt_symbols / interval / start / end`）。用 `ensure` 检查覆盖范围，缺则下载、已覆盖则跳过：

```bash
python scripts/data_import.py ensure --config configs/examples/sma_1m.toml
python scripts/data_import.py ensure --config configs/examples/sma_1m.toml --update  # 已覆盖的也增量更新
python scripts/run_backtest.py configs/examples/sma_1m.toml --ensure-data          # 回测前自动补齐
```

- `ensure` 只下载配置需要的数据集；已有数据覆盖请求区间时不会重复下载。
- `run_backtest.py` 启动前会自动检查数据覆盖，缺数据直接退出并给出补齐命令，不再静默跳过。
- 回测结果的 `run_meta.json` 会记录 `data_manifest`（symbol/exchange/interval/source/adj/count/start/end）与 `data_fingerprint`，便于追溯当时用的是哪批数据。
- 可选在配置 `[data]` 中加 `market = "index"` 或 `adjust = "qfq"` 覆盖自动推断。

## 导入本地 CSV / Excel

```bash
python/python.exe -X utf8 scripts/data_import.py file --path my.csv --symbol MY --exchange CUSTOM --interval d
```

识别列名（不区分大小写）：`datetime/date/time/timestamp/日期/时间/交易日期`、`open/open_price/开盘/开盘价`、`high/high_price/最高/最高价`、`low/low_price/最低/最低价`、`close/close_price/收盘/收盘价`、`volume/vol/成交量`、`turnover/amount/成交额/成交金额`、`open_interest/hold/oi/持仓/持仓量`。

## 读取示例

```python
from thesisfolio import datalake
df = datalake.query_bars(symbol="RB0", interval="d", start="2024-01-01")
# 或直接 DuckDB
import duckdb
duckdb.sql("SELECT * FROM read_parquet('data/bars/d/RB0_SHFE.parquet') LIMIT 5")
```

## vn.py / 回测

`.vntrader/vt_setting.json`：`{"database.name":"duckdb","database.database":"data/bars","database.timezone":"Asia/Shanghai"}`。
`vn.py` 的 `get_database()` 会导入 `vnpy_duckdb` 并实例化 `Database`；`thesisfolio/backtest.py` 的 `source="db"` 直接读取数据湖（默认 888/999 合约需你自行提供数据）。
`source="continuous"` 读取 `data/continuous/<product>_1m.parquet`（自建主连，字段 `datetime, trading_date, contract, open, high, low, close, volume, turnover, open_interest, limit_up, limit_down, adj`）——这是原 46 个配置使用的格式。
