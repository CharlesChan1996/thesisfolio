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

## 当前基线：v0.3.0

- v0.1.2：数据湖 + `ensure` 工作流 + vn.py 回测 + pi/pi-web + 行情工具/面板 + AGENTS.md + 统一 thesisfolio 命名。
- v0.2.0（✅）：研究信息分类与索引核心（SQLite-first）— schema v1、事件/转载去重、观点/证据/预测版本化、Context Builder、会话沉淀、CLI、pi `research` 扩展、`/research` 面板、`research-memory` skill。
- v0.2.1/v0.2.2（2026-12-23 ✅）：轻结构实验/run 记录、自由 link/父子视图、可编辑 `research-method` skill；确定性 `verify.py` 无前视结算、自由决策记录、可选 opportunity、原始统计、可编辑 `research-review` skill、schema v2 迁移。
- v0.2.3/v0.3.0（2026-12-23 ✅）：skill 自由度检查、数据源可配置降级与实际 source 落库；`record(kind,payload)` / `query(text,filters)` 通用原语、monitor 订阅入口、旧 CLI/扩展兼容；45 tests passed。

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

## v0.2.3 — 基础加固：Skill 自由度检查与数据源降级

目标：不新增用户功能，先把已有 skill 和数据获取按可维护、可追溯的方式过一遍。设计依据：确定性计算保持低自由度代码；开放式判断用可编辑 skill/提示；数据源失败要可观测、可追溯。

- [x] **0.2.3-01 三个现有 skill 的自由度检查（轻量 checklist）**
  - 检查 `research-memory` / `research-method` / `research-review`：description/触发词是否清晰；正文是否在讲模型已知道的常识（PDF/SQLite 等）；遇到多种可选做法时是否给出默认选择 + 逃生舱，而不是罗列多个选项让模型纠结；是否把研究流程写死。
  - 正文过长（如超过约 500 行）时拆分引用文件，引用层级不超过一级；**行数只作 lint 提示，不作为硬性质量指标**。
  - 待确认：直接改完在 CHANGELOG 说明，还是每个 skill 写修改前后对比。
  - 验收：三个 skill 通过 checklist；抽查 3 个真实研究场景，模型不再因选项过多反复确认。
- [x] **0.2.3-02 行情数据源可配置降级链**
  - 把当前硬编码的回退改为显式可配置降级顺序（按市场类型配置；只启用实际可用源，例如东财主源 → 新浪回退等，不凭空假设未验证源）。
  - 单源连续失败自动切下一个；每次下载在 `data_manifest` 记录**实际命中的数据源**、时间、复权口径；降级源数据必须通过 OHLC/时间/复权校验，不能静默污染历史。
  - 待确认：各市场首批源顺序与失败阈值（超时/连续错误次数）。
  - 验收：模拟主源超时，`data_import.py` 自动切换下一源完成下载，结果/overview/manifest 可查到实际 source；非法/口径不一致的数据被拒绝或明确标记。

**v0.2.3 验收（2026-12-23 ✅）**：三个 skill 过完自由度检查（20–39 行，触发词/默认选择/逃生舱/可编辑提示；research-memory 补充默认优先 `research_record`/`research_query`）；行情抓取按 `config/data_sources.toml` 可配置降级，实际 source 写入 Parquet/overview/manifest，非法/口径不一致数据校验拒绝。

实现：`config/data_sources.toml`、`thesisfolio/datacatalog.py`（`load_source_order`/provider chain/source 标记）、`scripts/data_import.py`（实际 source 落库）；测试 `tests/test_datacatalog.py`、`tests/test_data_import.py`。

---

## v0.3.0 — 通用原语工具层

目标：把分散的专用写入/检索工具收敛为少数通用原语，组合方式交给模型；不再新增“意图化”专用工具，避免把判断焊死在工具参数里。

- [x] **0.3.0-01 `record(kind, payload)` 统一写入入口**
  - 将 observation/event/thesis/evidence/decision/run/outcome/link/prediction 等写入收敛为 `record(kind, payload)`；**每种 kind 保留内部 schema 校验/必填约束**（通用对外接口 + 严格内部校验，避免模型写错字段静默丢数据）。
  - 旧 `research.py` 原子命令保留为 CLI 兼容层，不破坏现有脚本和测试。
  - 验收：模型通过一个 `record` 工具完成之前需 6+ 专用写入命令的操作；旧 CLI 命令继续可用且结果一致；非法 payload 返回明确错误。
