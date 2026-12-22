# 研究记忆与知识系统（Research Memory）— 设计文档

> 依据《思路推演》与现有 thesisfolio 架构整理。功能点级执行计划见 [`IMPLEMENTATION_PLAN.md`](IMPLEMENTATION_PLAN.md)。

## 目标

把交易者的研究过程沉淀为可复用资产，而不是保存聊天全文：

- 记住你在想什么（观点/假设版本）
- 持续观察市场发生了什么（observation / event）
- 主动发现什么变化影响判断（规则、事件、期限、阈值）
- 自主开展研究，寻找支持证据与反证（deep research / event study）
- 用未来市场表现检验判断（prediction / outcome / 四类决策 / 校准）

## 三层数据

```text
客观市场数据（Parquet 数据湖，可追溯）
├── data/bars/           OHLCV 行情（现有）
├── data/series/         宏观/天气/持仓/产业指标时间序列（v0.5.0）
├── data/events/         FOMC/数据发布/天气/公告事件日历（v0.5.0）
└── research/raw/        新闻/公告/研报原文快照 + URL + fetched_at + sha256

AI 研究数据（SQLite data/research.db 为唯一结构化真源）
├── observation          原始新闻/数据/事实，保留版本、来源、hash
├── event                真实世界事件：合并转载、状态演变、时间线
├── link                 event/observation/evidence/thesis/topic 的 typed links
├── thesis + thesis_version   个人假设，可证伪条件，旧版本只追加
├── run                  研究实验/任务（固定评估规范、输入、产物、结果）
├── decision             决策记录（四类角色，见下）
├── outcome              事件后市场反馈/预测结算
└── job                  监听、复查、重试、调度任务

个人决策数据（同一 research.db，与 thesis/outcome 关联）
├── 基础规则判断
├── 我的初判（看 AI 意见之前）
├── AI 独立判断
├── 我的终判
├── 实际交易 / 放弃的交易
└── 复盘结果

派生阅读层（单向导出，不做第二写入口）
├── research/topics/     主题页（传导链/历史案例/监测指标/失效条件）
├── research/reviews/    周/月复盘 Markdown
└── Markdown 导出（thesis/event/主题）
```

说明：早期草案用“Markdown 真源 + SQLite 索引”。随着事件去重、实验、四类决策、时间窗口、job 调度等强关系/强时效需求出现，改为 **SQLite 作为结构化真源，Markdown 作为单向导出和阅读层**，避免双写不一致。行情仍存 Parquet 数据湖；旧 PostgreSQL 只作为可选数据源/桥接，不成为公共版本默认依赖。

## 时间语义（必须保留）

| 字段 | 含义 |
|---|---|
| `occurred_at` | 事件实际发生时间 |
| `published_at` | 原始信息发布时间 |
| `first_seen_at` | 系统首次采集/发现时间 |
| `analyzed_at` | AI 分析完成时间（记录模型/prompt 版本） |
| `decided_at` | 用户确认判断/决策时间 |
| `tradable_at` | 对应合约首次可模拟成交时间 |
| `outcome_at` | 市场反馈/结果结算时间 |

统一使用 `Asia/Shanghai`；所有回放/验证必须用当时可见的信息与 `tradable_at`，禁止把晚发现的消息当成更早已知。

示例：蒙古煤矿事故第 1 篇首发 → 财联社/金十等转载 → Mysteel 补充产能 → 矿方公告 → 监管确认停产 → 提前复产。数据库形成 **7 条 observation → 1 个持续演化 event → 独立事实/版本 → 受影响品种 → 需要重新检验的 thesis**，不把转载当独立确认。

Event 状态建议：`rumor / reported / confirmed / implementing / revised / closed`，保留每次状态变化的时间和来源。

## 研究与决策模型

| 记录 | 关键字段 |
|---|---|
| `thesis` | id、标题、标的/主题、方向、置信度、期限、可证伪条件、反向条件、`next_review_at`、状态、父问题/子问题 |
| `run` | id、父 thesis、假设变体、固定评估规范（入场/离场/成本/样本/区间/数据 manifest）、状态、产物、结果摘要 |
| `prediction` | thesis_id、标的、基准时点/价格、方向/目标区间、到期日、结算口径 |
| `outcome` | prediction/run/机会 id、结算时点、实际涨跌、命中、最大不利偏移、备注（只用结算时点后数据） |
| `decision` | opportunity id、role（base_rule / user_initial / ai_independent / user_final）、判断、理由、时间 |
| `job` | 类型（watch/verify/review）、计划时间、状态、重试次数、去重键 |

