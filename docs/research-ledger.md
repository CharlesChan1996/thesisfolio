# 研究记忆与知识系统（Research Memory）— v0.2+ 设计

> 目标：让研究判断从一次会话里的临时结论，变成可积累、可检索、可验证、可复用的资产，并在下一次研究时自动提供上下文。

## 第一性原理

一次会话里值得长期保留的不是聊天全文，而是提炼后的五类东西：

| 类型 | 内容 | 存放位置 |
|---|---|---|
| 事实/观察 | 行情、宏观、天气、新闻事件，带来源与时间 | Parquet 数据湖 / `data/research.db` 观察表 |
| 判断/观点 | 方向、标的、期限、置信度、可证伪条件、下次复查日；版本只追加 | `research/theses/` Markdown |
| 证据 | 原文快照、URL、抓取时间、sha256、立场（支持/反证/替代解释） | `research/raw/` + SQLite 索引 |
| 结构性知识 | 主题页：传导链、历史案例、监测指标、失效条件、经验教训 | `research/topics/`（LLM wiki） |
| 结果与教训 | 预测结算、命中/未命中、最大不利偏移、校准、复盘 | `research/predictions/`、`research/reviews/` |

**原始 pi session 只作溯源，不直接当知识库**：每次会话结束或用户说“沉淀”时提炼成候选观点/证据/主题页更新，经用户确认后入库。

## 分层存储

```text
data/
├── bars/                 行情 OHLCV Parquet（已有）
├── series/               宏观/天气等时间序列 Parquet（v0.5.0）
├── events/               FOMC、经济数据发布、天气事件（v0.5.0）
└── research.db           SQLite FTS5 索引 + 关系表 + 校准统计（可重建）

research/                 Markdown 为真源，人可读、git 可版本化、Obsidian 友好
├── raw/                  证据原文快照（不可变）+ sha256
├── theses/2026/TH-0001.md
├── predictions/
├── reviews/2026-W52.md
├── topics/               主题页：fed-rate-cycle.md、el-nino-agriculture.md、rb-steel.md
├── sessions/             会话沉淀摘要（引用原始 pi session，不复制全文）
├── inbox/                待复核变化
└── log.md                追加式操作日志
```

- **Markdown**：观点、主题页、复盘、证据索引；人可读、可 diff、可迁移。
- **SQLite**：FTS5 全文检索、到期查询、typed links 关系表、校准统计；可由 Markdown + Parquet 重建。
- **Parquet**：行情、宏观/天气序列、事件；与同目录 `_overview.json`/manifest 一起记录 source、adj、fetched_at、hash。
- **pi-memory**：只放 agent 工作记忆（用户偏好、临时笔记、daily log）；领域资产放项目内 `research/`，不依赖某个 agent 的私有记忆。
- **图/向量**：先不引入；关系用 frontmatter 的 typed links + SQLite 关系表，语义检索等 FTS5 + 结构化过滤不够时再加本地 embedding。

## 核心记录模型

| 记录 | 关键字段 | 说明 |
|---|---|---|
| 观点 `thesis` | id、版本、标题、方向/标的、期限、置信度(0-100)、**可证伪条件**、反向条件、下次复查日、状态(active/hit/miss/expired/dropped)、父问题 | 每次修改生成新版本，旧版本不可改 |
| 证据 `evidence` | id、thesis_id、stance(support/oppose/alternative)、来源类型、URL、标题、发布时间、抓取时间、原文片段、sha256 | 同一文章只记一次；冲突来源并存 |
| 观察 `observation` | id、时间、类型(行情/新闻/公告/宏观/天气/持仓)、标的、指标、值、来源 | 由观察层写入；去重 |
| 关联 `link` | from(evidence/observation/thesis/topic)、to(...)、关系(支持/削弱/冲突/属于主题/触发复查)、依据 | 模型推断与原文事实分开 |
| 判断变更 `decision` | id、thesis_id、时间、旧→新、理由、触发因素(人工/观察/验证) | 记录“为什么改主意” |
| 预测 `prediction` | id、thesis_id、标的、基准时点/价格、方向、目标区间、到期日、结算口径 | 到期按数据湖结算 |
| 结果 `outcome` | prediction_id、结算时点、实际涨跌、方向命中、最大不利偏移、备注 | 只使用预测时点之后的数据 |
| 主题页 `topic` | slug、标题、状态、相关标的、监测指标、开放问题、最后更新时间 | LLM wiki 编译产物，供跨会话检索与继承 |
| 会话沉淀 `session_note` | session_id、日期、涉及 thesis/topic/evidence、结论摘要 | 指向原始 pi session 文件 |

