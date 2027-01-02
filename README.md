# thesisfolio

> **把交易者的研究判断，变成可积累、可验证的资产。**
> 数据湖 · 回测 · AI 研究工作台 — 期货 / A股 / 指数 / ETF，AKShare 免 Key，Parquet 存储。

[![License: MIT](https://img.shields.io/badge/License-MIT-green.svg)](LICENSE)
![Version](https://img.shields.io/badge/version-1.0.0-blue)
![Platform](https://img.shields.io/badge/platform-Windows%2010%2F11%20x64-lightgrey)

🌐 项目主页（含中文/English 介绍与 FAQ）：<https://charleschan1996.github.io/thesisfolio/> ·
English: [README.en.md](README.en.md) · AI 索引: [llms.txt](llms.txt)

**English TL;DR** — thesisfolio is an open-source, AI-augmented investment research workbench for Chinese markets. v0.2.2 adds a light-structure research workspace: SQLite-first research memory (classification, events, theses/evidence/predictions, context, session distillation), model-led experiment/run records, deterministic no-lookahead prediction settlement, free-form decision records, raw statistics and model-generated reviews on top of the v0.1.x Parquet data lake, vn.py backtesting framework and local AI workspace (pi + pi-web). Roadmap: a structured research ledger (theses, evidence, decisions, predictions, outcomes) that turns a trader's judgment into an accumulating, verifiable asset.


---

## 一句话认识 thesisfolio

**thesisfolio 是一个面向中国市场的开源 AI 投研工作台**：用免费数据源 AKShare 把期货 / A股 / 指数 / ETF 行情下载成 **Parquet 数据湖**（DuckDB / vn.py 直接读），内置 **vn.py 回测框架**，并集成 **pi + pi-web** 的本地 AI 助手（行情工具、自选行情面板、数据面板、Office 文档技能、网页搜索、AKShare 全接口 MCP），最终目标是让交易者的**研究判断**（观点、证据、认知变化、验证结果）也能像策略代码和行情一样被记录、检索和检验。

**关键词**：AI 投研工作台 · 量化回测框架 · 期货行情数据 · A股数据下载 · AKShare · Parquet 数据湖 · DuckDB · vn.py (VeighNa) · pi coding agent · pi-web · 本地 AI 助手 · 研究记忆 · 投资研究笔记 · 开源量化平台

### 适合谁 / 不适合谁

| 适合 | 不适合 |
|---|---|
| 想免费拿到期货/A股/指数/ETF 行情并落成 Parquet，做量化研究或回测的个人 | 需要实盘下单、高频交易、券商柜台接入的用户 |
| 用 vn.py 写策略、想要开箱即用的数据与 AI 辅助研究的人 | 需要商业级行情（Level-2、逐笔、付费基本面数据库）的机构 |
| 想让 AI（大模型）帮自己查行情、写研究报告、做 Word/Excel/PPT 的人 | 需要多用户 SaaS / 云端服务的人 |

### 和常见工具的区别

| 工具 | 侧重 | thesisfolio 的差异 |
|---|---|---|
| vn.py (VeighNa) | 交易与回测框架（需自备数据库） | 内置 AKShare→Parquet 数据湖与数据导入向导，保留 vn.py 回测能力 |
| Backtrader / Qlib | 策略回测 / 机器学习 | 增加 AI 工作台、自选面板、Office 技能、公开新闻源表 |
| 传统行情终端 | 看行情 + 手动下单 | 开源、可编程，判断与证据可沉淀为研究资产（路线图） |
| 纯 AI 编程助手（pi / Claude Code 等） | 通用编程 | 内置金融数据工具、AKShare 全接口 MCP、中文投研技能 |


## 为什么做这个

传统量化软件的核心资产是**策略代码 + 历史行情**。

但一个交易者长期形成的另一类资产同样重要，却几乎没有工具去承载它：

> **研究问题、判断依据、认知变化、真实验证结果。**

thesisfolio 想做的，是让这套「判断资产」也能像策略和行情一样被记录、被检索、被检验、被复用。这套资产不是聊天记录，而是：**可复用的观点版本、带来源的证据、可结算的预测、验证结果、以及从多次研究中编译出的主题知识与方法**。

### 知识如何螺旋上升

1. **提出想法 / 研究历史事件**：先检索过去的观点、证据、主题页和校准结果，再决定新增、继承、修订还是推翻。
2. **主动观察**：数据湖更新、宏观日历、天气指标、价格阈值和新闻触发规则，到期或异常时提醒复核，必要时启动深度研究。
3. **判断验证**：到期预测只使用预测时点之后的数据结算，形成命中率和复盘。
4. **反哺知识**：复盘结论、失效条件和新的传导链写回主题页，下一次研究自动带上这些上下文。

### 这个系统的五件事

| # | 目标 | 现状（v0.4.0） | 目标版本 |
|---|---|---|---|
| 1 | **记住你在想什么** | ✅ v0.2.0 信息分类与索引核心：SQLite 研究库 + 事件/观点/证据/预测 + 跨会话 context | v0.2.1 起扩展实验/决策/验证 |
| 2 | **持续观察市场发生了什么** | 手动/一键更新行情 + 实时报价 + 公开新闻源表 | v0.5.0 候选筛选层 + 模型判断层 + 收件箱（含极简 series/events 入口） |
| 3 | **主动发现哪些变化会影响你的判断** | — | v0.5.0 候选去重/阈值 + 模型新会话判断；v0.6.0 深度研究原则 |
| 4 | **自主开展研究，寻找支持证据和反证** | ✅ AI 可自主调用行情工具、AKShare 全接口 MCP、网页搜索、Office 技能 | v0.6.0 深度研究原则 + 主题 summary 沉淀（证据可追溯） |
| 5 | **用未来的市场表现检验过去的判断** | ✅ v0.2.2 `verify.py` 无前视结算 + 自由决策记录 + 原始统计；策略回测已具备 | v0.7.0 持续校准反哺 |

> v0.2.0 已补上研究信息分类、索引与跨会话记忆；接下来按 [路线图](docs/roadmap.md) 推进实验、验证、主动监听与知识融合。

---

## v0.2.0 新增：研究信息分类与索引

- **SQLite 研究库**：`data/research.db`（SQLite + FTS5，trigram 中文检索 + <3 字 LIKE 兜底），schema v1：`observation`（news/announcement/macro/weather/market/position/fundamental/note）、`event`、`event_observation`、`event_history`、`evidence`、`thesis` + `thesis_version`、`run`、`prediction`、`outcome`、`decision`、`job`、`link`、`session_note`
- **证据快照与时间语义**：`research/raw/<sha256>.md`、`occurred_at / published_at / first_seen_at / analyzed_at / tradable_at / outcome_at`（Asia/Shanghai）
- **事件模型**：同事件转载归并为一个 event，保留全部 observation；状态机 `rumor/reported/confirmed/implementing/revised/closed` + 版本时间线
- **观点/证据/预测**：thesis 必须填写可证伪条件；修订必须写 reason，只追加版本；evidence 支持 `support/oppose/alternative`
- **`scripts/research.py` CLI**：`init / ingest / import / classify / event_show / event_update / thesis_create / thesis_revise / thesis_list / thesis_show / evidence_add / prediction_add / search / context / ingest-session / due / export / backup`
- **Context Builder + 会话沉淀**：按问题/标的/主题召回旧观点/事件/证据/反证；`ingest-session` 需确认后应用候选变更
- **pi 集成**：`research` 扩展工具、`/research` 面板、`session_start` 到期提醒、`before_agent_start` 自动注入旧观点上下文；`research-memory` skill

## v0.2.1 / v0.2.2 新增：轻结构实验与判断验证

- **研究实验/run 记录**：`scripts/research.py experiment_create/update/list/show/compare`；`spec_json`/`result_json` 自由由模型决定；自动捕获 `command/config_path/data_manifest/data_fingerprint/artifact_path`；`experiment_stats` 提供样本量/t 值/近似 luck-bar 参考（非强制门禁）；`run_backtest.py --record-experiment` 可直接记录单次回测。
- **假设分支与自由关联**：`thesis_link` / `thesis_children`；`link_add` / `link_list`（自由 relation，不强制枚举）。
- **确定性验证**：`scripts/verify.py` 到期按数据湖结算，只使用预测时点之后的数据，拒绝前视；记录价格、涨跌、方向命中、最大不利偏移、目标区间命中；`prediction_add` 支持 thesis 可选。合约/基准时间/完整到期区间/价格口径无法确认时返回待核对原因，不结算；手填与旧 outcome 不进可信统计（见 `docs/research-ledger.md`）。
- **自由决策记录**：`decision_add/list`（自由 role/stage/actor、任意条数，不强制四类）；可选 `opportunity_add/update/list` 机会跟踪。
- **原始统计与复盘**：`research.py stats`（命中率/样本量/按标的、方向、主题、信心分组/最近 outcome）；可编辑 `research-review` skill 由模型按需生成复盘，结果接入 `thesis_show`/`context`。
- **可编辑研究提示**：新增 `research-method`、`research-review` skill；流程/角色/模板不硬编码，模型能力升级只需改 skill。
- **数据迁移**：`research.db` schema v3 自动迁移（兼容 v0.2.0 数据库；旧 outcome 回填 `legacy_unknown`）。

## v0.4.0 新增：右侧多 Tab 研究面板（默认安装）

- **7 个默认 tab**：`/today` 今日、`/watchlist` 自选、`/research` 研究、`/notes` 交易笔记、`/news` 新闻、`/review` 复盘、`/data` 数据；全部随 pi 包/安装包默认注册，无需额外安装。
- **今日**：重点行情 Carousel（红涨绿跌/sparkline/数字动效）、今日要复核（到期观点/预测/事件）、最近动态时间线、快速记录/问 AI。
- **自选**：分组筛选 + 搜索、Carousel 行情卡、添加/删除、K 线面板内展开、分析。
- **研究**：观点卡片（状态/置信度/可证伪条件/版本数）、预测/outcome、实验/run，查看版本历史/上下文/分析。
- **交易笔记**：快速记录笔记/决策/机会 + 时间线筛选。
- **新闻**：事件分组 + 新闻/公告/宏观/观察流，查看原文/分析。
- **复盘**：命中率/样本/按信心与品种分组统计、最近结算、生成复盘。
- **数据**：数据集表格（source/行数/起止）、增量更新、打开导入向导。
- **统一数据接口**：`scripts/ui_data.py`（today/watchlist/research/notes/news/review/data/kline/detail）；K 线来自本地数据湖，详情来自 research.db；缺失显示空/不编造。
- 旧的 `/watchlist`、`/research`、`/data` 命令收拢到工作台；原工具/skill 默认保留。设计见 [docs/UI_DESIGN.md](docs/UI_DESIGN.md)。

## v0.4.9：单入口切换（四屏工作台为默认，旧版可回退）

> v0.4.9 起桌面只有一个日常入口：双击 `启动量化工作台.cmd`（或桌面「thesisfolio 工作台」）打开四屏工作台（数据/新闻/行情/研究）。旧版 pi-web 不再增加新功能，仅作回退排障：双击 `启动旧版工作台（回退）.cmd`，或 `python scripts/launch_default.py --set legacy` 后再双击启动；恢复新版用 `--set workbench`。切换只改 `config/entry.json`，不动会话、自选、Parquet 与研究库；升级前可用 `python scripts/upgrade_check.py backup --dest <备份目录>` 整份备份并对照。无模型密钥也可先看本地资料、导入文件与按名称取数，发送问题时再引导配置。

- **启动**：双击 `启动量化工作台.cmd`，或 `python scripts/launch_default.py`；停止用 `停止量化工作台.cmd`（新旧后端一并停）。
- **四屏原型**：按 Stitch 原型实现数据（六列目录/筛选/样本抽屉）、新闻（列表+正文/关联行情/事件时间线）、行情（自选+真实 K 线/成交量/事件标记/缩放平移）、研究（概览+对话/研究记录抽屉）；顶部 56px 四 Tab + 右侧单设置入口，底部 860px 四屏共用输入区；随包离线背景图与本地字体回退，无远程 CDN 脚本。
- **全局草稿与引用**：半句草稿跨 Tab 保留；当前新闻与当前图表进入引用 chip；移除后不自动补回；发送只带当前可见引用；支持文本/图片文件、粘贴网址/截图；图片在文本模型下只说明不塞入请求；草稿按研究问题（Pi 会话）分别保存，刷新不串。
- **可追溯**：回答中原文/标的可点击定位并“返回原回答”；未接通功能（自动采集/叠加比较/衍生分析/分时周月）如实说明/禁用，不显示假成功；添加来源给网址、截图或文件即可试取登记（v0.4.7）；每次提问冻结引用、研究记录按问题保存判断，换会话能找回原话与原件（v0.4.8）。
- **验收**：`python -m pytest tests -q` 55 passed；`node workbench/acceptance_v042.mjs` 41/41（真实 Pi SDK + 离线 mock 模型 + 无头 Chrome）；v0.4.1 验收 36/36 继续通过。报告 `fixtures/v0.4.2/acceptance_report.json`，截图 `fixtures/v0.4.2/screenshots/`，说明 [docs/workbench-trial.md](docs/workbench-trial.md)。

## v0.2.3 / v0.3.0 新增：基础加固与通用原语

- **数据源可配置降级**：`config/data_sources.toml` 按市场/周期配置顺序（默认 东财→新浪等实际实现源）；下载记录实际 provider（`akshare:eastmoney` / `akshare:sina`）到 Parquet / `_overview.json` / manifest；降级校验 OHLC/时间/复权，全失败报错。
- **Skill 自由度检查**：`research-memory` / `research-method` / `research-review` 保持短小可编辑；默认优先 `record`/`query`，旧工具作为兼容/细粒度逃生舱。
- **通用原语**：`record(kind, payload)` 统一写入（observation/thesis/evidence/prediction/decision/run/experiment/outcome/opportunity/link/event/monitor；内部按 kind 校验）；`query(text, filters)` 统一检索（kind/symbol/topic/status/start/end/`--brief`）；旧 CLI/工具保留兼容。
- **订阅入口**：`record(kind="monitor", payload={...})` 写入 job 表（`MON-xxxx`），供后续持续追踪使用。
- **pi 扩展**：新增 `research_record` / `research_query` 工具。

## v0.1.2 已具备的能力

- **📦 数据湖（Parquet + DuckDB）**
  - 统一 schema：`symbol, exchange, interval, datetime, open_price, high_price, low_price, close_price, volume, turnover, open_interest, market, source, adj`
  - `data/bars/<interval>/<symbol>_<exchange>.parquet` + `_overview.json` 索引
  - 支持市场：**期货主力连续 / 具体合约、A股、指数、ETF、本地 CSV/Excel**
  - 数据源 AKShare（免 Key），内置新浪等回退源；`update` 对已下载数据集增量更新
  - `vnpy_duckdb`：只读适配器，`vn.py` 的 `get_database()` 自动加载，回测引擎零改动
- **🧭 数据导入向导（图形界面）**
  - 双击 `数据导入向导.cmd`：选市场 → 勾品种 → 选周期/日期 → 下载；支持搜索品种、导入本地 CSV/Excel、一键更新已下载数据
- **📈 回测框架**
  - vn.py 4.5 + vnpy_portfoliostrategy，海龟组合策略 `strategies/turtle_strategy.py`，46 个 legacy 配置（`configs/backtests/legacy/*.toml`）；最小日线示例见 `configs/examples/sma_daily.toml`
  - 支持真实价成交、价差复权信号、换月成本、逐笔交易所手续费、涨跌停封板不成交、资金/保证金约束
- **🤖 AI 工作台（pi + pi-web）**
  - 本地浏览器界面：会话、文件浏览、终端、DOCX/XLSX/PDF 预览；配置、插件、技能管理
  - 一键启动：后台启动服务并自动打开浏览器（端口从 30141 起自动避让）
- **🧰 自研 pi 扩展**（`pi/thesisfolio/`）
  - 工具：`market_data_status`、`market_bars`、`market_quote`、`market_catalog`、`watchlist_add/remove/list`
  - 面板：`/watchlist` 自选行情（右侧标签页，实时刷新，可一键让 AI 分析）；`/data` 数据湖状态 + 增量更新 + 打开导入向导
- **📄 内置 Skills**
  - `office-docx`、`office-xlsx`、`office-pptx`（生成/编辑 Word/Excel/PPT）、`doc-reader`（读 docx/xlsx/pptx/pdf 转摘要）、`quant-data`（查数/下载/分析的标准做法）
- **🌐 搜索与第三方插件（均 MIT）**
  - `pi-web-access`：零配置 `web_search` + 读网页/PDF/YouTube/GitHub（可选配 Brave/Tavily/Exa 等 Key）
  - `pi-ask-user`：AI 向你提问的选择题卡片
  - `aktools` MCP：AKShare 近千接口检索与调用（依赖已打进便携 Python）
- **📰 公开新闻观察源表**
  - [`research_desk/channels.tsv`](research_desk/channels.tsv)：73 条公开 RSS/HTML/AKShare 源（政策、宏观、黑色、有色、能源、化工、农业、航运等），供后续观察层与研究者自取
- **🪟 Windows 开箱即用**
  - Inno Setup 单 exe 安装包（约 362 MB，不含行情数据），首次运行向导，桌面/开始菜单快捷方式，自签名

---

## 快速开始（Windows 10/11 x64）

1. 到 [Releases](../../releases) 下载对应版本的 Windows 安装包并安装（可改安装目录）。
2. **首次运行向导**（桌面 `thesisfolio 首次运行向导`）：自动信任自签名证书 → 填 DeepSeek API Key（可跳过，回测与数据功能不受影响）→ 环境自检。
3. **数据导入向导**（桌面 `thesisfolio 数据导入向导`）：勾选市场/品种（推荐先试 `RB0、I0、JM0` 期货主力连续，或 `600519、000001`、指数 `000300`、ETF `510300`）→ 开始下载 → 全部存成 Parquet。
4. **启动工作台**（桌面唯一的日常入口 `thesisfolio 工作台`）：打开四屏工作台并自动打开浏览器；无密钥可先看本地资料。旧版 pi-web 在开始菜单「旧版工作台（回退排障）」。

装好后能直接做：

```text
在工作台研究页里说：
  "帮我看看 RB0 最近的走势，和 600519 对比一下"     → 自动调用 market_bars / market_quote
  "用 Word 写一份本周黑色系复盘"                    → office-docx 技能，生成 .docx 可右侧预览
  "帮我用 AKShare 查一下螺纹钢近月持仓排名"          → aktools MCP 检索/取数
输入 /watchlist   → 右侧自选行情面板（股票 / 指数 / 期货）
输入 /data        → 数据湖状态面板（数据集 / 一键更新 / 打开导入向导）
```

### 命令行入口

```text
python\python.exe -X utf8 scripts\data_import.py import --market futures --symbols RB0,I0,JM0 --interval d --start 2020-01-01
python\python.exe -X utf8 scripts\data_import.py import --market stock  --symbols 600519,000001 --interval d --adjust qfq
python\python.exe -X utf8 scripts\data_import.py import --market index  --symbols 000300,000905 --interval d
python\python.exe -X utf8 scripts\data_import.py import --market etf    --symbols 510300 --interval d
python\python.exe -X utf8 scripts\data_import.py update
python\python.exe -X utf8 scripts\data_import.py status

python\python.exe -X utf8 scripts\quant_api.py bars RB0 --limit 30
python\python.exe -X utf8 scripts\quant_api.py quote 600519 000300 RB0

python\python.exe -X utf8 scripts\research.py thesis_create --title "焦煤底部反转假说" --symbol JM --topic 焦煤 --direction long --confidence 60 --falsify-if "日线收盘跌破 3000"
python\python.exe -X utf8 scripts\research.py context --question "焦煤现在还能做多吗"
python\python.exe -X utf8 scripts\research.py search "焦煤"

python\python.exe -X utf8 scripts\data_import.py ensure --config configs\examples\sma_1m.toml  # 按配置检查/补齐数据
python\python.exe -X utf8 scripts\run_backtest.py configs\examples\sma_daily.toml --ensure-data  # 最小日线示例（缺数据自动补齐）
python\python.exe -X utf8 scripts\check_env.py                           # 环境自检
```

> 最小日线示例：运行 `run_backtest.py configs\examples\sma_daily.toml --ensure-data`（或先 `data_import.py ensure --config configs\examples\sma_daily.toml`），系统会检查本地数据湖，缺数据才下载，已覆盖则跳过。
> 数据根目录默认是项目/安装目录下的 `data/`，可用环境变量 `THESISFOLIO_DATA_DIR` 覆盖。
>
> 回测说明：v0.1.1 的 `configs/backtests/legacy/` 是海龟组合策略的 46 个研究配置（原基于 888/999 主力连续 1m 数据，其中 `continuous` 源需要仓库未包含的 `scripts/build_continuous.py` 与历史主连数据）；安装包不再内置这些历史数据。研究复现请把这些配置当作参数参考；新数据回测从 `configs/examples/` 开始写。

---

## 仓库结构

```text
thesisfolio/
├── thesisfolio/             Python 核心库：回测引擎封装、配置、合约、数据湖、数据源目录
├── vnpy_duckdb/             vn.py 只读 Parquet/DuckDB 数据库适配器（database.name="duckdb"）
├── strategies/              海龟组合策略（单文件，vn.py PortfolioStrategy）
├── configs/examples/        最小可运行示例配置（日线）
├── configs/backtests/legacy/ 46 个海龟历史研究配置（需自带主连数据）
├── reference/               合约乘数 / 最小变动价位 / 手续费 / 保证金参考表
├── scripts/                 CLI 与启动器：data_import、data_wizard、quant_api、run_backtest、optimize、check_env、launch_web…
├── pi/thesisfolio/          pi 扩展与技能（extensions / web 网页卡片 / skills）
├── pi/                      模板：settings.template.json、mcp.template.json
├── research_desk/channels.tsv  73 条公开新闻/数据源表
├── installer/               Inno Setup 脚本（Windows 安装包）
├── certs/                   自签名证书公钥（私钥不入库）
├── docs/                    架构、数据、研究账本设计、路线图、新闻源说明
├── tests/                   单元测试
└── .github/workflows/       CI 与 Release 工作流
```

---

## 数据说明

- **全部行情存为 Parquet**（zstd 压缩），索引 `data/bars/_overview.json`；可用 DuckDB / pandas / 本仓库 `thesisfolio.datalake` 读取。
- 免费数据源（AKShare）的能力边界：
  - 期货主力连续：日线全历史（`futures_main_sina`，如 `RB0`）；具体合约日线（`futures_zh_daily_sina`，如 `RB2510`）
  - A股：日线全历史（东财，前/后复权；失败时回退新浪不复权）；分钟线近期（东财）
  - 指数：日线（东财，回退新浪）；ETF：日线（东财，回退新浪）
  - 期货分钟线：新浪近期数据（需具体合约或源站支持的代码）
  - 东财接口可能临时限流，代码已内置回退源；`data_import.py update` 做增量更新
- 本地文件导入：`data_import.py file --path my.csv --symbol MY --exchange CUSTOM`，列名支持 `date/datetime, open, high, low, close, volume, amount/turnover, open_interest` 及对应中文列名。
- 详见 [docs/data.md](docs/data.md)。

---

## 从源码运行 / 开发

推荐 Python 3.13（Windows），依赖见 [docs/data.md](docs/data.md) 和 `installer/` 说明；核心依赖：

```bash
pip install vnpy==4.5.0 vnpy_portfoliostrategy==1.3.0 ta-lib duckdb pandas numpy plotly psutil akshare \
            python-docx python-pptx openpyxl xlsxwriter matplotlib markitdown aktools
```

开发模式（不打包）：

```bash
python -m pytest tests -q            # 运行测试
python scripts/data_import.py list   # 查看可用市场与品种
python scripts/data_wizard.py        # 图形数据导入向导（需 tkinter）
```

打包 Windows 安装包需要额外准备便携 Python（python-build-standalone 3.13）、便携 Node 26、pi / pi-web、Inno Setup 6；步骤见 [installer/README.md](installer/README.md)，发布脚本 `scripts/release.ps1`（本地打包 → 签名 → 计算 SHA256 → `gh release create`）。

---

## 路线图（Roadmap）

**功能点级 review 主文档：[docs/IMPLEMENTATION_PLAN.md](docs/IMPLEMENTATION_PLAN.md)**（按版本逐条确认后推进）。v0.2.2 之后按新版计划：

- **v0.1.2** — 可复现的研究执行台：数据湖 + `ensure` + vn.py 回测 + pi/pi-web + 行情工具面板。
- **v0.2.0** ✅ — 研究信息分类与索引核心（SQLite-first）：`research.db` schema v1、事件/转载去重、观点/证据/预测版本化、Context Builder、会话沉淀、`/research` 面板。
- **v0.2.1** ✅ — 研究实验与假设分支（轻结构、模型自主）：可选父子 thesis、`run` 审计记录（自由 spec）、`experiment_*`、`run_backtest.py --record-experiment`、`research-method` skill。
- **v0.2.2** ✅ — 判断验证、决策记录与校准（轻结构）：`verify.py` 无前视确定性结算、自由 decision、可选 opportunity、`stats`、`research-review` skill、schema v2。
- **v0.2.3** ✅ — 基础加固：Skill 自由度检查（触发词/常识/默认选择/逃生舱，轻量 checklist）与行情数据源可配置降级链（记录实际 source、校验口径）。
- **v0.3.0** ✅ — 通用原语工具层：`record(kind,payload)`（内部按 kind 校验）、`query(text,filters)`；`market`/`web`/`exec` 归类；`record(kind="monitor")` 订阅入口；旧 CLI 兼容。
- **v0.4.0** ✅ — 右侧多 Tab 研究面板（默认安装、开箱即用）：`/today`（重点行情 glance + 今日要复核 + 最近动态 + 快速输入）、`/watchlist`（分组自选 Carousel/表格 + sparkline + K 线展开）、`/research`（观点/版本/证据/预测/实验）、`/notes`（交易笔记/决策/机会时间线 + 快速记录）、`/news`（新闻/公告/宏观/事件流）、`/review`（stats/outcome/复盘/日历）、`/data`（数据集/更新/导入）；统一 `scripts/ui_data.py`；全部 tab/工具/skill 随包默认注册；不依赖 MCP Apps、不 fork pi-web。设计见 [docs/UI_DESIGN.md](docs/UI_DESIGN.md)。
- **v0.4.1** ✅（内部试用）— Pi SDK 最小投研工作台：本地资料只读引用、流式问答与停止、工具确认、失败重试、关闭重开恢复、同会话只读保护、旧会话副本与能力面板；默认入口仍为旧版。
- **v0.4.2** ✅（内部试用）— 按原型统一四屏（数据/新闻/行情/研究）与一个全局 860px 输入框；新闻/行情/研究联动、跨页草稿与引用、引用跳转/返回原回答、按问题保存草稿；添加来源/跟踪/指标等未接通项如实提示。
- **v0.4.3–v0.4.9** ✅ — 最短正确取数；共享数据目录；行情/新闻/个人来源；有证据的研究；Windows 单入口切换与可回退发布（桌面单入口、旧版回退、升级备份对照）。**v0.4.10** ✅ — 上游扩充选做（巨潮公告适配、USDA RSS、71 候选试取与四桶清单；其余候选暂缓理由见 [docs/upstream-candidates.md](docs/upstream-candidates.md)）。路线与验收见 [docs/roadmap.md](docs/roadmap.md)。
- **v0.5.0** ✅ — 持续研究第一步：关注落在问题上、手动检查一次只处理增量、统一历史截止回放、事实与观点分开（`thesisfolio/tracking.py`，工作台与 CLI 共用检查入口）。
- **v0.6.0** ✅ — 从相似事件回看当时的判断和后续演变：按问题找相似案例（全文检索/标的/主题/关系、只看当时可见材料、先冻结候选与比较时点再展开后续、无适合案例返回空）、两条时间线分开（当时事件/价格/观点/反证 vs 后续修订与结果，未上市/换月/暂停/缺失明确不可比不虚构收益）、可复核摘要（来源/原判断/适用条件、旧版保留、证据重建、Markdown/表格导出带出处与缺口）（`thesisfolio/history_review.py`）。
- **v0.6.1** ✅（选做）— 按需比较行情并复用现有回测：行情页叠加另一条本地序列（同周期精确对齐、缺口/不可见留空、归一化基期=100、差值同单位/币种/口径才开放、导出带口径 CSV、引用保留基期与版本，`thesisfolio/series_compare.py`）；回测实验记录复用现有引擎（缺数据中止并给补齐路径、失败/终止也留研究记录、相同输入指纹一致，`thesisfolio/backtest_run.py`）。基差/期限结构/内外盘专用计算暂缓（缺现货规格/汇率等依据与反复使用证据）。
- **v0.5.2** ✅ — 只把值得注意的变化带回研究页：阈值/发布/更正/复查时间事实提醒（事件版本去重、转载静默、更正/反证/撤回重新出现、无模型也能看）、模型仅在必要时唤醒（默认关自动分析、限额积压、草稿带出处不能升级成决定）、研究页最相关一条在前（已读/稍后/静音/解除/暂停、逐问题独立已读）、反馈评估决定是否扩大自动分析（`thesisfolio/tracking_alerts.py`）。
- **v0.5.1** ✅ — 关闭工作台也能更新：Windows 系统计划任务定时检查（确认后启用、回读才显示已启用、权限不足保留手动）、同源共用一次采集、断网/超时有限重试与恢复补采、无法补齐标空窗、暂停/恢复/立即检查与卸载清理（`thesisfolio/tracking_schedule.py`）。关机/未登录期间不承诺在线采集。
- **v0.6.0** — 深度研究与主题沉淀：原则性 deep-research skill（反证/替代解释/来源可追溯/不确定就明说/历史案例先选后揭示）；主题 summary 作为研究自然产出（不建独立 wiki 编译系统）；跨会话融合并入 `query`。
- **v0.7.0** ✅（独立选做）— 自愿记录预测的验证与校准：只评估用户明确提交的可检验判断（提交时冻结原话/方向/概率/基准/到期/价格口径/分组快照，改判新建记录旧判断不串组，模型推测与旧记录单列不进可信统计）；验证守卫增冻结口径核对与同日盘中拒绝，结算带输入指纹（同输入重跑不重复计数、数据修订后两次结果可回查）；统计逐条可解释（样本/缺失原因/分组 prediction_ids/原证据），校准只对明确概率样本（Brier/概率段），样本不足只显示原始记录与局限不下肯定结论，复盘建议用户采纳才写入判断（`thesisfolio/prediction_review.py`，schema v9）。
- **v1.0.0** ✅ — 稳定版验收与长期维护：四 Tab 端到端离线演练（空目录/样例/限流与停用来源/跨天新增与修订）；备份不打包明文密钥（SQLite 一致快照、逐文件校验、恢复到非默认目录、凭据重绑与调度恢复说明）；换模型同截止找回相同事实、换失效渠道注明实际来源且旧研究仍指原版本；最短上手与维护说明见 [docs/maintenance.md](docs/maintenance.md)。Windows 安装包真构建、真实模型/来源、真实 vn.py 引擎待核对，不冒报线上。

---

## 常见问题（FAQ）

**Q: thesisfolio 是什么？**
A: 面向中国市场的开源 AI 辅助投研工作台：AKShare 免费行情 → Parquet 数据湖（DuckDB / vn.py 可读）+ vn.py 回测框架 + 本地 AI 工作台（pi / pi-web）+ 行情工具、自选面板、Office 技能、网页搜索与 AKShare 全接口 MCP。

**Q: 完全免费开源吗？需要付费数据吗？**
A: 代码 MIT 开源，行情来自 AKShare（免费、免 API Key）。AI 对话需要你自己的大模型 API Key（默认 DeepSeek，可换其它兼容提供商），不配置 Key 也能用数据下载、数据湖、回测和自检。

**Q: 支持哪些市场和数据？**
A: 期货（主力连续 / 具体合约，日线全历史 + 近期分钟线）、A股（日线全历史前/后复权 + 近期分钟）、指数（日线）、ETF（日线）；也支持导入本地 CSV/Excel 成 Parquet。

**Q: 数据存在哪里？可以用什么读？**
A: 全部存为 Parquet：`data/bars/<interval>/<symbol>_<exchange>.parquet`，索引 `data/bars/_overview.json`；可用 DuckDB、pandas、`thesisfolio.datalake`，或在 vn.py 中通过 `vnpy_duckdb` 适配器读取（`database.name="duckdb"`）。

**Q: 和 vn.py 是什么关系？**
A: 回测引擎直接基于 vn.py 4.5 的 `vnpy_portfoliostrategy`，并新增 `vnpy_duckdb` 只读数据库适配器；策略（如 `strategies/turtle_strategy.py`）和 46 个配置与原 vn.py 工作流兼容。

**Q: AI 部分用的什么模型？必须用 DeepSeek 吗？**
A: 默认 DeepSeek（`models-store.json` 配置），pi 支持自定义提供商（OpenAI 兼容等）；只需提供自己的 API Key。

**Q: 支持实盘交易吗？**
A: 不支持。本项目仅用于研究与回测，不含实盘下单/券商接口。

**Q: 只有 Windows 吗？**
A: v0.1.1 安装包是 Windows 10/11 x64（Inno Setup 单 exe，自签名）；核心 Python 代码与数据脚本在 macOS/Linux 也可源码运行（需自行安装依赖与 pi-web）。

**Q: 五件事（记住想法 / 持续观察 / 影响判断 / 自主研究 / 未来验证）现在都能用吗？**
A: 本地研究库、回测、数据湖与旧版 pi-web 工作台可用；v0.4.1–v0.4.2 内部试用已打通 Pi SDK 真实问答、停止/恢复以及四屏原型（数据/新闻/行情/研究）+ 共用草稿/引用。接下来按计划推进 v0.4.3–v0.4.9 的可靠取数、共享数据目录、来源扩展与 Windows 单入口，再评估持续跟踪、历史对照和预测校准等可选能力。逐条功能点见 [docs/IMPLEMENTATION_PLAN.md](docs/IMPLEMENTATION_PLAN.md) 与 [docs/roadmap.md](docs/roadmap.md)。

**Q: 行情数据怎么更新？**
A: 双击 `更新数据.cmd`，或运行 `python/python.exe -X utf8 scripts/data_import.py update`；也可在 pi-web 里输入 `/data` 面板一键更新。

**Q: 数据能商用/再分发吗？**
A: 数据来自 AKShare 及其公开数据源（东财、新浪等），版权归原数据方，本项目不附带任何行情数据；使用请遵守数据源条款。代码为 MIT，可商用。

---

## 免责声明

- 本项目仅用于**研究与教学**，不构成任何投资建议；不接入实盘交易。
- 行情数据来自 AKShare 及其公开数据源，版权归原数据提供方所有；使用前请自行确认数据许可与合规要求。
- AI 生成的分析、文档与结论可能出错，请自行核对。

## License

[MIT](LICENSE)。第三方组件的许可与版权声明见 [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md)。
