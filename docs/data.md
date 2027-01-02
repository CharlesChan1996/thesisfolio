# 数据

## 数据湖位置与结构

数据根目录默认是项目/安装目录下的 `data/`，可用环境变量 `THESISFOLIO_DATA_DIR` 覆盖（例如 `%LOCALAPPDATA%\thesisfolio\data`）。数据湖、回测缓存/结果、自选列表都跟随这个根目录。

```
data/bars/
├── _overview.json                  # 索引：[{symbol, exchange, interval, market, source, count, start, end, files, caliber, coverage, version, digest, fetched_at, rejected}]
├── _slices/<slice_id>.json         # 实际使用切片快照（版本/摘要/取得时间/行值，可复查旧值）
├── d/<symbol>_<exchange>.parquet    # 日线（interval = "d"）
└── <interval>/<symbol>_<exchange>.parquet   # 如 1m/5m/15m/30m/60m
```

统一 schema（18 列）：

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
| `trading_day` | str（日期） | 交易日，与时间戳分别记录；期货夜盘（21:00 起）归下一交易日 |
| `source_timezone` | str | 来源时区，保留不丢；展示默认 `Asia/Shanghai` |
| `available_at` | timestamp | 可用时间：分钟线为该根结束，日期型日线为当日收盘（默认 15:00） |
| `is_complete` | bool | 写入时该根是否已完成；盘中未完成 K 线不能当作已知收盘 |

`timezone`：`.vntrader/vt_setting.json` 中 `database.timezone = "Asia/Shanghai"`；Parquet 存 naive 时间（北京时间），`vnpy_duckdb` 读取时统一附加 `Asia/Shanghai`。旧 Parquet 无新增四列时合并写入自动补缺失，不覆盖已有标注。

## 数据集定义与目录边界（0.4.4-01）

定义只存一份：每个数据集一个 TOML，路径为 `<数据根目录>/sources/<稳定ID>.toml`，跟随 `THESISFOLIO_DATA_DIR`（`thesisfolio/dataset_catalog.py`）。定义只描述“是什么、怎么读、读哪里”，不含最近获取、覆盖范围、样本运行结果等；后者继续由 `bars/_overview.json`、`research.db` 等运行记录承载。

必填字段：`id`（小写字母开头的稳定 ID，仅 `a-z0-9._-`）、`name`、`description`（用途/描述）、`read_method`（`parquet`/`rss`/`html`/`akshare`/`http`）、`[locator]` 定位参数。按类型可补：`type`（`market`/`news`/`indicator`/`calendar`/`subscription`，省略时由读取方式推导）、`status`（默认 `candidate`；`verified` 须有样本对照证据）、`category`、`unit`、`frequency`、`market`、`timezone`、`license`、`aliases`、`sample`。最小订阅只需 ID、名称、描述、读取方式和 `locator.url`，示例见 `configs/examples/sources/example-subscription.toml`。

```toml
id = "example-subscription"
name = "示例 RSS 订阅"
description = "只需 ID、名称、描述、读取方式和地址"
read_method = "rss"

[locator]
url = "https://example.com/feed.xml"
```

```python
from thesisfolio import dataset_catalog

defn = dataset_catalog.load_definition("example-subscription")  # 按稳定 ID 读定义
other = dataset_catalog.get_definition(candidate_id)            # 也可查公开源表候选
```

公开源表 `research_desk/channels.tsv` 的 71 项（41 RSS、24 网页、6 AKShare 入口）经 `dataset_catalog.import_channel_candidates()` 导入为候选（`status="candidate"`，不是已验证来源），候选真源仍是 TSV，不复制成 71 份定义文件。现有行情降级顺序仍由 `config/data_sources.toml`（`datacatalog.load_source_order`）管理，定义目录不替代它。

## 目录视图、来源健康与可修订指标（0.4.4-02..06）

`thesisfolio/dataset_view.py` 把定义、本地数据与运行结果合成六列目录（名称/来源/覆盖/频率/最近更新/状态）：上游可提供范围（定义 `upstream_coverage`）与本地已有范围分开，最新观测与最后成功获取分开，已获取与更新失败可同时成立。运行结果（最近成功/失败原因/实际渠道/已引用样本快照）记在 `<数据根>/sources/_runtime.json`，不写回定义；定义自带 `version`，编辑/停用/恢复时递增，与资料版本分开。样本对照通过才标 `verified`；同口径已验证备选可切换并记录实际渠道；字段/单位/频率漂移停写该批次。