## 两个关键新能力

### 1. Context Builder（跨会话“举一反三”）

在任何新研究或回测前，先生成精简的 **Research Brief**：

```text
问题/新想法
  → 主题页：相关传导链、历史案例、监测指标
  → 旧观点：相关 thesis（含已结算 outcome 与失败教训）
  → 当前活跃预测与待复查项
  → 近期观察/证据/冲突
  → 输出：继承 / 修订 / 推翻 / 新增 + 还缺什么证据
```

`scripts/research.py context --topic <topic>` 输出结构化 JSON/Markdown；pi 扩展通过 `before_agent_start` 或 `context_search` 工具注入。没有这一步，保存再多会话也不会自动融合。

### 2. 会话沉淀（Session Distillation）

`scripts/research.py ingest-session` 或用户说“沉淀一下”时：

1. 读取刚结束的会话摘要（pi session 文件）；
2. 提取候选：新观点、观点修订、预测、证据、主题页更新、待验证问题；
3. 用 `pi-ask-user` 确认；
4. 写入 Markdown（旧版本只追加）+ 更新 SQLite 索引 + 记录原 session 引用。

## 主动观察、提醒与验证闭环

- `scripts/observe.py`（v0.3.0）：更新数据湖；检查价格阈值、到期日、事件日期、关键词和主题指标；规则命中写入 `research/inbox/` 与 `research/observations/`；URL/内容哈希去重、规则冷却、单实例锁。
- 调度与工作台提醒（v0.3.1）：Windows 任务计划（交易时段每 30 分钟 + 15:35 收盘任务）触发；pi 扩展在 `session_start` 提示未读、`before_agent_start` 注入未读摘要，`/inbox` 面板查看与处理。
- 新闻监听与规则匹配（v0.3.2）：只启用稳定 RSS 与 AKShare 快讯；观点/主题页/自选声明 monitors；只对命中项按需调用 LLM 生成简短影响解读。
- 主动推送（v0.3.3）：`scripts/notify.py` 支持 inbox / Windows Toast / 通用 Webhook / 可选 SMTP；只对 urgent 弹系统通知，15:35 生成每日跟踪摘要，支持 snooze、已读、静音时段。
- `scripts/verify.py`（v0.2.1）：到期预测只读预测时点之后的数据湖数据结算；生成 outcome、校准统计、周/月复盘。
- `scripts/wiki.py`（v0.4.1）：deep-research 产出的证据/图表编译进 `research/topics/`；校验事实可追溯到 raw/证据；复盘结论反写主题页（v0.6.1 完整反哺）。

## 场景映射

- **历史事件研究**（如美联储加息降息）：v0.4.0 `event-study` + 深度研究 → 主题页 `fed-rate-cycle.md` + 证据快照 + 报告 + 监测规则（v0.4.1 编译）。
- **厄尔尼诺与农产品**：v0.5.0 `series`/`events` 数据 + v0.5.1 场景模板（主题页传导链、监测规则、报告模板）+ 定期 observe → 阈值提醒或触发 deep research。
- **新想法融合旧观点**：v0.6.0 context builder 先召回旧 thesis/outcome/topic，再回测或深度研究；新结论写回主题页与新版本观点，v0.6.1 校准反哺。

## 原则

- 旧判断不删除：只追加版本；结果验证只看预测时点之后的数据。
- 证据与推断分开：原文事实、模型推断、人的决定分字段记录。
- 先规则后模型：定时观察与提醒用确定性规则，触发后才调用 LLM，不做 24 小时常驻 Agent。
- 不要求全自动：先由人确认，再逐步开放自主流程。
