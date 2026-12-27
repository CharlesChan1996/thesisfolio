# Changelog

## [0.4.2 内部试用] - 2026-12-27

按 Stitch 原型完成四屏统一工作台与全局草稿（内部试用；旧入口与版本号 0.4.0 未切换，未发布安装包）。

### 新增
- **统一外框**：顶部 56px（品牌/四 Tab/单设置入口）、原型色板、随包离线背景图；统一 `workbench/public` 读取本地字体回退，无 CDN/远程脚本；底部 860px 四屏共用输入区。
- **数据页**：`scripts/workbench_data.py workspace` 提供本地数据湖+研究资料只读目录；六列目录、搜索、全部/已获取/我的来源；真实样本详情抽屉；“添加来源”如实标注 v0.4.7。
- **新闻页**：列表+正文、搜索/全部/关注（按当前自选筛选）、来源/发布时间/首次获取、真实关联行情迷你图、事件演变（待公布不显示未来值）、原件快照。
- **行情页**：真实本地 K 线/成交量/MA5·MA10/事件标记（盘后标注），滚轮缩放/拖动平移/双击重置并跨 Tab 还原；周期仅开放真实可用项，未接通周期禁用；显示价格/日期/单位/来源/复权口径。
- **研究页**：默认概览（最近更新/重要行情/重要新闻按原件去重/无增量不编摘要/研究记录抽屉）；对话线程；回答中的原文/标的引用可定位并返回原回答；`研究记录` 抽屉管理 Pi 会话与长期记录。
- **全局草稿与引用**：四屏共用一个草稿；新闻当前对象 + 当前图表自动引用（各最多一项），移除后不自动补回；支持多行文本、文本/图片文件、截图/粘贴网址；图片在文本模型下只说明不发送；按研究问题（Pi 会话）分键保存草稿，刷新不串 A/B 问题。
- **数据接口**：`workbench_data.py workspace/kline`；`/api/workspace`、`/api/kline`；`/api/messages` 支持新闻/图表/网址/附件结构化解析，保持旧 material refs 兼容。
- **交互细节**：局部搜索回车只筛选、中文输入法选词回车不发送；加载占位、空数据与错误/重试状态；1366×768 与 360px 窄屏无横向溢出；四屏选中行/滚动/图表区间/焦点可恢复。

### 验收
- `python -m pytest tests -q`：**55 passed**（原 47 + v0.4.1 5 + v0.4.2 3）。
- `node workbench/acceptance_v042.mjs`：**41/41 passed**（真实 Pi SDK + 离线 mock 模型 + 无头 Chrome；报告 `fixtures/v0.4.2/acceptance_report.json`，截图 `fixtures/v0.4.2/screenshots/`）。
- v0.4.1 验收脚本仍 **36/36 passed**（旧能力不回归）。

## [0.4.1 内部试用] - 2026-12-27

Pi SDK 驱动的最小投研工作台（内部试用；旧版 pi-web 仍是默认入口，未发布安装包）。

### 新增
- **本地宿主与安全边界**：`workbench/server.mjs` 仅绑定 `127.0.0.1`，Host/Origin/随机本地令牌校验、CSP，固定 API 无任意命令执行；前端不接触模型 Key。
- **Pi SDK 会话引擎**：`workbench/lib/pi-runtime.mjs` 复用现有模型设置、`pi/thesisfolio` 扩展/skills 与 Python 入口；支持流式事件、工具确认/选择/输入、停止、失败重试、幂等请求 ID、SSE 事件重放。
- **研究页界面**：`workbench/public/` 暗色原型风格；本地资料只读预览/引用、对话流式回答、工具日志折叠、会话切换/新建、能力抽屉、本地行情摘要；未配置模型/断网仍可读本地资料。
- **会话保护**：同一会话文件锁，第二写入者自动只读并返回旧版入口；旧版缺元数据会话在 `data/workbench/compat-copies/` 副本打开；不兼容版本只读展示；原文件不改动。
- **本地资料接口**：`scripts/workbench_data.py`（`materials` 只读；`seed-demo` 写显式临时目录）；`fixtures/v0.4.1/` 样例 A 周报、M0 日线、自选、带分支/工具结果/缺失附件的旧会话。
- **试用启动器**：`scripts/launch_workbench.py`、`启动研究工作台（试用）.cmd`；旧 `启动量化工作台.cmd` 未改。
- **文档与验收**：`docs/workbench-trial.md`（基线对照、兼容性、失败样例、回退）；`workbench/acceptance.mjs` 离线验收（真实 Pi SDK + mock OpenAI-compatible 模型）；`tests/test_workbench_v041.py`、`workbench/tests/unit.test.mjs`、`fixtures/v0.4.1/acceptance_report.json`。