模型渐进读取：`python scripts/quant_api.py datasets [--query 豆粕]` 只给摘要（名称/用途/覆盖/权限），`python scripts/quant_api.py dataset <ID|中文名|别名> [--start --end]` 给字段、样例、区间、版本、原文定位与时间；Pi 侧对应单个 `dataset_catalog` 工具。

可修订指标复用 `research.db` 的 `observation`（kind=`indicator`）：按指标/对象/观测期/发布时间/版本读取，同一观测期预估、修订预估与实到并存，原始单位与转换依据一并保留（`dataset_view.record_indicator` / `query_indicator`）。

## 覆盖检查（0.4.3-03）

`thesisfolio/coverage_calendar.py` 按对应市场日历逐交易日/时段核对：上市前、到期后不算缺口，节假日与停牌不算缺行，夜盘按交易日归属（周五夜盘归下一交易日），区间中间缺行、非交易日/时段外/重复 K 线与盘中未完成 K 线如实报出；结论只对请求区间负责，区间外的根不拖垮核对，`actual_count` 与 `expected_count` 同口径。只见起止两端不能判全；没有可信节假日/时段日历时标“覆盖待核对”（`unknown`），不虚构日历。分钟源历史不足时显示实际区间。`is_complete` 随时间重算，不保留写入时的过期值。索引有记录但本地文件损坏/缺失判覆盖不全，不吞成待核对。`_overview.json` 每条记录带 `coverage` 摘要（状态、实际区间、来源/展示时区、日历是否已知）；`ensure` 对待核对跳过重下载但标注状态，回测预检对待核对只警告、缺失或不全才阻断。跨市场对齐用 `align_trading_days`，按各自交易日历逐日标 present/missing/not_trading_day/unknown。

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
> OHLC 价格必须为正且 high/low 覆盖 open/close；非法行写入前拒收并按原因报条数（见 0.4.3-05），全部非法则报错且不触碰旧文件。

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

## 统一取数（0.4.3-04，单个与批量同一路径）

`thesisfolio/unified_fetch.py` + `data_import.py fetch`：中文名、代码、粘贴多行、已有自选、标的清单文件走同一条路径，明确对象用确定性解析、无模型也能取。默认近一年日线；已有选择优先（自选条目的 market/interval/start/end/adjust、本地数据集已有复权口径），只有冲突项（如裸 000001）需要补选，其余照常进行。先查本地覆盖，已覆盖不取数，缺口按需补；`--update` 只更新本次已选项，不默认全库下载。批量部分成功即可查看，失败项单独重试。

```bash
python scripts/data_import.py fetch 豆粕 600519              # 中文名/代码，默认近一年日线
python scripts/data_import.py fetch 豆粕近一年日线            # 说法里的区间/周期也会识别
python scripts/data_import.py fetch --stdin                 # 粘贴多行
python scripts/data_import.py fetch --watchlist --update    # 只更新已有自选
python scripts/data_import.py fetch --file list.txt         # 标的清单（txt 每行一项；csv/xlsx 取 code/代码/名称列）
python scripts/data_import.py fetch 000001 --choice 000001=stock   # 冲突项补选
python scripts/data_import.py fetch --file my.csv --symbol MY --exchange CUSTOM  # OHLC 文件走旧导入
```

中文名只认注册表内名称（期货主连/常用指数/ETF，如豆粕、螺纹钢、上证指数；可带「主连」后缀）；注册表外股票中文名不猜，请用六位代码。旧 `import` / `update` / `ensure` / `file` 子命令保留不变。

## 真实结果反馈和导出（0.4.3-05）

获取后（`unified_fetch` 每项、`ui_data.py kline/data`、`workbench_data.py kline` 共用同一结构，`thesisfolio/result_feedback.py`）显示成功条数、有效首尾、缺口（状态/缺失日期/理由）、真实来源、数据位置与完整口径；`chart` 可直接看图，`table` 可直接查表。失败项带 `last_success`：上次成功条数、首尾、来源、版本、摘要和原取得日期原样保留，不刷新成失败时刻。

```bash
python scripts/data_import.py export M0 --exchange DCE --out m0.csv
python scripts/ui_data.py export M0 --exchange DCE --out m0.csv
```

CSV 文件头是 `#` 口径行（价格种类、发布方、渠道、真实来源、币种、单位、复权、主连拼接规则、条数、有效/请求区间、缺口、数据位置、版本、摘要、切片 id、取得/导出时间），其下是表格行，数值与看图/查表/本地 Parquet 一致。

