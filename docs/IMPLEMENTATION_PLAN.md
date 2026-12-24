# thesisfolio 实施计划（Review & 推进主文档）

> **这份文档是后续功能推进的主入口**：每次只 review 一个版本，逐条确认功能点是否做、改范围或暂缓；确认后的条目由 agent 实现并回填 `[x]`、commit 与测试。
>
> 文档层级：
> - `AGENTS.md` — agent 工作规则与架构约束
> - **`docs/IMPLEMENTATION_PLAN.md` — 功能点级执行计划（你逐条 review 这份）**
> - `docs/roadmap.md` — 版本主题与验收标准（摘要）
> - `docs/research-ledger.md` — 数据模型与设计原则
> - `docs/architecture.md` / `docs/data.md` — 当前已实现架构

## Review 方式

1. 按版本从上往下推进，不跨版本合并实现。
2. 每个功能点有编号（如 `0.2.0-03`），状态：`[ ] 待 review` → `[~] 已确认/进行中` → `[x] 已完成` → `[ ] 暂缓/不做（注明原因）`。
3. 你只需回复类似：“v0.2.0 的 01/02/05 做，03 改成只读挂载，04 暂缓”。
4. 未确认的条目不实现；确认后新增/修改代码必须带测试和验收记录。
5. 每个版本完成时更新 `CHANGELOG.md`、`docs/roadmap.md`、本文件状态。

## 当前基线：v0.2.2

- v0.1.2：数据湖 + `ensure` 工作流 + vn.py 回测 + pi/pi-web + 行情工具/面板 + AGENTS.md + 统一 thesisfolio 命名。
- v0.2.0（✅）：研究信息分类与索引核心（SQLite-first）— schema v1、事件/转载去重、观点/证据/预测版本化、Context Builder、会话沉淀、CLI、pi `research` 扩展、`/research` 面板、`research-memory` skill。
- v0.2.1/v0.2.2（2026-12-23 ✅）：轻结构实验/run 记录、自由 link/父子视图、可编辑 `research-method` skill；确定性 `verify.py` 无前视结算、自由决策记录、可选 opportunity、原始统计、可编辑 `research-review` skill、schema v2 迁移；37 tests passed。

---

## v0.2.0 — 研究信息分类与索引核心（SQLite-first）

目标：用户通过 AKShare 自己获取行情（走现有 `data_import.py` / `ensure`），产品负责把用户在会话和研究中产生的信息**分门别类放到统一研究库，并建立可检索索引**。不迁移旧本地工作区/私有数据库；不要求用户使用 PostgreSQL。

- [x] **0.2.0-01 信息分类体系与 SQLite schema v1**
  - 明确分类：`observation`（news/announcement/macro/weather/market/position/fundamental/note）、`event`、`evidence`、`thesis + thesis_version`、`run`、`prediction`、`outcome`、`decision`、`job`、`link`（topic 主题页作为派生视图）
  - `data/research.db`（SQLite + FTS5）：表、索引、schema 版本表、迁移脚本、备份/恢复基础
  - 时间字段：`occurred_at / published_at / first_seen_at / analyzed_at / decided_at / tradable_at / outcome_at`（Asia/Shanghai）
  - 证据快照：`research/raw/` 保存 URL、标题、抓取时间、原文片段、sha256；同内容哈希去重
  - 待确认：分类枚举、字段、event 状态（`rumor/reported/confirmed/implementing/revised/closed`）
- [x] **0.2.0-02 信息录入与导入（用户自己的数据）**
  - 录入用户观点/笔记/新闻链接/公告/宏观/持仓/产业观察，自动归类到对应表；行情引用现有 Parquet 数据湖（`data_manifest`）
  - 支持导入本地 CSV/Markdown 笔记到指定分类（用户自己的资料）；AKShare 拉取仍走 `data_import.py ensure`
  - 验收：任选一条新闻/笔记可归入 observation/evidence/event 并通过分类、标的、主题、时间、关键词检索
  - 待确认：首批可导入的信息类型与目录约定
- [x] **0.2.0-03 事件模型与新闻去重 v1**
  - 同一事件的多条转载归类到一个 event；event 状态机与时间线；保留全部 observation
  - 规则去重（URL 规范 + 内容哈希 + 标题相似）；LLM 语义去重后续按需
  - 验收：7 条转载新闻可归并为 1 个 event，保留每条来源与时间