### 验收
- `python -m pytest tests -q`：**52 passed**（原有 47 + 新工作台 5）。
- `node workbench/acceptance.mjs`：**36/36 passed**（样例 A 流式回答、停止、工具确认、失败重试、重启恢复、只读锁、旧会话保护、无模型离线、能力列表与请求安全）。
- 真实模型冒烟（本机 DeepSeek 临时配置）：样例 A 回答与原件时间/出处一致；未保存任何 Key。

### 遗留
- 四屏（数据/新闻/行情/研究）统一布局与全局草稿属于 v0.4.2。
- 旧面板命令在新工作台标记为依赖旧面板；MCP 真实服务器连接需有可用服务时再做人工验证。
- 普通 Pi + 文件目录的完整人工对照按计划在 v0.4.9 重跑。

## [0.4.0] - 2026-12-23

默认安装的右侧多 Tab 研究面板（pi-web `claim-ui` panel）。

### 新增
- **`scripts/ui_data.py`**：统一 UI JSON 数据接口（today / watchlist / research / notes / news / review / data / kline / detail）；复用本地数据湖、quotes 缓存、research.db/query/stats；缺失返回空/不编造。
- **右侧多 Tab 工作台**（`pi/thesisfolio/extensions/workbench.ts` + `web/workbench-card.ts`）：默认注册 7 个 tab 命令，随 pi 包/安装包默认安装，无需额外插件：
  - `/today`：重点行情 Carousel（红涨绿跌/数字动效/sparkline）、今日要复核（到期观点/预测/事件）、最近动态 CardList、快速记录/问 AI
  - `/watchlist`：分组筛选（全部/期货/A股/指数/ETF）、搜索、Carousel 行情卡、添加/删除、K 线展开、分析
  - `/research`：观点卡片（状态/置信度/可证伪条件/版本数）、预测/outcome、实验/run、查看版本历史/分析
  - `/notes`：交易笔记/决策/机会时间线 + 快速记录
  - `/news`：事件分组 + 新闻/公告/宏观/观察流 + 查看原文/分析
  - `/review`：命中率/样本统计、按信心/品种分组、最近 outcome、生成复盘
  - `/data`：数据集表格（source/行数/起止）、增量更新、打开数据导入向导
- **K 线卡片**：`/today`、`/watchlist` 卡片可展开面板内 K 线（SVG 蜡烛图、OHLC 来自本地数据湖），返回按钮回到原面板；无数据时显示引导。
- **统一动作协议**：`refresh / analyze / open_kline / close_kline / detail / close_detail / add_watch / remove_watch / record_note / send / data_update / data_wizard`；详情展示 thesis 版本/证据/预测、event、observation、outcome、experiment 等。
- 旧的 `/watchlist`、`/research`、`/data` 命令收拢到工作台；原有工具（`research_*`、`market_*`、`watchlist_*`）和 skill 全部保留并默认可用。

### 验收
- `python -m pytest tests -q`：47 passed（新增 `tests/test_ui_data.py` 覆盖 today/watchlist/research/notes/news/review/data/kline/detail）。
- 所有 tab 默认注册；空数据有引导；不依赖 MCP Apps、不 fork pi-web、不引入第二套 SPA。

