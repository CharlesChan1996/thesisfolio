# Changelog

## [0.1.1] - 2026-12-22

首个公开版本。

### 新增
- **数据湖（Parquet + DuckDB）**：统一 schema 的行情数据湖 `data/bars/` 与 `_overview.json` 索引；`vnpy_duckdb` 只读适配器（与 vn.py 4.5 的 `get_database()` 无缝对接，回测引擎零改动）。
- **数据导入**：`scripts/data_import.py`（期货主力连续/具体合约、A股、指数、ETF、本地 CSV/Excel；`update` 增量更新）；Tkinter 图形向导 `数据导入向导.cmd`；`更新数据.cmd`。数据源为 AKShare（免 Key），多源回退（东财 → 新浪）。
- **数据接口工具**：`scripts/quant_api.py`（overview / bars / quote / watchlist / catalog）。
- **回测框架**：vn.py 4.5 + vnpy_portfoliostrategy + 海龟组合策略 `strategies/turtle_strategy.py` + 46 个配置；持仓/换月/逐笔手续费/涨跌停/资金约束支持。
- **pi / pi-web 工作台**：pi-web 0.23.0 + pi 1.10.0；一键启动脚本（后台服务 + 自动打开浏览器，端口自动避让）。
- **pi 自研扩展**（`pi/quantstudio/`）：`market_bars` / `market_quote` / `market_data_status` / `market_catalog` / `watchlist_*` 工具；`/watchlist` 自选行情面板；`/data` 数据湖面板（pi-web 网页卡片，placement=panel）。
- **内置 Skills**：`office-docx`、`office-xlsx`、`office-pptx`、`doc-reader`、`quant-data`。
- **第三方插件（MIT）**：`pi-web-access`（零配置 web_search + 网页/PDF 读取）、`pi-ask-user`、`aktools` MCP（AKShare 近千接口，经 `pi/mcp.template.json` 配置）。
- **Windows 安装包**：Inno Setup 单 exe（约 362 MB），自签名脚本，桌面/开始菜单快捷方式，首次运行向导，环境自检。
- **公开新闻观察源表**：`research_desk/channels.tsv`（73 条公开 RSS/HTML/AKShare 源，含分类）。

### 未包含（路线图）
- 研究记忆层 / 判断账本（v0.2）
- 定时观察、影响检测与待复核收件箱（v0.2.x）
- 自主双侧证据研究、证据快照（v0.3）
- 判断验证与校准统计（v0.4）

## [Unreleased]
- 研究记忆（Research Ledger：SQLite + Markdown wiki + pi 扩展面板）
