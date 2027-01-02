# AGENTS.md — thesisfolio 工作台指南

给 coding agent / AI 助手看：先了解边界与数据流，再改代码。项目是面向中国市场的开源 AI 投研工作台：AKShare 免费行情 → Parquet 数据湖（DuckDB / vn.py 可读）+ vn.py 回测 + pi / pi-web 本地 AI 工作台。版本见 `VERSION`。

## 先读

- `README.md`：产品定位、快速开始、FAQ
- `docs/IMPLEMENTATION_PLAN.md`：**功能点级实施计划（主线，逐条 review 后推进）**
- `docs/roadmap.md`：版本主题与验收摘要
- `docs/architecture.md`：组件与数据流
- `docs/UI_DESIGN.md`：旧版 pi-web 工作台 Widgets/Panels 设计（过渡对照）
- `docs/workbench-trial.md`：v0.4.1–v0.4.2 内部试用工作台说明（含四屏原型/全局草稿）、验收证据、兼容性与回退
- `docs/data.md`：Parquet schema、数据源限制、ensure 工作流
- `docs/research-ledger.md`：研究数据库、事件/时间语义、决策与知识系统设计

## 架构路由（改什么去哪）

| 要改的能力 | 位置 |
|---|---|
| AKShare 数据源适配 | `thesisfolio/datacatalog.py` |
| Parquet 数据湖读写、OHLC 校验、`_overview.json` | `thesisfolio/datalake.py` |
| 数据需求推断、覆盖检查、manifest | `thesisfolio/dataflow.py` |
| 数据源降级顺序配置 | `config/data_sources.toml`（`datacatalog.load_source_order`） |
| 数据集定义目录（`data/sources/<id>.toml`、公开源表候选导入） | `thesisfolio/dataset_catalog.py`（`configs/examples/sources/` 示例） |
| 行情页核心（自选增删排序/品种搜索/周期聚合/事件锚点/区间引用） | `thesisfolio/market_chart.py`（`workbench_data.py watchlist/instruments/kline`、`/api/watchlist`、`/api/instruments`） |
| 新闻两条路径/转载折叠/事件时间线/关注事件 | `thesisfolio/news_feed.py`（`workbench_data.py news-refresh/news-follow/news-unmerge`、`/api/news-refresh`、`/api/news-follow`） |
| 个人来源（意图/定位原件/试取登记/复取漂移/权限） | `thesisfolio/personal_source.py`（`workbench_data.py source-op` stdin JSON、`/api/source`；草稿/快照/旧版本在数据根 `sources/_drafts|_snapshots|_history`） |
| 六列目录/按类型样本/模型渐进读取/来源验证切换/可修订指标 | `thesisfolio/dataset_view.py`（运行结果 `sources/_runtime.json`；`quant_api.py datasets/dataset`） |
| 候选上游试取/四桶清单/单源停用/回放漂移 | `thesisfolio/upstream_trial.py`（`scripts/upstream_trial.py --list/--trial/--disable/--enable`）；评估与暂缓理由 `docs/upstream-candidates.md` |
| PanWatch 等第三方多市场 Provider | 暂缓（v0.4.10 已评估，见 docs/upstream-candidates.md 重看条件），当前无默认 Provider |
| 数据根目录（`THESISFOLIO_DATA_DIR`） | `thesisfolio/paths.py` |
| 两序列对照（叠加/差值/归一化/缺口留空/导出） | `thesisfolio/series_compare.py`（`workbench_data.py compare`、`/api/compare`、`quant_api.py compare`；基差/期限结构/内外盘暂缓见实施计划 v0.6.1） |
| 回测实验记录（预检中止/失败终止留记录/指纹） | `thesisfolio/backtest_run.py`（`run_backtest.py --record-experiment [--experiment-question]`；引擎仍 `thesisfolio/backtest.py`） |
| 回测/配置读取 | `thesisfolio/config.py`、`thesisfolio/backtest.py` |
| 数据导入、更新、`ensure` | `scripts/data_import.py` |
| 回测入口、数据预检查、`--ensure-data` | `scripts/run_backtest.py` |
| AI 查询数据入口（JSON/文本） | `scripts/quant_api.py` |
| 持续追踪（问题关注/手动检查一次/统一历史截止/事实与观点分离，schema v5） | `thesisfolio/tracking.py`（`workbench_data.py tracking-op`、`/api/tracking`、`scripts/research.py tracking_*` 共用 `check_once`） |
| 定时采集（计划任务/共用采集/补采缺口/暂停维护，schema v6） | `thesisfolio/tracking_schedule.py`（`python -m thesisfolio.tracking_schedule run-due` 后台入口；工作台 `schedule_*` action 与 CLI `tracking_schedule_*` 共用；只调度 `check_once`，不加载工作台/模型） |
| 变化提醒（阈值/发布/更正/复查/去重静音/模型限额唤醒/反馈评估，schema v7） | `thesisfolio/tracking_alerts.py`（工作台研究抽屉“上次查看以来的变化”、`alerts_home` 等 action、CLI `tracking_alerts`/`tracking_rule_add`；自动分析默认关，草稿不能升级成决定） |
| 历史案例对照（相似案例冻结/两条时间线/不可比不虚构收益/可复核摘要，schema v8） | `thesisfolio/history_review.py`（工作台研究抽屉“相似案例”、`history_*` action 与 CLI `history_start` 等共用；先冻结候选再展开后续） |
| 研究记录（冻结引用/按问题组织/保存判断/隔离找回，schema v4） | `thesisfolio/research_record.py`（`workbench_data.py research-op` stdin JSON、`/api/research`；快照在 `research/raw/citations/`，判断走 decision+link） |
| 研究信息分类/索引/事件/观点/证据/预测/实验/决策/统计/context + 通用原语 `record`/`query`/monitor | `thesisfolio/research_store.py`、`scripts/research.py`（`data/research.db` + `research/`） |
| 预测到期确定性结算（无前视）+ 验证守卫（待核对/手填与旧记录不进可信统计） | `scripts/verify.py`、`thesisfolio/verification_guard.py` |
| 自愿预测冻结/改判/可解释统计与校准/复盘建议采纳（schema v9） | `thesisfolio/prediction_review.py`（`research.py prediction_add/revise`、`stats`、`review_suggestion_*`；只数用户明确提交且已验证样本） |
| pi 工具、面板、skills | `pi/thesisfolio/`（含 `workbench` 多 Tab 面板 + `research` 扩展 + skills） |
| 工作台 UI 数据接口（today/watchlist/research/notes/news/review/data/kline/detail） | `scripts/ui_data.py` |
| v0.4.1 内部试用宿主（Pi SDK 会话/SSE/确认框/安全） | `workbench/server.mjs`、`workbench/lib/pi-runtime.mjs`、`workbench/lib/session-snapshot.mjs` |
| v0.4.1–v0.4.2 四屏前端（数据/新闻/行情/研究、全局输入、引用/返回、能力/设置抽屉） | `workbench/public/` |
| 本地资料/四屏只读接口与验收样例 | `scripts/workbench_data.py`（materials/workspace/kline/seed-demo）、`fixtures/v0.4.1/`、`fixtures/v0.4.2/` |
| 默认入口/回退/升级备份/随包核对 | `thesisfolio/entry.py`、`config/entry.json`、`scripts/launch_default.py`、`thesisfolio/upgrade.py`（备份不打包密钥/恢复到新目录）、`scripts/upgrade_check.py`、`docs/maintenance.md`（上手/备份恢复/排障）、`scripts/check_bundle.py`、`启动量化工作台.cmd`（默认）/`启动旧版工作台（回退）.cmd` |
| 工作台启动与离线验收 | `scripts/launch_workbench.py`、`workbench/acceptance.mjs`、`workbench/acceptance_v042.mjs`、`workbench/tests/` |
| vn.py 只读 Parquet 适配器 | `vnpy_duckdb/` |
| 示例策略与配置 | `strategies/`、`configs/examples/` |
| 历史海龟配置（需自带主连数据） | `configs/backtests/legacy/` |
| Windows 安装包与发布 | `installer/thesisfolio.iss`、`scripts/release.ps1` |
| 离线测试 | `tests/` |