## [0.3.0] - 2026-12-23

基础加固与通用原语工具层（v0.2.3 + v0.3.0）。

### 新增（v0.2.3 基础加固）
- 三个 research skill 自由度检查（research-memory/method/review 均 20–39 行；触发词、默认选择、逃生舱与可编辑提示；research-memory 补充默认优先 `research_record`/`research_query`）。
- 行情数据源可配置降级链：新增 `config/data_sources.toml`（按市场/周期配置顺序，默认 东财→新浪，期货/分钟按实际实现）；`datacatalog.load_source_order` 读取配置；每次下载记录实际 provider（如 `akshare:eastmoney` / `akshare:sina`）。
- 降级源仍做 OHLC/时间/复权校验（新浪回退 `adj=""`）；`data_import` 把实际 source 写入 Parquet/`_overview.json`/manifest；primary 全失败时抛出错误，不静默返回空。

### 新增（v0.3.0 通用原语工具层）
- `record(kind, payload)` 统一写入原语：支持 observation/event/event_update/thesis/thesis_revise/evidence/prediction/decision/run/experiment/experiment_update/outcome/opportunity/link/monitor；内部按 kind 做 schema/必填校验；旧 CLI 命令全部保留兼容。
- `query(text, filters)` 统一检索原语：支持 kind/symbol/topic/status/start/end 过滤和 `--brief`（等价 context）；扩展检索 run/decision/opportunity；旧 `search`/`context` 保留。
- `record(kind="monitor", payload={...})` 订阅入口：写入 `job` 表（MON-xxxx）并可用 `list_monitors` 查询，供 v0.5.0 持续追踪使用。
- pi 扩展新增 `research_record` / `research_query` 工具；旧工具保留兼容。
- 工具归类（不新建）：`market`=`quant_api.py`，`web`=pi-web-access/aktools，`exec`=bash/`run_backtest.py`/`verify.py`。

### 验收
- `python -m pytest tests -q`：45 passed（新增数据源配置/降级/实际 source、record 全 kind、query 等价与过滤、monitor、CLI 兼容测试）。
- 实测：主源异常时按配置切到下一源并记录实际 source；模型可通过 `record`/`query` 完成记录→检索闭环，旧命令可用。

## [0.2.2] - 2026-12-23

轻结构研究实验、确定性判断验证与自由决策记录（含 v0.2.1 + v0.2.2）。

### 新增（v0.2.1 研究实验与假设分支）
- 可选父子 thesis 关联：`thesis_link` / `thesis_children`（走版本化修订，保留历史）；不强制拆题数量或 A–G 模板。
- `run` 实验审计记录：模型自主 `spec_json`/`goal`，自动捕获 `command/config_path/data_manifest/data_fingerprint/result/artifact_path`；CLI `experiment_create/update/list/show/compare`；`experiment_stats` 提供样本量/t 值/近似 luck-bar 参考（仅参考，不阻断）；`run_backtest.py --record-experiment` 可记录单个回测。
- 自由 typed link：`link_add` / `link_list`（relation 自由文本，不强制枚举）。
- 可编辑 `research-method` skill（提示而非硬编码流程）；pi 扩展新增实验/关联/决策/统计工具。

### 新增（v0.2.2 判断验证、决策记录与校准）
- `prediction` 支持可选 thesis 关联与 `interval`；`scripts/verify.py` 到期基于本地数据湖确定性结算，只使用预测时点之后的数据，拒绝前视，记录 outcome（价格/涨跌幅/方向命中/最大不利偏移/目标区间命中）。
- 自由 `decision` 记录：可选 thesis/opportunity、自由 role/stage/actor、任意条数，不强制四类角色/顺序；CLI `decision_add/list`。
- 可选 `opportunity` 跟踪：`opportunity_add/update/list`（不强制对照组）。
- 原始统计 `research.py stats`（命中率/样本量/按标的、方向、主题、信心分组/最近 outcome）；不规定固定模板。
- 可编辑 `research-review` skill：模型按需读取 stats/outcome/context 自主生成复盘；结果接入 `thesis_show` / `context`。
- schema v2 迁移（run/decision/prediction 新列 + opportunity 表，兼容 v0.2.0 数据库）。