- [x] **0.2.0-04 观点/证据/预测版本化**
  - thesis 字段：id、标题、标的/主题、方向、置信度、期限、可证伪条件、反向条件、`next_review_at`、状态、父问题/子问题
  - evidence 支持/反证/替代解释；prediction 字段（标的、基准时点/价格、方向、目标区间、到期日、结算口径）
  - 旧版本只追加不修改；Markdown 单向导出（不是第二写入口）
- [x] **0.2.0-05 `scripts/research.py` CLI**
  - 子命令：`ingest / classify / thesis_create / thesis_revise / thesis_list / thesis_show / event_show / search / context / ingest-session / due`
  - 统一 JSON 输出，供 pi 扩展与脚本复用；业务逻辑不写进 TypeScript
  - 待确认：CLI 字段格式与批量导入格式
- [x] **0.2.0-06 检索索引、Context Builder v1**
  - 检索：FTS5 + 分类/标的/主题/时间过滤 + link 关系；暂不上 embedding/图谱
  - 输入问题/标的/主题 → 精简 Research Brief：旧 thesis（含结果）、events/evidence、未决问题、冲突、建议继承/修订/推翻/新增
  - 验收：用户自己 AKShare 取数并录入信息后，第二次相关提问能自动带出旧观点/事件/证据并标注来源与冲突
- [x] **0.2.0-07 会话沉淀（ingest-session）**
  - 读取会话摘要 → 提取候选 observation/event/evidence/thesis 版本/待研究问题 → `pi-ask-user` 确认 → 入库 + 引用原 session
  - 不把完整聊天记录复制进知识库
  - 待确认：会话结束自动提示 vs 用户说“沉淀一下”触发
- [x] **0.2.0-08 pi `research` 扩展与 `/research` 面板**
  - 工具：`thesis_create/update`、`event_search`、`context_search`、`due` 等（薄封装 `research.py`）
  - 面板：按分类浏览 observation/event/thesis/evidence 与待复查项；`session_start` / `before_agent_start` 注入提醒与旧观点
  - 待确认：第一版是否需要面板，还是先用工具 + CLI

**v0.2.0 验收（2026-12-23 ✅）**：用户用 AKShare 取数后，信息能按分类入库并检索；能完成“提出想法 → 存为 thesis/evidence → 下次相关提问自动带出旧内容 → 沉淀会话生成新版本”的闭环。

实现位置：`thesisfolio/research_store.py`、`scripts/research.py`、`pi/thesisfolio/extensions/research.ts`、`pi/thesisfolio/web/research-card.ts`、`pi/thesisfolio/skills/research-memory/`；测试 `tests/test_research.py`（31 passed）。

## v0.2.1 — 研究实验与假设分支（轻结构、模型自主）

目标：给模型提供**记录、检索、比较研究实验**的工具和一个轻量的可编辑研究提示，而不是把研究方法固化成一成不变的流程。**流程、拆题方式、实验设计、角色分工由模型自主决定**；系统只保证记录可复现、可追溯、可比较。

> 原则：**流程留给模型，约束留给系统**。不强制 A–G 模板、不强制子问题数量、不强制固定实验字段/步骤/角色；随着模型升级，只需升级可编辑 skill/提示词，不需要改数据模型或硬编码工作流。

- [x] **0.2.1-01 假设分支关联（可选、自由）**
  - 复用 `thesis.parent_id` 表达父/子问题或分支；提供 `thesis_link` / `thesis_children` 等工具，让模型自行决定是否拆题、拆几个、如何命名
  - 不要求固定数量和 A–G 模板；单条 thesis 直接做实验也允许
- [x] **0.2.1-02 实验/研究 run 记录（审计用，不规定方法）**
  - `run` 表最小字段：id、可选 `thesis_id`、自由文本 `goal/question`、自由格式 `spec_json`（模型决定放什么：假设、参数、评估口径、样本条件等）、`command/config_path`、自动捕获的 `data_manifest`/`data_fingerprint`、`status`、`result_json`/`artifact_path`、创建/更新时间
  - 不强制入场/离场/成本/样本字段；可选项仅用于比较展示，缺省不阻止记录
  - `scripts/research.py` 新增 `experiment_create / experiment_update / experiment_list / experiment_show / experiment_compare`（JSON 输出）
  - 提供轻量接入：`run_backtest.py` 可选 `--record-experiment` 或包装函数自动写入配置/数据 manifest/结果路径；也可由模型手动 `experiment_create` 记录任意自建研究脚本的结果
  - 记录失败/负结果与重复尝试（供模型参考，**不作为强制门禁**；可选 `experiment_stats` 计算样本量/t 统计/luck-bar 作为参考，不阻断研究）