## 数据工作流（最重要）

- **数据真源是 Parquet**：`data/bars/<interval>/<symbol>_<exchange>.parquet`，索引 `data/bars/_overview.json`。数据根目录默认项目/安装目录下 `data/`，可用 `THESISFOLIO_DATA_DIR` 覆盖；数据湖、缓存、结果、自选都跟随它。
- **取数只走 `scripts/data_import.py`**（`import` / `update` / `ensure` / `file`）。回测只通过 `vnpy_duckdb` 读本地 Parquet，不直接调用 AKShare。
- **回测配置的 `[data]` 就是数据需求声明**：`vt_symbols` / `interval` / `start` / `end`。`data_import.py ensure --config <toml>` 检查覆盖：已覆盖跳过、缺失才下载；`--update` 才对已覆盖数据集增量更新。
- **回测启动前强制检查数据**：缺数据直接退出（exit 2）并打印补齐命令，不静默跳过；`run_backtest.py <config> --ensure-data` 自动补齐后再回测。
- **复权口径规则**：A股/ETF 的 qfq/hfq 日线必须全量重取并替换，不能增量合并；东财回退新浪时数据为不复权，`adj` 必须为空；`datalake.write_bars` 会拒绝混合不同 `adj` 的合并。
- **OHLC 校验**：价格必须为正且 high/low 覆盖 open/close；非法行丢弃，全部非法直接报错，不填 0。
- **分钟线限制**：AKShare 新浪分钟线只返回近期约 1,023 根；要长期积累必须定期 `update` / `ensure --update`。复权分钟线不支持增量更新。
- **结果可追溯**：回测 `run_meta.json` 记录 `data_manifest` 和 `data_fingerprint`。改数据流程时保留这个行为。
- **vnpy 配置**：`run_backtest.py` / `optimize.py` / `check_env.py` 会调用 `ensure_vt_setting()` 生成 `.vntrader/vt_setting.json`（`database.name = "duckdb"`），避免 vnpy 回退到用户主目录的个人配置（可能是 PostgreSQL）。`.vntrader/` 不入库。