### 验收
- `python -m pytest tests -q`：37 passed（新增 experiment/link/decision/opportunity/verify/无前视/统计/context 测试）。
- 实测：创建父子 thesis → 记录实验（自由 spec/result/manifest）→ 比较/统计 → 创建预测 → `verify.py` 到期结算（基线后数据，方向命中 + 最大不利偏移）→ 自由决策记录 → stats/context 复盘。

## [0.2.0] - 2026-12-23

研究信息分类与索引核心（SQLite-first）。

### 新增
- **研究数据库**：`data/research.db`（SQLite + FTS5 / trigram，<3 字中文查询自动 LIKE 兜底），schema v1：observation（news/announcement/macro/weather/market/position/fundamental/note）、event、event_observation、event_history、evidence、thesis + thesis_version、run、prediction、outcome、decision、job、link、session_note；schema 版本与备份基础。
- **证据快照**：`research/raw/<sha256前缀>.md`（标题/URL/fetched_at/sha256 + 原文），同内容哈希去重；`research/exports/` 单向导出观点 Markdown。
- **统一时间语义**：`occurred_at / published_at / first_seen_at / analyzed_at / tradable_at / outcome_at`，统一 Asia/Shanghai ISO 时间。
- **事件模型与转载去重**：同一事件的多条新闻归并为一个 event，保留全部 observation；event 状态机 `rumor/reported/confirmed/implementing/revised/closed` + 时间线历史；状态更新追加版本。
- **观点/证据/预测版本化**：thesis 需可证伪条件（falsify_if）；修订必须填 reason，只追加新版本不覆盖旧版本；evidence 支持 support/oppose/alternative；prediction 可结算字段。
- **`scripts/research.py` CLI**：`init / ingest / import / classify / event_show / event_update / thesis_create / thesis_revise / thesis_list / thesis_show / evidence_add / prediction_add / search / context / ingest-session / due / export / backup`，统一 JSON 输出。
- **Context Builder v1**：按中文问题/标的/主题召回旧 thesis、事件、证据、反证与预测，返回 Research Brief（含继承/修订/推翻/新增提示）。
- **会话沉淀**：`ingest-session` 需用户确认（`--yes`）后应用候选变更（observation/thesis_create/thesis_revise/evidence_add/prediction_add/event_update），不复制完整聊天记录。
- **pi `research` 扩展**：`research_context`、`research_search`、`research_ingest`、`research_thesis_create`、`research_thesis_update`、`research_evidence_add`、`research_prediction_add`、`research_due`、`research_thesis_list` 工具；`/research` 面板（待复查/活跃观点/事件）；`session_start` 到期提醒、`before_agent_start` 自动注入旧观点/证据上下文。
- **`research-memory` skill**：指导 AI 写可证伪观点、关联证据/事件、先检索再回答、用户确认后修订/沉淀。

### 验收
- `python -m pytest tests -q`：31 passed（新增 `tests/test_research.py` 覆盖分类/检索/事件归并/观点版本/证据快照/预测/context/会话沉淀/CLI/导入/备份）。
- 实际 CLI 验收：创建观点 → 录入新闻并归入 event → 添加反证与预测 → 修订新版本 → 第二次提问 context 召回旧观点/反证 → 导出 Markdown → due 复查。

## [0.1.2] - 2026-12-22

数据正确性与仓库可复现性补丁。