- 同一机会保留四个独立决定；即使放弃也继续影子跟踪；可选随机对照组（仅人工复查）用于评估 AI 的因果价值。
- AI 独立判断必须在看到用户意见之前保存，避免锚定/偏见污染对照。
- **AI 做研究自由**：理解语义、提出产业链传导、提出假设、找反证、决定研究方向；**程序做确定性约束**：原始数据、数值计算、时间校验、回测、保证金/风险、权限、版本存档。

## 跨会话记忆（Context Builder + Session Distillation）

**Context Builder**：输入新问题/标的/主题，输出精简 Research Brief：

- 相关旧 thesis（含版本、结果、失败教训）
- 相关 event/evidence/topic/历史相似事件
- 当前活跃 prediction、待复查项、冲突
- 明确建议：继承 / 修订 / 推翻 / 新增 + 还缺什么证据

检索首先用 SQLite FTS5 + 标签/标的/主题 + typed links；只有结构化检索不足时再引入本地 embedding，不把向量库/图数据库作为必需。

**Session Distillation**：读取会话摘要 → 提取候选 event/evidence/thesis 版本/实验/待研究问题 → `pi-ask-user` 确认 → 写入 `research.db` + 引用原始 pi session。原 session 只存不在知识库复制全文。

## 主动监听与推送（v0.3.0–v0.3.2）

- 轻量 Python collector 常驻（或 `--once` 调试），只做采集/去重/规则/job；**LLM 不常驻、不做全量分析**。
- 频率：快讯 2–5 分钟、产业源 15–60 分钟、公告按发布习惯、K 线完成时、收盘任务、发布窗口数据；休眠恢复补采并记录延迟。
- monitors 来自 thesis/topic/watchlist/events：关键词、标的、价格阈值、事件日期、指标阈值。
- 命中写入 `research/inbox/` + observation；URL/内容哈希去重；规则冷却、安静时段、单实例。
- 命中后才按需调用 LLM 生成影响解读（支持/削弱哪些 thesis、关键未知、下一步观察），记录模型/prompt/token。
- 推送分级：`info / review / urgent`；仅 urgent 弹 Windows Toast/Webhook；inbox 始终保留；15:35 每日摘要；snooze/已读/静音。
- 工作台内：pi 扩展 `session_start` 提醒、`before_agent_start` 注入未读、`/today` `/research` `/review` `/inbox` 页面；不另做第二套 SPA。

## 研报与主题知识

- **主题页** `research/topics/`：传导链、历史案例、监测指标、失效条件、开放问题、关联 thesis/event；由 SQLite 单向导出；`scripts/wiki.py` 校验事实可追溯到 evidence/raw。
- **四个研报 skill**（`qs-morning` / `qs-weekly` / `qs-spot` / `qs-index`，v0.4.2）：接入统一 event/thesis/evidence/outcome，保留来源校验/checks/PDF/HTML 流程；去除旧绝对路径，不复制受限数据/全部旧脚本。
- **深度研究**（v0.4.0）：历史事件研究采用两阶段选择（先盲选案例，再揭示后续），强制反证/替代解释，图表与 Markdown/docx/pptx 报告；事件→产业链→品种的传导路径保留版本与置信度。

## 旧资产桥接（v0.1.3）

- 旧 QuantStudio 工作区（D 盘）保留为本地资产源，不复制 22GB 数据进仓库/安装包；通过清单和 `QS_DATA_DIR`/本地配置接入。
- 优先资产：`research_desk/desk.sqlite`（新闻/轮询）、`results/qhrb/positions.csv`、`results/qhrb_people/{panel,events}.csv`、旧 PostgreSQL 选定合约/区间、旧 results 研究记录、四个 `qs-*` skills。
- 旧新闻/数据的原始时间与哈希必须保留；缺少真实首发时间的记录不能当作可执行信号。
- 旧原型 `cloud-research-workbench` / `quantstudio-pi` 不产品化；旧脚本只移植服务闭环的少数模块。

## 原则与非目标

- 结构化真源唯一：SQLite `research.db`；行情 Parquet；Markdown 单向导出。
- 旧判断不删除、只追加版本；验证只用预测时点之后的数据。
- 规则先行、LLM 按需；不常驻 LLM、不自动下单。
- 不预先引入 Neo4j、向量数据库、多 Agent 编排、实盘、多用户 SaaS；每加组件必须解决已出现的具体问题。