写入前校验（唯一写入路径 `datalake.write_bars`）：时间非法、重复时间（保留最后一根）、单位/币种与口径不符、OHLC 非法、非交易日、时段外逐根拒收，`entry.rejected` 按原因报条数与示例；全部拒收抛 `BarsRejectedError` 且不触碰旧文件。非交易日有日历按日历判（节假日/停牌），无日历只拒已知国内交易所的周末日线，时段外只在日历给了时段时判——不虚构节假日/时段表，自定义市场周末不拒。单位/币种批次内混杂且无声明口径时整批隔离。写入先写临时文件再原子替换，Parquet 或索引任一步失败都回滚旧文件。

每次写入递增数据集 `version`，记录内容 `digest`（规范化行 sha256）与 `fetched_at` 取得时间。实际使用的切片（请求区间或 limit 尾部）落盘到 `data/bars/_slices/<slice_id>.json`，含版本、摘要、取得时间与行值快照；数据集后来被覆盖，仍可用 `result_feedback.get_slice(slice_id 或 digest)` 复查被引用的旧值。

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

`.vntrader/vt_setting.json`：`{"database.name":"duckdb","database.database":"data/bars","database.timezone":"Asia/Shanghai"}`。`ensure_vt_setting()` 会把 `database.database` 同步到当前数据根目录下的 `bars/`（`THESISFOLIO_DATA_DIR` 覆盖时回测与 ensure/取数读同一处）；只同步模板默认值或此前同步过的值，用户显式改过的路径不覆盖。
`vn.py` 的 `get_database()` 会导入 `vnpy_duckdb` 并实例化 `Database`；`thesisfolio/backtest.py` 的 `source="db"` 直接读取数据湖（默认 888/999 合约需你自行提供数据）。
`source="continuous"` 读取 `data/continuous/<product>_1m.parquet`（自建主连，字段 `datetime, trading_date, contract, open, high, low, close, volume, turnover, open_interest, limit_up, limit_down, adj`）——这是原 46 个配置使用的格式。


## 标的身份（0.4.3-01）

统一入口 `thesisfolio/symbol_identity.py:resolve_symbol`：市场、交易所、品种、主连/具体合约共同确定对象，研究、行情、数据、验证器、导出共用同一结果。期货主连须命中品种注册表（如 M0/SC0/MA0），具体合约保留（如 RB2510/EC2410），未知品种不按后缀猜测；六位代码须命中指数/ETF 注册表或 A 股代码段；000001（上证指数/平安银行）等同号多市场裸代码抛 `AmbiguousSymbolError` 并给出候选，需用 `idx:000001` / `stock:000001`、vt_symbol（`000001.SZSE` / `000001.SSE`）或 market/exchange 参数消歧。界面（`ui_data.py kline`、`workbench_data.py kline`）、工具（`quant_api.py bars`）与导出共用 `result_feedback.select_dataset` 选唯一数据集：本地同号多份且输入未消歧时返回 `needs_choice` 与候选，不混读、不静默取第一份；本地只有一份时选它并标注其交易所/市场。旧自选条目用 `migrate_watchlist_entry` 迁移，无歧义才补 identity，歧义标 needs_choice。

## 两序列对照与回测实验记录（0.6.1）

`thesisfolio/series_compare.py` 对照两条同周期本地序列：按原始时间精确对齐
（`exact_time_no_fill`），休市/错时/缺口与不可见（`available_at` 晚于截止）
保留空白，不前填不插值。归一化指数 = 收盘 ÷ 基期收盘 × 100（基期为首个共同
时间或显式指定）；差值 = 主收盘 − 对照收盘，只在同单位、同币种、同价格口径
时开放，缺单位或口径不一致拒绝。入口：行情页“叠加比较”、`workbench_data.py
compare M0 RM0 --mode difference`、`quant_api.py compare`；导出 CSV 带基期、
公式、单位与两边数据版本。基差/期限结构/内外盘专用计算暂缓（缺现货规格、
地点、合约月、汇率时点与费用假设等依据）。

`thesisfolio/backtest_run.py` 是现有回测的研究记录编排：预检复用
`dataflow` 的 ensure 口径，缺数据（missing/partial）中止并给补齐路径、
不运行引擎、不临时访问未验证网络（补齐是显式 `ensure`/`--ensure-data` 的事）；
覆盖待核对记入局限不声称完整。成功/失败/终止都写入 research.db 的
experiment 记录，含配置与策略代码哈希、数据清单与指纹、结果与局限；
相同本地输入重复运行指纹一致。入口 `run_backtest.py <config>
--record-experiment [--experiment-thesis TH-..] [--experiment-question Q-..]`。