- [x] **0.2.1-03 可编辑研究提示/skill（非代码）**
  - 新增 `research-method` skill（Markdown，可随时修改，不写死在代码里）：提醒模型可证伪条件、基准率、反证/替代解释、数据切分、成本与样本不足告警等研究习惯；是否遵循、如何拆题由模型自主决定
  - 支持后续按模型/用户偏好调整 prompt，不需要发新版本代码
- [x] **0.2.1-04 事件/产业链关联（自由 typed link）**
  - 复用 `link` 表，提供 `link_add` / `link_list` 工具，允许模型用自由文本 relation 关联 thesis / event / evidence / topic / asset；建议常用关系（支持/削弱/冲突/属于主题/触发复查/因果候选）但不强制枚举
- [x] **0.2.1-05 研究上下文与实验检索**
  - `context` / `search` 结果包含相关实验/run 与历史尝试，帮助模型自主决定下一步；`experiment_list --thesis` 可查同一观点的历史探索

**v0.2.1 验收（2026-12-23 ✅）**：用户提出假说后，模型可自主决定如何拆解/设计实验，并通过工具把实验（含自建脚本/回测）记录进 `run`，保留可复现配置、数据 manifest 和结果；之后可检索/比较/引用这些实验；**没有任何强制模板、固定字段或固定步骤**。更换模型或修改 skill 即可改变研究方式。

实现：`thesisfolio/research_store.py`（schema v2/run/link/experiment_stats）、`scripts/research.py`（experiment_*/thesis_link/link_*）、`scripts/run_backtest.py --record-experiment`、`pi/thesisfolio/extensions/research.ts`、`pi/thesisfolio/skills/research-method/`。

---

## v0.2.2 — 判断验证、决策记录与校准（轻结构）

目标：用未来数据确定性检验预测，同时让决策记录与复盘保持自由，不强迫用户/模型走死板的“四类决策”仪式。**结算与时间约束由代码强制；判断、决策、复盘方式由模型/用户自主决定。**

- [x] **0.2.2-01 预测与到期结算（系统硬约束）**
  - `prediction`（可关联 thesis 或独立预测；标的、基准时点/价格、方向、目标区间、到期日、自由文本结算口径）→ `outcome`
  - `scripts/verify.py`：到期只读预测时点之后的数据湖数据结算，拒绝前视；保存数据 manifest/fingerprint；触发结算由模型/用户/定时任务调用，**结算规则与数值由代码确定性计算，不让 LLM 编造**
  - 验收：合成预测到期自动结算，结果可复现；前视数据被拒绝
- [x] **0.2.2-02 决策记录（自由角色、任意条数）**
  - `decision` CLI/工具：可选 `thesis_id` / `opportunity_id`、自由的 `role/stage/actor`（不强制四类）、`choice`、`reason`、`decided_at`
  - 用户/模型可记录任意数量的判断变化或意见（例如 AI 初判、人工终判、复盘修正）；不强制先后顺序或固定字段
  - 交互方式灵活：对话工具、CLI、future `/research` 面板；模型可自行决定是否记录及记录粒度
- [x] **0.2.2-03 机会/影子跟踪（可选能力）**
  - 提供可选 `opportunity` 跟踪（放弃/观察中的预测或想法继续记录后续 outcome/观察）；不强制对照组、不强制四类记录
  - 模型可选择跟踪值得复盘的机会；数据与结果保留，供后续复盘
- [x] **0.2.2-04 统计与复盘（原始工具 + 模型自主生成）**
  - 提供确定性统计工具/CLI：命中率、样本量、按 confidence/symbol/topic 分组等原始统计（返回数据，不规定模板）
  - 复盘 Markdown 由模型按需生成（用户说“复盘一下”或定时触发）；skill `research-review`（可编辑提示）引导分析角度，不强制固定章节/结论
  - 统计只作为参考与证据，不作为限制模型研究方向的硬门禁；若用户希望严格晋升/风控，可额外启用可选脚本/配置