### 修复
- **复权数据更新**：`data_import.py` 对 qfq/hfq 日线改为从起始日全量重取并替换；数据源回退为不复权时拒绝覆盖已有复权数据；复权分钟线不再增量合并。
- **复权口径元数据**：`_overview.json` 持久化 `adj`；`datalake.write_bars` 校验复权口径并拒绝混合合并；兼容旧版无 `adj` 记录的 Parquet 回读。
- **回退源标记**：股票/ETF 从东财回退新浪后，`adj` 如实标记为不复权。
- **OHLC 校验**：写入前丢弃价格非正、high/low 不覆盖 open/close、缺价格的行；全部非法则报错，不再静默填 0。
- **交易所映射**：北交所 `92xxxx` 不再误判为上交所/上交所前缀。
- **默认全历史**：期货、A股、指数、ETF 日线默认起始日统一为 `19900101`。
- **`000001` 代码歧义**：裸代码按股票处理，指数使用 `idx:000001`；支持 `stock:`/`idx:` 显式前缀；自选行情按市场加载。

### 仓库与发布
- 新增最小日线回测示例：`strategies/sma_cross.py` + `configs/examples/sma_daily.toml`。
- 46 个海龟历史配置归档到 `configs/backtests/legacy/` 并注明所需缺失数据；`--all` 只运行可运行示例。
- 补齐 8 个 Windows 启动脚本（数据导入向导、启动/停止工作台、更新数据、运行回测、首次运行向导、环境自检、信任证书），`scripts/release.ps1` 同步复制 `.cmd`、`certs/`、`research_desk/`。
- 源码运行回测/优化/环境自检时自动生成 `.vntrader/vt_setting.json`（duckdb 数据湖配置），避免回退到用户主目录的旧 vnpy 配置；`.vntrader/` 加入 `.gitignore`。
- 示例双均线策略改用 `set_target()` + `rebalance_portfolio()`，反手正确拆分为“平旧仓 + 开新仓”；新增 `configs/examples/sma_1m.toml` 1 分钟示例。
- 新增统一数据工作流：`data_import.py ensure --config <toml> [--update]` 按回测配置检查/补齐数据；`run_backtest.py` 启动前强制校验数据覆盖（缺数据直接失败），`--ensure-data` 可自动补齐；回测 `run_meta.json` 记录 `data_manifest` 与 `data_fingerprint`；数据根目录支持 `QS_DATA_DIR` 覆盖。
- `release.yml` 改为只校验 tag/VERSION，不再创建空 Release；发布由 `scripts/release.ps1` 单一路径完成。
- pi 扩展 `findRoot` 不再依赖 `python/python.exe`，`pythonOf` 支持 `QS_PYTHON` 与系统 `python3`。
- 文档与 schema 修正（14 列），测试从 3 个扩展到 17 个。


## [0.1.1] - 2026-12-22

首个公开版本。

### 新增
- **数据湖（Parquet + DuckDB）**：统一 schema 的行情数据湖 `data/bars/` 与 `_overview.json` 索引；`vnpy_duckdb` 只读适配器（与 vn.py 4.5 的 `get_database()` 无缝对接，回测引擎零改动）。
- **数据导入**：`scripts/data_import.py`（期货主力连续/具体合约、A股、指数、ETF、本地 CSV/Excel；`update` 增量更新）；Tkinter 图形向导 `数据导入向导.cmd`；`更新数据.cmd`。数据源为 AKShare（免 Key），多源回退（东财 → 新浪）。
- **数据接口工具**：`scripts/quant_api.py`（overview / bars / quote / watchlist / catalog）。
- **回测框架**：vn.py 4.5 + vnpy_portfoliostrategy + 海龟组合策略 `strategies/turtle_strategy.py` + 46 个配置；持仓/换月/逐笔手续费/涨跌停/资金约束支持。
- **pi / pi-web 工作台**：pi-web 0.23.0 + pi 1.10.0；一键启动脚本（后台服务 + 自动打开浏览器，端口自动避让）。
- **pi 自研扩展**（`pi/thesisfolio/`）：`market_bars` / `market_quote` / `market_data_status` / `market_catalog` / `watchlist_*` 工具；`/watchlist` 自选行情面板；`/data` 数据湖面板（pi-web 网页卡片，placement=panel）。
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