- [x] **0.3.0-02 `query(text, filters)` 统一检索入口**
  - 收敛 `search`/`context` 为 `query(text, filters)`；支持 kind/标的/主题/时间/状态过滤；FTS5 为主，暂不引入 embedding；`query` 可返回结构化结果或带 guidance 的 Research Brief（由参数决定，不新增独立工具）。
  - 验收：同一次检索需求，`query` 返回结果与旧 `search`+`context` 组合等价，旧命令仍兼容。
- [x] **0.3.0-03 `market` / `web` / `exec` 归类确认（不新建）**
  - `market` = `quant_api.py`/本地数据湖（已有）；`web` = pi-web-access / aktools MCP（已有）；`exec` = pi bash + `run_backtest.py` / `verify.py`（已有）。本条只做工具目录归类与 skill 说明，不写新代码。
- [x] **0.3.0-04（不做）专用 `get_fundamental` / `explore_chain` / `find_similar_events` / `subscribe`**
  - 不单独实现这些工具；用 `query` + `record` + `web` + `market` 组合，模型自行决定查几轮、怎么串联。
  - **补充**：v0.5.0 候选筛选层仍需要订阅信息，提供极简方式：`record(kind="monitor", payload={...})`（写入 `job` 或 monitor 记录）或本地配置；不引入复杂订阅协议。
- [x] **0.3.0-05 原语层与 pi 扩展对齐**
  - pi 扩展新增 `research_record` / `research_query` 薄封装（调用 CLI JSON），旧工具保留兼容；skill 文档给出五原语使用示例。
  - 验收：模型只用 `record` / `query` / `market` / `web` / `exec` 完成“记录观点 → 检索历史 → 回测验证 → 写入结论”闭环，并可通过 `record(kind="monitor")` 登记未来关注项。

**v0.3.0 验收（2026-12-23 ✅）**：`record(kind,payload)` 覆盖全部 kind 并做内部校验；`query(text,filters)` 与旧 `search`+`context` 等价并支持过滤/`--brief`；`record(kind="monitor")` 写入 job 表；pi 扩展新增 `research_record`/`research_query`，旧工具/CLI 兼容；45 tests passed。

实现：`thesisfolio/research_store.py`（`record`/`query`/`add_monitor`/`list_monitors`）、`scripts/research.py`（`record`/`query`）、`pi/thesisfolio/extensions/research.ts`；测试 `tests/test_research_v03.py`。

---

## v0.4.0 — 一页式工作台 UI（先复用 pi-web claim-ui）

目标：做一个简洁的“一页式工作台”：顶部行情 glance + 中间统一时间线流 + 输入框触发记录/分析。**先基于现有 pi-web `claim-ui` panel 实现，MCP Apps 只做兼容性评估，不把协议切换作为交付前提；不 fork pi-web、不新建第二套 SPA。**

- [ ] **0.4.0-01 MCP Apps 兼容性评估（spike，不阻塞）**
  - 评估 pi-web 当前 `pi-web/v1/claim-ui`（`panel`/`float`、无网络 sandbox iframe）与 MCP Apps 标准（`ui://` 资源、fullscreen/carousel/card-list display modes、host 主题变量）的差距。
  - 产出迁移成本/收益对比与需改文件清单；**默认继续使用 claim-ui**，只有确认 pi-web 宿主支持或明确愿意改宿主时才迁移。
  - 验收：一份评估结论；不影响 0.4.0-02~05 用 claim-ui 交付。
- [ ] **0.4.0-02 一页式工作台（panel）**
  - 不做五个写死的固定组件；用一个 panel 内的统一布局：
    - 顶部 **行情 glance**：紧凑行情 chips/表（自选 + 活跃 thesis symbol；最新价、涨跌幅红涨绿跌、sparkline、刷新时间）
    - 中部 **统一时间线**：query 结果流（observation / event / thesis / prediction / outcome / decision，按时间倒序，类型 pill、来源、可点击分析）
    - 底部 **输入框**：直接输入文字触发 `record`（按前缀/自然语言）或发送给 AI 对话；`/` 聚焦
  - 320px 窄面板响应式；主题 CSS 变量；刷新/轮询不阻塞聊天；数据缺失显示 `-`。
  - 验收：打开 panel 即看到行情 glance + 最近时间线；输入框可触发记录/分析；刷新不阻塞；无横向溢出。