- [x] **0.2.2-05 验证与复盘接入 context**
  - `context` / `thesis_show` 可查看 prediction、outcome、decision 与原 session 引用；复盘结论可写回 `research/notes` 或由模型决定更新 thesis/topic 草稿

**v0.2.2 验收（2026-12-23 ✅）**：可注册预测并由 `verify.py` 无前视结算；决策记录可自由记录（任意角色/数量），不强制四类；模型能读取 outcome/统计并用可编辑提示自主生成复盘；所有结算数值可追溯、可复现。

实现：`scripts/verify.py`（确定性结算/拒绝前视）、`thesisfolio/research_store.py`（outcome/decision/opportunity/stats/schema v2 迁移）、`scripts/research.py`（decision/opportunity/stats/prediction）、`pi/thesisfolio/extensions/research.ts`、`pi/thesisfolio/skills/research-review/`；测试 `tests/test_research_v021_v022.py`（37 passed）。

## v0.2.3 — pi-web 工作台 UI 与行情 Widgets

目标：在 pi-web 右侧 panel 内构建简洁美观的工作台 Widgets/Panels，让用户打开即看到行情、今日要复核事项，并能一键让 AI 分析。详细设计见 [`docs/UI_DESIGN.md`](UI_DESIGN.md)。**只做 UI/数据接口，不做 collector/推送；不 fork pi-web、不引入第二套 SPA。**

- [ ] **0.2.3-01 统一 UI 数据接口 `scripts/ui_data.py`**
  - `today / watchlist / research / review` 子命令，单次返回纯 JSON；避免每个 widget 各起 Python 进程
  - 行情复用 `quant_api.py`/`datacatalog.quotes` 的 15 秒缓存；sparkline 来自本地数据湖近 20 根收盘
  - 返回 `updated_at / market / watchlist / due_theses / due_predictions / events / unread`；缺数据显示空/`-` 不编造
  - 待确认：`today` 的首批重点标的（自选前几个 vs 固定 RB0/I0/JM0/IF0…）
- [ ] **0.2.3-02 `/today` PanelHeader + MarketStrip 行情条**
  - PanelHeader：标题、刷新、`已更新 HH:MM`、数据源/stale 状态、轻量 spinner、行内错误
  - MarketStrip：3–6 个行情 chip（代码/名称/最新/涨跌幅红涨绿跌/近 20 根 sparkline）；数字变化轻动效（number-flow 模式）
  - 点击 chip → `card.send({type:"analyze"})` 让 AI 结合 `market_bars` + `research_context` 分析
- [ ] **0.2.3-03 WatchTable 自选表**
  - 紧凑列（代码/名称/最新/涨跌%/成交或持仓/时间）；`/` 搜索过滤、列头排序（TanStack table 模式）
  - 添加/删除复用 `quant_api.py watchlist`；分析按钮发消息；轮询 15–30 秒，面板关闭停止
- [ ] **0.2.3-04 TodayAgenda 今日要复核**
  - 数据来自 `research.py due` + `event_show --list` + 未读 inbox（v0.3.0 前 inbox 可为空）
  - 分组：到期观点 / 到期预测 / 近期事件 / 未读；显示 ID、标题、标的、日期/状态 pill；点击分析/查看
  - 空状态引导“让 AI 记一条观点”
- [ ] **0.2.3-05 ResearchSearch 命令面板（cmdk 模式）**
  - `/` 聚焦、↑↓、Enter、Esc；搜索观点/事件/证据/实验/决策/观察，结果带 kind pill 与 ID
  - 调 `research.py search` / `context`；点击结果让 AI 分析
- [ ] **0.2.3-06 `/review` ReviewMiniStats + MiniCalendar**
  - ReviewMiniStats：命中率、已结算样本、最近 outcome（raw stats，不固定门槛/模板）；“复盘”按钮调 `research-review` skill
  - MiniCalendar（react-day-picker 模式）：月视图标记 `next_review_at`/prediction expiry/event 日期，点击过滤 TodayAgenda
- [ ] **0.2.3-07 视觉规范与响应式**
  - 使用 pi-web 主题 CSS 变量；红涨绿跌、tabular-nums、8px 间距、8–10px 圆角、低对比边框
  - 骨架屏/空状态/错误/stale；320px 窄面板无横向溢出；不直接引入 React/npm UI 依赖到无网络 sandbox card
  - 待确认：`/watchlist` 是否保留独立标签，还是合并进 `/today` 后保留入口

