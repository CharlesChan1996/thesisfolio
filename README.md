# thesisfolio

> **把交易者的研究判断，变成可积累、可验证的资产。**
> 数据湖 · 回测 · AI 研究工作台 — 期货 / A股 / 指数 / ETF，AKShare 免 Key，Parquet 存储。

[![License: MIT](https://img.shields.io/badge/License-MIT-green.svg)](LICENSE)
![Version](https://img.shields.io/badge/version-0.1.2-blue)
![Platform](https://img.shields.io/badge/platform-Windows%2010%2F11%20x64-lightgrey)

🌐 项目主页（含中文/English 介绍与 FAQ）：<https://charleschan1996.github.io/thesisfolio/> ·
English: [README.en.md](README.en.md) · AI 索引: [llms.txt](llms.txt)

**English TL;DR** — thesisfolio is an open-source, AI-augmented investment research workbench for Chinese markets. v0.1.2 patches data correctness and reproducibility on top of v0.1.1, which ships a free-data (AKShare) Parquet data lake with a Tkinter import wizard, a vn.py-based backtesting framework, and a local AI workspace (pi + pi-web) with data tools, watchlist/data panels, office-document skills and web search. Roadmap: a structured research ledger (theses, evidence, decisions, predictions, outcomes) that turns a trader's judgment into an accumulating, verifiable asset.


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

| # | 目标 | v0.1.2 现状 | 目标版本 |
|---|---|---|---|
| 1 | **记住你在想什么** | 仅有会话记录 | v0.2.0 研究账本 + 跨会话 context + 会话沉淀（观点/证据/预测/主题页） |
| 2 | **持续观察市场发生了什么** | 手动/一键更新行情 + 实时报价 + 公开新闻源表 | v0.3.0 观察引擎；v0.3.2 新闻监听；v0.3.3 推送；v0.5.0 宏观/天气/事件数据 |
| 3 | **主动发现哪些变化会影响你的判断** | — | v0.3.0 规则匹配与 inbox；v0.3.3 主动推送；v0.4.0 触发深度研究 |
| 4 | **自主开展研究，寻找支持证据和反证** | ✅ AI 可自主调用行情工具、AKShare 全接口 MCP、网页搜索、Office 技能 | v0.4.0 deep-research 工作流 + 证据快照 + 图文报告；v0.4.1 主题知识编译 |
| 5 | **用未来的市场表现检验过去的判断** | 策略回测已具备 | v0.2.1 到期结算最小闭环；v0.6.1 校准统计 + 复盘反哺知识 |

> v0.1.2 是「AI 辅助投研执行台」；接下来按 [路线图](docs/roadmap.md) 把会话、研究、观察和验证沉淀为可复用资产。

---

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
4. **启动工作台**（桌面 `thesisfolio 工作台`）：后台启动 pi-web 并自动打开浏览器界面。

装好后能直接做：

```text
在 pi-web 对话里说：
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

python\python.exe -X utf8 scripts\data_import.py ensure --config configs\examples\sma_1m.toml  # 按配置检查/补齐数据
python\python.exe -X utf8 scripts\run_backtest.py configs\examples\sma_daily.toml --ensure-data  # 最小日线示例（缺数据自动补齐）
python\python.exe -X utf8 scripts\check_env.py                           # 环境自检
```

> 最小日线示例：运行 `run_backtest.py configs\examples\sma_daily.toml --ensure-data`（或先 `data_import.py ensure --config configs\examples\sma_daily.toml`），系统会检查本地数据湖，缺数据才下载，已覆盖则跳过。
> 数据根目录默认是项目/安装目录下的 `data/`，可用环境变量 `QS_DATA_DIR` 覆盖。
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

版本号从当前基线 **v0.1.2** 之后重新编排，全部使用明确版本号，不使用 `.x` 占位。每个版本都必须有可验收的最小闭环。

| 版本 | 主题 | 核心交付 | 验收标准 |
|---|---|---|---|
| **v0.1.2**（当前基线） | 可复现的研究执行台 | 数据正确性与复现性补丁；Parquet 数据湖；`ensure` 数据工作流；vn.py 回测；pi/pi-web 工作台；行情工具与面板；统一 thesisfolio 命名 | 导入 1m 数据 → 双均线回测可跑通；缺数据回测前报错并可自动补齐 |
| **v0.2.0** | 研究记忆核心（跨会话起点） | `research/` Markdown 真源（观点/证据/预测/结果/主题页/会话摘要）+ `data/research.db` SQLite FTS5 索引；`scripts/research.py`（`create / revise / list / show / context / ingest-session / due`）；`research-memory` skill；pi `research` 扩展（`thesis_create/update`、`evidence_add`、`prediction_add`、`context_search`）；`/research` 面板；`session_start` / `before_agent_start` 注入旧观点与到期项 | 第二次提出相关问题时，agent 自动引用上次观点、证据、结果，并区分继承/修订/推翻/新增；旧观点只追加版本 |
| **v0.2.1** | 判断验证最小闭环 | `scripts/verify.py`：到期预测按数据湖行情结算，只使用预测时点之后的数据；写 `outcome`；命中率、按信心/品种/主题的校准统计；周/月复盘 Markdown | 一条观点 → 一个预测 → 到期自动结算 → 生成复盘；前视数据被拒绝 |
| **v0.3.0** | 主动观察引擎 | `scripts/observe.py --once/--dry-run`：更新数据湖；检查到期日、价格阈值、事件日期、关键词和主题指标；规则命中写 `research/inbox/` 与 `research/observations/`；URL/内容哈希去重、规则冷却、单实例锁与日志 | 手动运行能产出去重后的 inbox 项；同一事件不重复刷屏 |
| **v0.3.1** | 调度与工作台内提醒 | Windows 任务计划（交易时段每 30 分钟 + 15:35 收盘任务）的 `install_schedule.ps1` / `安装定时任务.cmd`；pi 扩展 `session_start` 提示未读、`before_agent_start` 注入未读摘要、会话打开时轮询 inbox（`session_shutdown` 清理）；`/inbox` 面板（已读/忽略/让 AI 分析） | 不打开工作台时任务照常运行；下次打开自动提示未读，并能进入对应观点/主题 |
| **v0.3.2** | 新闻监听与规则匹配 | 从 `research_desk/channels.tsv` 只启用少量稳定 RSS 与 AKShare 快讯（第一版不抓 73 个 HTML 页）；采集 `source/url/title/published_at/fetched_at/sha256/片段`；观点、主题页、自选股声明 monitors（关键词/标的/阈值/事件/指标）；只对命中项按需调用 LLM 解读 | 一条相关新闻能命中指定观点或主题并写入 inbox；重复新闻被去重；未命中不通知、不消耗 LLM |
| **v0.3.3** | 主动推送与每日摘要 | `scripts/notify.py` 可插拔通道：inbox、Windows Toast、通用 Webhook（飞书/钉钉/企业微信）、可选 SMTP；优先级 `info / review / urgent`；仅 `urgent` 弹系统通知；15:35 生成每日跟踪摘要；snooze/已读/静音时段；本地 `config/notify.toml`（不入库） | 关着工作台也能收到高优先级提醒；普通信息只进 inbox；一天不被同一事项多次打扰 |
| **v0.4.0** | 深度研究与事件研究 | `deep-research` / `event-study` skills：拆解子问题 → 查内部 context → 外部检索（pi-web-access/aktools/数据湖）→ 强制反证与替代解释 → 证据原文快照（URL、抓取时间、sha256）→ 图表与 Markdown/docx/pptx 报告；`ask_user` 确认后生成观点/预测/主题更新 | 研究“美联储历次加息降息影响”可产出证据快照、图表、报告、主题页草稿和待确认观点 |
| **v0.4.1** | 主题知识编译（LLM wiki） | `scripts/wiki.py`：把证据/研究/复盘编译到 `research/topics/`（传导链、历史案例、监测指标、失效条件、开放问题）；维护 `research/raw/`、`topics/index.md`、`log.md`；证据可溯源；主题页可声明 monitors | 主题页能说明“什么条件下有效/失效”，关键事实可追溯；下次研究直接复用 |
| **v0.5.0** | 领域数据扩展（宏观/天气/事件） | 数据湖新增 `data/series/`（时间序列）与 `data/events/`（FOMC、经济数据、天气事件），统一 `source/fetched_at/hash` 与 manifest；Provider 契约；按需接 FRED、NOAA/NASA POWER、政府/交易所日历 | 能下载查询一条宏观/天气序列和一份事件日历，来源与版本可追溯 |
| **v0.5.1** | 场景模板与持续跟踪 | 预置可复用场景配方：美联储利率周期、厄尔尼诺与农产品；包含主题页模板、数据需求、监测规则、报告模板；`observe.py` 持续跟踪天气指标与价格，阈值触发提醒或 deep research | “跟踪今年厄尔尼诺对农产品影响”可从主题初始化 → 持续跟踪 → 触发提醒 → 生成报告走通 |
| **v0.6.0** | 跨会话知识融合 | Context Builder 完整版：跨会话/跨主题召回旧观点、证据、结果、主题页、历史事件；输出结构化 Research Brief（继承/修订/推翻/新增）；主题页自动更新；可选本地 embedding 与关系表/图谱视图（仅在需要时） | 新问题能被旧资产增强；agent 能说明哪些来自过去、哪些是新结论、哪些存在冲突 |
| **v0.6.1** | 校准与复盘反哺 | 校准统计按主题/品种/信心分桶；复盘结论、失效条件、有效传导链写回主题页/playbook；资产复用指标（引用旧观点次数、命中率、主题页更新频率） | 每次验证结果进入知识库并影响下一次判断；能看出哪些知识在被验证、哪些被淘汰 |
| **v0.7.0** | 资产治理与发布 | 稳定 CLI/API 与 schema 版本；数据/知识备份恢复与导出（Markdown/Parquet）；升级迁移；文档、英文 README、Windows 安装包与发布流程完善；可选知识图谱/语义索引插件 | 换机器可完整恢复 `data + research` 资产；升级不丢历史观点和证据 |
| **v1.0.0** | 稳定研究资产平台 | 核心闭环稳定：记忆 → 观察 → 主动提醒 → 深度研究 → 验证 → 复盘反哺；第三方 Provider/Notifier 插件机制；完整测试与发布 | 新用户按文档能完成“写入观点 → 主动跟踪 → 预测结算 → 复盘复用”的完整闭环 |

### 关键依赖

```text
v0.2.0 研究账本/context
   ├── v0.2.1 验证闭环
   ├── v0.3.0 观察引擎 → v0.3.1 调度/工作台提醒 → v0.3.2 新闻监听/规则 → v0.3.3 主动推送/日报
   ├── v0.4.0 深度研究/事件研究 → v0.4.1 主题知识编译 → v0.5.1 场景模板
   └── v0.6.0 跨会话知识融合 → v0.6.1 校准反哺 → v0.7.0 治理/发布 → v1.0.0 稳定版
v0.5.0 领域数据 → v0.5.1 场景模板
```

详见 [docs/roadmap.md](docs/roadmap.md) 与 [docs/research-ledger.md](docs/research-ledger.md)。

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
A: v0.1.2 已具备"自主调用工具开展研究"（第 4 件）以及数据、回测、AI 工作台；接下来按 v0.2.0 研究记忆、v0.2.1 判断验证、v0.3.0 观察引擎、v0.3.1 调度与工作台提醒、v0.3.2 新闻监听、v0.3.3 主动推送、v0.4.0 深度研究、v0.4.1 主题知识、v0.5.0 领域数据、v0.5.1 场景模板、v0.6.0 知识融合、v0.6.1 校准反哺逐步补齐，设计见 [docs/roadmap.md](docs/roadmap.md) 与 [docs/research-ledger.md](docs/research-ledger.md)。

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