- [ ] **0.4.0-03 K 线图（先 panel 内展开，fullscreen 视宿主能力）**
  - 点击行情 chip/标的 → panel 内展开 K 线图（蜡烛/成交量/MA 等基础叠加、缩放拖拽）；若宿主支持 MCP Apps/全屏，再适配 fullscreen；不独立设计绘图协议。
  - 验收：panel 内可打开/关闭 K 线图，退出后对话回到原上下文；不依赖未确认的协议。
- [ ] **0.4.0-04 自选行情横向/分屏卡片**
  - 自选超过 8 项时支持分屏/横向滚动（carousel 模式），每屏 3–8 项、每卡最多 1 个 CTA；不出现横向溢出。
- [ ] **0.4.0-05 新闻/研究动态流（卡片列表）**
  - 与时间线共享 query 数据，适配窄面板的横向/纵向卡片；支持类型筛选、搜索/排序；新增 observation 后能刷新追加，点击卡片触发 AI 分析。
- [ ] **0.4.0-06 统一 UI 数据接口 `scripts/ui_data.py`**
  - `workbench` / `watchlist` / `timeline` 等单次 JSON；复用 `quant_api.py` 报价缓存、本地数据湖 sparkline、`research.query`；evaluate 面板轮询 15–30s（行情）/60s（研究），仅面板可见时运行，`session_shutdown` 清理。
  - 验收：单次请求不拖慢聊天；错误/stale 有提示；缺失不编造。

**v0.4.0 验收**：打开工作台看到行情 glance + 统一时间线 + 输入框；点击标的可在 panel 内看 K 线；自选超 8 项可分屏且无溢出；新增 observation 能刷新到动态流；不引入第二套私有 UI 协议（除非 0.4.0-01 评估确认迁移）；不 fork pi-web。

---

## 【验证检查点】（流程节点，v0.4.0 完成后、v0.5.0 启动前）

用 v0.2.3–v0.4.0 的成果真实使用**至少一个完整季度**，靠 `stats` / `verify.py` 看真实命中率与校准信号；**不满足初步证据不进入 v0.5.0**：

- 至少积累一批已结算预测（建议 ≥20 条，跨至少 3 个品种/主题；具体阈值可 review 确认）
- 按信心/品种/主题的校准结果被实际查看并用于复盘，而不是只看收益
- 用户有定期使用（例如每周）复盘/时间线的真实记录

未满足时允许修 bug、补 UI/数据质量，不启动 v0.5.0 的新子系统。

---

## v0.5.0 — 持续追踪（规则筛选候选 + 模型判断两层）

目标：持续追踪俄乌局势影响原油、厄尔尼诺影响农产品这类演化事件；不建纯规则引擎，也不是零约束纯模型判断。

- [ ] **0.5.0-01 候选筛选层（代码，低自由度）**
  - 定时抓取 `research_desk/channels.tsv` 公开源；URL/内容哈希去重；冷却时间、安静时段；基础阈值穿越（价格/指标）判断——只做机械筛选，不做相关性判断。
  - 支持从 v0.3.0 的 `record(kind="monitor")`/job 配置读取关注标的/主题/阈值；**补一个极简 `series/events` 数据入口**（按需写入宏观/天气/库存/事件时间序列，不做完整 Provider 协议）以支持非新闻指标跟踪。
  - 验收：同一事件多条转载只生成一条候选；冷却期内不重复；价格/指标阈值可触发候选。
- [ ] **0.5.0-02 判断层（模型，高自由度，定时唤醒新会话）**
  - 定时唤醒研究 agent，**每次开新会话**；输入 = 候选 + 从 `research.db` 通过 `query` 召回的相关历史上下文（历史 event/thesis/evidence/decision）；模型判断候选与哪些 thesis/event 相关、是否更新、是否留言；结果写回 `research.db`，不依赖会话记忆衔接。
  - 验收：模拟跨多日演化事件（如蒙古口岸事件），多次独立唤醒能正确追加同一 event 时间线，而不是各自新建。
- [ ] **0.5.0-03 收件箱（不做多通道推送）**
  - 判断层产出写入收件箱/未读；**下次打开工作台可见，并用 `session_start` 提醒、`before_agent_start` 注入未读摘要**；带来源可溯源。
  - 不做 Windows Toast/飞书/钉钉/微信/SMTP 多通道推送。
  - 验收：关闭工作台后候选筛选仍运行；打开工作台能看到收件箱留言及来源；不重复打扰。