**v0.2.3 验收**：打开 `/today` 10 秒内看到重点行情、更新时间、今日到期/事件；红绿正确、缺失显示 `-`；点击 chip/行可让 AI 分析；刷新/轮询不阻塞聊天；320px 无横向溢出；不 fork pi-web、无第二套 SPA。

---

## v0.3.0 — 主动监听引擎（常驻 collector，不含 LLM）

目标：工作台关闭时仍能持续监听新闻/公告/数据；规则命中才入库/提醒。
**架构例外**：允许一个轻量 Python collector 常驻进程；LLM 不常驻，不在采集进程里做全量分析。

- [ ] **0.3.0-01 `scripts/observe.py` collector**
  - 模式：`--daemon`（常驻）与 `--once`（调试）；单实例锁；日志；休眠恢复后补采并记录延迟
  - 频率可配置：快讯 2–5 分钟、产业源 15–60 分钟、交易所公告按发布习惯、K 线完成时、收盘后任务
  - 待确认：常驻进程 vs Windows 任务计划（建议常驻仅采集，开机自启可配置）
- [ ] **0.3.0-02 数据源注册与健康监测**
  - 启用少量稳定源：RSS + AKShare 快讯 + 交易所公告（首批名单与限流配置待 review）；用户自取行情仍走 `data_import.py ensure`
  - 健康状态：最后成功/失败、延迟、错误；不抓未授权/高频源；不重复采集
  - 待确认：首批启用源清单、频率与限流
- [ ] **0.3.0-03 规则引擎与 `job` 调度**
  - monitors 来自 thesis / topic / watchlist / events：关键词、标的、价格阈值、事件日期、指标阈值
  - 命中写入 `research/inbox/` + `observation`；URL/内容哈希去重；冷却时间；安静时段；单实例
  - `job` 表支持到期复查、重试、失败恢复
  - 待确认：首批规则类型与优先级定义
- [ ] **0.3.0-04 事件演化与公告更新**
  - 新消息可更新已有 event 状态（如“传闻 → 官方确认/推迟实施”）；保留版本时间线
  - 价格/成交/持仓等行情变化与事件时间对齐（`tradable_at`）
  - 验收：模拟蒙古口岸事件：多家转载合并为一个 event，官方公告后追加新版本，不覆盖旧判断
- [ ] **0.3.0-05 数据更新任务**
  - 定时执行 `ensure/update`（自选/活跃 thesis 标的）；收盘后运行 `verify.py`
  - 失败记录、重试、不阻塞 UI

**v0.3.0 验收**：关闭工作台网页后 collector 照常运行；新相关事件只生成 1 条去重 inbox 项；休眠恢复后补采并显示延迟；无 LLM 全量调用。

---

## v0.3.1 — 工作台内提醒与 Inbox 集成

目标：承接 v0.2.3 的工作台 UI，把 v0.3.0 collector 的去重 inbox 接入 panel 与提醒；不重复做 UI 页面。

- [ ] **0.3.1-01 `/inbox` 面板与未读状态**
  - 复用 v0.2.3 的 Widget 视觉组件：未读列表、已读/忽略/让 AI 分析、来源/时间/优先级 pill
- [ ] **0.3.1-02 会话提醒联动**
  - `session_start` 用 `ctx.ui.notify` 提示未读；`before_agent_start` 注入未读摘要（已有 v0.2.0 基础，接入 collector inbox）
  - 面板可见且会话活跃时轮询新 inbox（节流、超时/取消、`session_shutdown` 清理定时器）
- [ ] **0.3.1-03 面板内刷新与 collector 状态**
  - 显示 `observe.py` 最近运行/延迟/失败状态；刷新 inbox 不阻塞聊天
- [ ] **0.3.1-04 已读/忽略/稍后提醒**
  - 写回 inbox 状态；snooze 可选（详细推送策略在 v0.3.2）

**v0.3.1 验收**：关闭/打开工作台后 collector 产生的未读项在 `/inbox` 与 `/today` 正确显示；`session_start` 提醒、已读/忽略可用；不影响聊天。

---

## v0.3.2 — 事件解读与主动推送

目标：命中规则后做必要 AI 解读，并通过合适通道推送给用户，控制噪音与成本。

