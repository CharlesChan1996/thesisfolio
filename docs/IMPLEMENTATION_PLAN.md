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

## 当前基线：v0.2.0

v0.1.2：数据湖 + `ensure` 工作流 + vn.py 回测 + pi/pi-web + 行情工具/面板 + AGENTS.md + 统一 thesisfolio 命名。
v0.2.0（2026-12-23 ✅）：研究信息分类与索引核心（SQLite-first）— schema v1、事件/转载去重、观点/证据/预测版本化、Context Builder、会话沉淀、CLI、pi `research` 扩展、`/research` 面板、`research-memory` skill；31 tests passed。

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

## v0.2.1 — 研究实验与假设分支

目标：把“想法”拆成可检验问题，把实验 A–G 固定条件并可复现地记录。

- [ ] **0.2.1-01 假设拆分**
  - 一个 thesis 拆多个子问题/可检验命题（如 JM-001 的 5 个问题：底背离、抄底者退出、高/轻净值分歧、40 亿沉淀资金、商品周期）
  - 父子关系与各自状态、优先级
- [ ] **0.2.1-02 `run` 实验注册表**
  - 字段：实验 ID、父 thesis/问题、假设变体、固定评估规范（入场/离场/成本/样本/区间/数据 manifest）、状态、产物路径、结果摘要
  - `experiment_create / list / compare`；防止重复实验/重复试错
  - 与现有 `run_backtest.py`、`data_manifest` 衔接
- [ ] **0.2.1-03 实验模板 A–G（以用户自录入的假说为例）**
  - 示例：焦煤底部反转假说拆分为 A–G 变体（单底背离、单人数分歧、组合、多头人数下降、拥挤+下降、加高净值、加利空不跌）；数据由用户自行用 AKShare/本地数据提供
  - 样本不足时明确报告不足，不编造结论；记录已尝试版本
  - 待确认：实验评估引擎放在 `run_backtest.py` 还是独立 `research_lab.py`
- [ ] **0.2.1-04 产业链/事件假设关联**
  - 允许 thesis 引用 event/产业链传导链/监测指标；为后续 `observe` 与 `wiki` 准备 link 类型
  - 待确认：link 关系枚举（支持/削弱/冲突/属于主题/触发复查/因果候选）

**v0.2.1 验收**：示例假说可拆分子问题；A–G 实验用同一固定评估规范创建、比较、归档；重复运行有记录。

---

## v0.2.2 — 判断验证、四类决策与校准

目标：用未来数据检验判断，并量化“人 vs AI”的真实价值。

- [ ] **0.2.2-01 预测与到期结算**
  - `prediction`（标的、基准时点/价格、方向、目标区间、到期日、结算口径）→ `outcome`
  - `verify.py` 只读预测时点之后数据；拒绝前视；保存数据 manifest/fingerprint
  - 验收：合成预测到期自动结算，结果可复现
- [ ] **0.2.2-02 四类决策记录**
  - `decision`：`base_rule`（基础规则）、`user_initial`（我的初判）、`ai_independent`（AI 独立判断）、`user_final`（我的终判）
  - 记录 AI 独立判断必须在展示用户意见之前保存；支持放弃的机会继续跟踪
  - 待确认：交互采集方式（对话/面板/CLI）与隐私边界
- [ ] **0.2.2-03 影子跟踪与对照组**
  - 放弃/未成交机会继续模拟跟踪；统一成交规则；可选随机对照组（仅人工复查）
  - 记录“AI 帮避免的亏损 / 让错过的盈利 / 是否强化偏见”
  - 待确认：对照组比例与选择方式；三万元账户约束是否作为独立模块
- [ ] **0.2.2-04 校准统计与复盘**
  - 命中率、按信心/品种/主题分桶校准；AI vs 人工 vs 基础规则对比
  - 周/月复盘 Markdown；复盘结论暂存待写回 topic（v0.6.1 完整反哺）
  - 待确认：指标口径与样本最小告警

**v0.2.2 验收**：一条机会保存四类决策 → 到期/放弃后仍有 outcome → 生成个人与 AI 的对比复盘。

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

## v0.3.1 — 三页工作台与工作台内提醒

目标：实现“今日 / 研究 / 复盘”三页 + inbox + 对话入口，先复用 pi-web，不新建独立 SPA。

- [ ] **0.3.1-01 `/today` 今日**
  - 列出今天值得重新考虑的事项：事件 + 受影响 thesis + 支持/反证 + 下一步观察
  - 数据来自 `research.db` JSON 接口（薄封装）
  - 待确认：信息密度/卡片结构；是否显示账户约束提示（三万元模拟）
- [ ] **0.3.1-02 `/research` 研究**
  - 长期 thesis、版本、子问题、证据/反证、实验（A–G）、状态
  - 可跳转事件/证据/实验详情
- [ ] **0.3.1-03 `/review` 复盘**
  - 四类决策对比、命中/未命中、AI 价值统计、周/月复盘列表
- [ ] **0.3.1-04 `/inbox` 与提醒**
  - 未读列表、已读/忽略/让 AI 分析；`session_start` notify；`before_agent_start` 注入未读摘要；会话打开时轮询（`session_shutdown` 清理）
  - 待确认：哪些操作直接可点，哪些交给 AI 对话
- [ ] **0.3.1-05 入口整合**
  - 保留现有 chat；三页通过 pi-web web card/panel 或命令访问；不 fork pi-web
  - 待确认：如面板无法承载复杂交互，是否允许一个轻量只读 FastAPI 页面（默认不做）

**v0.3.1 验收**：打开工作台即可看到今日事项、研究列表、复盘和 inbox 未读，并能进入对应 thesis/event。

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