- [ ] **0.5.0-04（取消）场景模板**
  - 不再做“美联储利率周期模板/厄尔尼诺模板”等固定场景；用通用候选筛选 + 模型判断机制，由模型自行决定一个场景要跟踪什么。

**v0.5.0 验收**：关闭工作台后候选筛选仍运行；新相关事件只生成一条去重候选；判断层产出可追溯到候选来源与采用的历史上下文；收件箱可见且有 session_start 提醒；不做多通道推送、不做场景模板。

---

## v0.6.0 — 深度研究与主题沉淀

目标：把研究方法写成原则而不是固定流程；主题知识作为判断层自然产出，不建独立编译系统。

- [ ] **0.6.0-01 深度研究原则性 skill**
  - 不写死五步流程；写成原则/提示：始终寻找反证和替代解释；结论可追溯来源与时间戳；不确定就明说不确定；历史案例对照先选案例再看后续走势；具体拆题、查几轮、产出格式不写死。
  - 验收：给定新问题（如“俄乌局势对甲醇价格的影响”），模型能自主规划研究步骤并产出带来源的研究笔记，不依赖固定模板。
- [ ] **0.6.0-02 主题小结并入判断层**
  - 不建独立 `wiki.py` 编译/校验/级联更新系统；在判断/研究流程里加一条提示：“如果这次研究更新了某主题结论，顺手更新它的 summary”，保留触发它的 thesis/event 引用与时间。
  - 验收：完成一次研究后能看到对应主题 summary 的增量更新，并可追溯到触发它的 thesis/event。
- [ ] **0.6.0-03（并入 0.6.0-02）跨会话知识融合**
  - 不单独立项 Context Builder v2；本质是 `query` 调用得更聪明，模型自己决定召回多少历史上下文；FTS5 不够用前不引入 embedding。
- [ ] **0.6.0-04 证据可追溯保护**
  - 研究/主题更新引用 evidence/raw 快照与 URL/时间；不允许脱离来源的“事实”进入主题 summary。

**v0.6.0 验收**：深度研究任务无需固定模板即可产出带来源的报告；主题页随研究自然更新且可追溯；无独立编译/版本冲突检测系统。

---

## v0.7.0（贯穿式，非终点交付）— 校准反哺

目标：命中率/校准统计不是路线图末尾的一次性交付，而是从验证检查点起持续运行的日常动作。

- [ ] **0.7.0-01 按信心/品种/主题分组的校准统计**
  - 复用已有 `stats` / `experiment_stats`，不新建统计体系。
- [ ] **0.7.0-02 复盘结论写回 topic（人确认）**
  - 复盘发现的失效条件、有效传导链，经用户确认后写回对应主题 summary。
- **v0.7.0 验收**：没有“完成时间”，是持续运行的习惯；每次预测结算后都应被检查一次。

---

## 已取消/合并/延后的原版本

| 原版本 | 处理方式 | 原因 |
|---|---|---|
| v0.2.3（原“pi-web 工作台 UI 与行情 Widgets”） | 内容重写并移到本版 v0.4.0 | 先做基础加固；UI 先用 pi-web claim-ui 一页式工作台，不硬绑 MCP Apps |
| v0.3.0–v0.3.2（常驻 collector + 规则引擎 + 多通道推送） | 合并为 v0.5.0 并收窄 | 规则只做候选筛选；多通道推送砍到收件箱 |
| v0.4.0–v0.4.1（深度研究 skills + 主题知识编译器） | 合并为 v0.6.0 | 五步固定流程改原则；`wiki.py` 独立系统并入判断层 |
| v0.5.0–v0.5.1（领域数据 Provider + 场景模板） | 场景模板取消；领域数据保留极简 series/events 按需入口 | 场景模板违反“不固化”；不建重型 Provider 框架但需支持非新闻指标 |
| v0.6.0（跨会话知识融合 Context Builder v2） | 并入 v0.6.0-03 | 本质是 `query` 用得更聪明 |
| v0.6.1（校准反哺与资产指标） | 提前并持续化为 v0.7.0 | 不应等到路线图末尾才检验核心假设 |
| v0.7.0（资产治理与发布） | 暂不规划 | 前面的赌注验证有效之后再谈包装发布 |
| v1.0.0（稳定研究资产平台） | 暂不规划 | 同上 |