- [ ] **0.3.2-01 命中项 LLM 解读**
  - 仅对命中规则的 observation/event 调用 LLM：支持/削弱哪些 thesis、关键未知、下一步观察、置信度
  - 记录模型、prompt 版本、`analyzed_at`、token 成本；可缓存/跳过重复
  - 待确认：默认模型、单日 token 上限、是否人工触发
- [ ] **0.3.2-02 通知通道 `scripts/notify.py`**
  - 通道：inbox（写库）、Windows Toast、通用 Webhook（飞书/钉钉/企业微信）、可选 SMTP
  - 本地配置 `config/notify.toml`（不入库）；支持测试命令
  - 待确认：首批启用哪些通道
- [ ] **0.3.2-03 分级、日报与防打扰**
  - 优先级 `info / review / urgent`；仅 urgent 弹系统通知；15:35 每日跟踪摘要（3–5 条）
  - snooze/已读/静音时段/同项冷却；一天不重复轰炸
  - 待确认：urgent 判定规则、安静时段
- [ ] **0.3.2-04 推送内容可溯源**
  - 推送附 event/thesis ID + 原始来源链接；不推无来源结论

**v0.3.2 验收**：关闭工作台时 urgent 能通过系统/Webhook 到达；普通项只进 inbox；日报生成；同事件不重复；LLM 只处理命中项。

---

## v0.4.0 — 深度研究与事件研究

目标：AI 能自主研究历史事件/新问题，给出支持证据、反证、替代解释和图文报告。

- [ ] **0.4.0-01 `deep-research` skill / 工作流**
  - 拆子问题 → 查内部 context（event/thesis/evidence/run）→ 外部检索（pi-web-access/aktools/官方源）→ 强制反证与替代解释 → 证据快照（URL/时间/sha256）→ 图表/分析 → Markdown/docx/pptx 报告
  - 产物入库：event/evidence/run + 提议 thesis 更新（`pi-ask-user` 确认后写入）
  - 待确认：外部源优先级、报告模板、是否保存中间 prompt
- [ ] **0.4.0-02 `event-study` 历史事件研究**
  - 两阶段：先盲选历史相似事件（不揭示后续走势）→ 再评估事件窗口表现；定义基准/对照组/事件窗；避免前视
  - 例：美联储加息降息周期、供应扰动事件、黑色系冲击（数据源由用户 AKShare/公开源提供）
  - 待确认：事件匹配字段（品种/产业/政策/宏观）与相似度规则
- [ ] **0.4.0-03 动态产业链关联**
  - event → 产业链传导假设 → 受影响品种（如 JM → J/RB/HC/I）写入 `link` 表；记录未知/置信度
  - 允许 AI 调整传导路径，但保留旧版本与依据
  - 待确认：产业链初始分类来源（参考 FDT/旧 playbook）
- [ ] **0.4.0-04 报告输出**
  - Markdown + 图表；复用/扩展 `office-docx`、`office-pptx`；报告引用 evidence key/链接

**v0.4.0 验收**：给出“历史美联储加息降息影响”或“蒙古口岸事件”问题，系统产出证据快照、事件研究表、图表、报告和待确认 thesis/event 更新。

---

## v0.4.1 — 主题知识编译与产业链知识库

目标：把证据/研究/复盘编译为可复用主题知识（类 Karpathy LLM wiki），但以 SQLite 关系为真源。

- [ ] **0.4.1-01 `research/topics/` 主题页结构**
  - 内容：传导链、历史案例、监测指标、失效条件、开放问题、关联 thesis/event
  - 由数据库单向导出（避免双真源）；`index.md` + `log.md`
  - 待确认：主题命名与目录规范
- [ ] **0.4.1-02 `scripts/wiki.py`**
  - 编译/更新主题页；证据可追溯校验；冲突标注（Disputed/Outdated）；级联更新
  - 主题页可声明 monitors 供 `observe.py` 使用
- [ ] **0.4.1-03 产业链关系表与视图**
  - `link` 表增加 typed relations（event→asset、asset→asset、thesis→event、evidence→thesis 等）
  - SQLite 关系表 + 可选导出图视图；**不引入 Neo4j**
- [ ] **0.4.1-04 主题页初始资产**
  - 从用户已确认的 thesis/evidence/研究笔记生成初始主题页（不编造）
  - 待确认：首批主题清单

**v0.4.1 验收**：为主题页生成可追溯的关键事实链接与 monitors；下一次研究能召回并引用主题页。

---

## v0.5.0 — 领域数据扩展（series / events / 官方源）