## 常用命令

```bash
# 离线测试（只需 duckdb / pandas / pytest）
python -m pytest tests -q
python -m compileall -q thesisfolio scripts strategies vnpy_duckdb

# 数据检查/补齐（取数需要 akshare）
python scripts/data_import.py ensure --config configs/examples/sma_1m.toml
python scripts/data_import.py ensure --config configs/examples/sma_1m.toml --update

# 回测（需要 vnpy + vnpy_portfoliostrategy）
python scripts/run_backtest.py configs/examples/sma_1m.toml
python scripts/run_backtest.py configs/examples/sma_1m.toml --ensure-data

# 环境自检
python scripts/check_env.py

# v0.4.1 / v0.4.2 内部试用工作台验收（真实 Pi SDK + 离线 mock 模型，不耗 API）
node workbench/acceptance.mjs --report fixtures/v0.4.1/acceptance_report.json
node workbench/acceptance_v042.mjs --report fixtures/v0.4.2/acceptance_report.json
node --test workbench/tests/unit.test.mjs
```

`configs/backtests/legacy/` 的 46 个海龟配置依赖仓库未包含的主连数据，不要把它们当默认可运行示例。

## AI 工作台约定

- `pi` 扩展是**薄封装**：通过 `scripts/quant_api.py` 的 JSON/文本入口调用 Python，不要在 TypeScript 里重复业务逻辑。
- pi 包在 `pi/thesisfolio/`，安装包路径为 `pi-agent/packages/thesisfolio`；`pi/settings.template.json` 指向 `./packages/thesisfolio`。
- 不 fork `pi-web`；v0.4.9 起新工作台为默认入口（`启动量化工作台.cmd`→`scripts/launch_default.py` 按 `config/entry.json` 分发），旧版 pi-web 仅作回退排障（`启动旧版工作台（回退）.cmd` / `--set legacy`），停止给旧面板增加新功能。
- v0.4.1–v0.4.2 内部试用工作台（`workbench/`）用 Pi SDK 驱动自建极简宿主：仅绑定 `127.0.0.1`，所有 `/api/*` 需本地令牌并校验 Host/Origin；前端不接触密钥；不新增任意命令执行/文件路径接口；危险工具需确认；同会话第二写入者只读；旧会话在副本打开、不修改原文件。v0.4.9 起为默认入口；重复启动定位已有实例，停止脚本新旧一并停。
- v0.4.2 四屏严格对齐 Stitch 原型（统一外框/四 Tab/860px 全局输入/离线背景与字体回退，不引入 CDN）；数据/新闻/行情/研究只读本地数据；当前对象引用按页自动带入但移除后不自动补回；草稿/引用按 Pi 会话键保存在本机浏览器，刷新不串问题；未接通操作只提示不显示成功。
- 改完数据/回测逻辑后，同时更新 `docs/data.md` 和对应测试。

## 开发规则

- 不提交 `data/`、`.vntrader/`、`*.parquet`、`*.pfx`、密钥或用户个人配置。
- 测试必须离线：用 `monkeypatch` 构造 AKShare 返回的 DataFrame，不依赖网络。
- 保持单一写入路径：行情只经过 `datalake.write_bars`；回测只读本地数据湖。
- **流程留给模型，约束留给系统**：数据时间、证据溯源、版本不可覆盖、验证无前视等不变量由代码强制；研究流程/角色/模板放在可编辑 skill/prompt，不硬编码成固定状态机或强制模板。
- 保持简洁：新增组件前先判断它是否缩短「观点 → 证据 → 预测 → 结果」；除计划内的轻量 collector（v0.3.0）外不引入常驻服务；行情用 Parquet、结构化研究记忆用 SQLite `research.db`、Markdown 仅单向导出，避免双真源。
- 项目名称统一为 `thesisfolio`，不要再引入旧名；内部 `QS_*` 环境变量暂保留兼容。
- 需要升版本时同步：`VERSION`、`pyproject.toml`、`thesisfolio/__init__.py`、`pi/thesisfolio/package.json`、`CITATION.cff`、`installer/thesisfolio.iss`、`CHANGELOG.md`。

## 工作流

改动流程按 `WORKFLOW.md`（pstack 剧本式：任务剧本、分支与 PR、质量把关、经验沉淀）。