- [ ] **0.5.0-01 数据湖 `series` 长表**
  - `data/series/<dataset>.parquet`（time、key、value、unit、source、fetched_at、hash）；manifest
  - 支持宏观、天气、持仓、产业指标；与行情 lake 统一查询入口
- [ ] **0.5.0-02 `events` 日历数据**
  - `data/events/`：FOMC、经济数据发布、交易所公告、天气事件；重要性/预期/前值/实际/来源
- [ ] **0.5.0-03 Provider 契约与官方源**
  - 按需接入 FRED、NOAA/NASA POWER、政府/交易所日历；超时/限流/回退；不设重型默认依赖
  - 待确认：首批数据源清单
- [ ] **0.5.0-04 与 observe/topic 联动**
  - 天气/宏观阈值进入 monitors；事件日历触发提醒；数据来源可追溯

**v0.5.0 验收**：能拉取并查询一条宏观/天气序列与一份事件日历，供主题页、规则与报告使用。

---

## v0.5.1 — 场景模板与持续跟踪（美联储 / 厄尔尼诺）

- [ ] **0.5.1-01 美联储利率周期模板**
  - 事件日历 + 利率/美元/黄金/股指/商品序列 + 历史事件研究 + 主题页 + 推送规则
- [ ] **0.5.1-02 厄尔尼诺与农产品模板**
  - 天气指标（ONI/SOI/降水） + 主产区/农产品价格 + 传导链主题页 + 周度 observe + 阈值触发 deep research
  - 待确认：首批跟踪品种与数据源授权
- [ ] **0.5.1-03 模板化初始化命令**
  - 一键初始化主题、数据需求、 monitors、报告模板；所有步骤可 review/回滚

**v0.5.1 验收**：两个场景均能初始化 → 持续跟踪 → 阈值提醒 → 生成报告。

---

## v0.6.0 — 跨会话知识融合

- [ ] **0.6.0-01 Context Builder v2**
  - 跨会话/跨主题/跨事件召回；FTS + typed links + 可选本地 embedding（仅在 FTS 不足时引入）
  - 输出结构化 Research Brief：继承/修订/推翻/新增 + 冲突 + 证据引用
- [ ] **0.6.0-02 历史相似事件与类比**
  - 基于事件特征/产业/宏观环境召回历史案例；显示相似点与差异；两阶段盲选结果不泄漏未来
- [ ] **0.6.0-03 主题页自动更新**
  - 新研究/复盘后更新主题页/关系（需确认或可追溯）；保留变更日志
- [ ] **0.6.0-04 可选图谱/语义视图**
  - 从 SQLite link 表导出关系图/语义检索作为只读加速层；不引入独立图数据库为必需依赖

**v0.6.0 验收**：新问题自动引用旧 thesis/outcome/event/topic，并明确输出继承/修订/推翻/新增；能发现跨主题关联。

---

## v0.6.1 — 校准反哺与资产指标

- [ ] **0.6.1-01 校准统计**
  - 按信心/品种/主题/事件类型分桶；预测命中率、校准曲线、最大不利偏移
- [ ] **0.6.1-02 复盘写回知识**
  - 复盘结论、失效条件、有效传导链写回 topic/playbook（人确认）
- [ ] **0.6.1-03 资产复用与 AI 价值指标**
  - 引用旧观点次数、主题页复用、AI vs 人工 vs 基础规则对比、错过/避免亏损统计
- [ ] **0.6.1-04 周期性报告**
  - 周/月复盘与资产健康报告（引用 evidence/outcome）

**v0.6.1 验收**：每次验证进入知识库并影响下一次判断；能衡量积累资产的质量与 AI 的实际贡献。

---

## v0.7.0 — 资产治理与发布

- [ ] schema 版本与升级迁移；数据/研究库备份恢复导出（Parquet+SQLite+Markdown+raw）
- [ ] 稳定 CLI/API 与插件接口（Provider/Notifier）
- [ ] 文档、英文 README、Windows 安装包与发布流程
- [ ] 权限/密钥/隐私边界与测试

## v1.0.0 — 稳定研究资产平台

- [ ] 记忆 → 观察 → 提醒 → 深度研究 → 实验/验证 → 复盘反哺 全闭环稳定
- [ ] 新用户按文档可完成“写入观点 → 跟踪 → 预测结算 → 复盘复用”
- [ ] 完整测试套件与可复现发布
