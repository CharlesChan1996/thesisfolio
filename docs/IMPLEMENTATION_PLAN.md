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
2. 每个功能点有编号（如 `0.1.3-03`），状态：`[ ] 待 review` → `[~] 已确认/进行中` → `[x] 已完成` → `[ ] 暂缓/不做（注明原因）`。
3. 你只需回复类似：“v0.1.3 的 01/02/05 做，03 改成只读挂载，04 暂缓”。
4. 未确认的条目不实现；确认后新增/修改代码必须带测试和验收记录。
5. 每个版本完成时更新 `CHANGELOG.md`、`docs/roadmap.md`、本文件状态。

## 当前基线：v0.1.2

已完成：数据湖 + `ensure` 工作流 + vn.py 回测 + pi/pi-web + 行情工具/面板 + AGENTS.md + 统一 thesisfolio 命名。

---

## v0.1.3 — 旧资产桥接与时间语义基础

目标：把旧 `QuantStudio` 工作区（D 盘）的真实资产接入 thesisfolio 标准层，建立**可追溯时间语义**；不复制 22GB 数据进仓库/安装包，不新增 UI。

- [ ] **0.1.3-01 旧资产清单与桥接配置**
  - 扫描旧资产：`research_desk/desk.sqlite`（新闻/轮询）、`results/qhrb/positions.csv`、`results/qhrb_people/{panel,events}.csv`、旧 PostgreSQL 行情、旧 `results/` 研究结果、旧四个 `qs-*` skills
  - 输出清单（路径、大小、记录数、时间范围、sha256）；不修改旧目录
  - 新增本地配置（不入库）：旧工作区路径、哪些资产导入/只读、`QS_DATA_DIR` 说明
  - 待确认：旧目录保留只读还是迁移副本；优先导入哪些资产
- [ ] **0.1.3-02 统一时间语义与 schema 字段**
  - 定义并测试：`occurred_at / published_at / first_seen_at / analyzed_at / decided_at / tradable_at / outcome_at`（Asia/Shanghai）
  - 所有 observation/event/decision 记录必须有 `source`、原始链接、`sha256`
  - 禁止使用未来数据；晚发现的消息必须保留发现延迟，回测用 `tradable_at` 而非 `published_at`
  - 验收：时间字段单元测试覆盖；前视数据查询被拒绝
- [ ] **0.1.3-03 新闻数据桥接（desk.sqlite）**
  - 导入旧新闻库（文档称 3,584 条、59 个来源）到统一研究库；保留原始字段、`first_seen`、polls、来源健康记录
  - 原始新闻与 event 分离；同文转载不重复计为独立证据
  - 待确认：导入方式（一次性导入 vs 只读挂载）与历史新闻保留范围
- [ ] **0.1.3-04 实盘大赛（qhrb/qhrb_people）数据桥接**
  - 导入 positions/panel/events 为可查询表或 Parquet dataset；保留原始 CSV 作为真源与哈希
  - 标注数据可见时间限制（缺少真实首发时间时不得当作可执行信号）
  - 待确认：保留哪些年份/字段；是否把 `qhrb_study.py`、`qhrb_people.py` 逻辑移植为研究模块
- [ ] **0.1.3-05 旧 PostgreSQL 行情桥接**
  - 只导出研究需要的时间区间/合约到 Parquet（或提供只读 adapter）；与现有 Parquet 数据做重叠校验
  - 不把 PostgreSQL 变成公共版本默认依赖；不复制 22GB 原始数据到仓库
  - 待确认：需要导出的合约/年份清单
- [ ] **0.1.3-06 证据快照规范**
  - `research/raw/` 保存新闻/公告/研报原文快照 + URL + 抓取时间 + sha256；相同内容哈希去重
  - 供后续 event/evidence/thesis/topic 引用；不把原文直接混入研究结论
  - 验收：任选一条旧新闻可追溯到原文快照与来源

**v0.1.3 验收**：在统一研究库中能查询旧新闻、qhrb 数据、选定行情区间及其时间字段；`git status` 不含数据/密钥；生成一份旧资产对账报告。

---

## v0.2.0 — 结构化研究记忆核心（SQLite-first）

目标：建立可长期积累的研究数据库（事件/观察/证据/假设/jobs），跨会话检索与沉淀闭环。
**存储决策**：结构化记录以 `data/research.db`（SQLite + FTS5）为唯一真源；Markdown 只做单向导出/阅读，不做第二写入口。

- [ ] **0.2.0-01 SQLite schema v1 与迁移**
  - 表：`observation`、`event`、`event_observation`（或 link）、`link`、`thesis`、`thesis_version`、`job`；预留 `run/decision/outcome` 表结构或迁移占位
  - FTS5 检索；schema 版本表；迁移脚本；备份/恢复基础
  - 待确认：表名/字段/枚举（event 状态、link 关系）
- [ ] **0.2.0-02 事件模型与新闻去重 v1**
  - 同一事件的多条转载归类到一个 event；event 状态：`rumor / reported / confirmed / implementing / revised / closed`
  - event 保留演变过程（版本/时间线），不覆盖历史判断
  - 规则去重（URL 规范 + 内容哈希 + 标题相似）；LLM 语义去重留到命中后再做
  - 验收：7 条转载新闻可归并为 1 个 event，保留全部 observation
- [ ] **0.2.0-03 观点（thesis）版本化**
  - 字段：id、标题、标的/主题、方向、置信度、期限、可证伪条件、反向条件、`next_review_at`、状态、父问题
  - 旧版本只追加不修改；导出 Markdown（单向）
  - 验收：修订一次生成新版本，旧版本可查
- [ ] **0.2.0-04 `scripts/research.py` CLI**
  - 子命令：`thesis_create / thesis_revise / thesis_list / thesis_show / event_show / context / ingest-session / due`
  - JSON 输出供 pi 扩展与脚本复用；不把业务逻辑写进 TypeScript
  - 待确认：CLI 字段格式、是否需要导入旧研究笔记
- [ ] **0.2.0-05 Context Builder v1**
  - 输入问题/标的/主题，返回精简 Research Brief：相关旧 thesis（含结果）、events/evidence、未决问题、冲突点、建议继承/修订/推翻/新增
  - 检索：FTS5 + 标签/标的/主题过滤 + link 关系；暂不上 embedding/图谱
  - 验收：第二次问相关问题时，agent 自动引用上次观点与证据，并明确标注来源与冲突
- [ ] **0.2.0-06 会话沉淀（ingest-session）**
  - 读取会话摘要 → 提取候选 event/evidence/thesis 版本/待研究问题 → `pi-ask-user` 确认 → 入库 + 引用原 session
  - 不把完整聊天记录复制进知识库
  - 待确认：会话结束自动提示 vs 用户说“沉淀一下”触发
- [ ] **0.2.0-07 pi `research` 扩展与 `/research` 面板**
  - 工具：`thesis_create/update`、`event_search`、`context_search`、`due` 等（薄封装 `research.py`）
  - 面板：活跃观点、待复查项、近期事件；`session_start` / `before_agent_start` 注入提醒与旧观点
  - 待确认：第一版是否需要面板，还是先用工具 + CLI

**v0.2.0 验收**：能完成“提出想法 → 存为 thesis → 下次相关提问自动带出旧 thesis/event/evidence → 沉淀会话生成新版本”的闭环。

---

## v0.2.1 — 研究实验与假设分支

目标：把“想法”拆成可检验问题，把实验 A–G 固定条件并可复现地记录。

- [ ] **0.2.1-01 假设拆分**
  - 一个 thesis 拆多个子问题/可检验命题（如 JM-001 的 5 个问题：底背离、抄底者退出、高/轻净值分歧、40 亿沉淀资金、商品周期）
  - 父子关系与各自状态、优先级
- [ ] **0.2.1-02 `run` 实验注册表**
  - 字段：实验 ID、父 thesis/问题、假设变体、固定评估规范（入场/离场/成本/样本/区间/数据 manifest）、状态、产物路径、结果摘要
  - `experiment_create / list / compare`；防止重复实验/重复试错
  - 与现有 `run_backtest.py`、`data_manifest` 衔接
- [ ] **0.2.1-03 实验模板 A–G（JM-001 作为首个样例）**
  - 固定 A–G 变体：单底背离、单人数分歧、组合、多头人数下降、拥挤+下降、加高净值、加利空不跌
  - 样本不足时明确报告不足，不编造结论；记录已尝试版本
  - 待确认：实验评估引擎放在 `run_backtest.py` 还是独立 `research_lab.py`
- [ ] **0.2.1-04 产业链/事件假设关联**
  - 允许 thesis 引用 event/产业链传导链/监测指标；为后续 `observe` 与 `wiki` 准备 link 类型
  - 待确认：link 关系枚举（支持/削弱/冲突/属于主题/触发复查/因果候选）

**v0.2.1 验收**：JM-001 可拆分 5 个子问题；A–G 实验用同一固定评估规范创建、比较、归档；重复运行有记录。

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
  - 从 `research_desk/channels.tsv` 启用少量稳定源：RSS + AKShare 快讯 + 交易所公告；第一批名单待 review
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
  - 例：美联储加息降息周期、蒙古口岸事件、黑色系供应冲击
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
  - 从旧 `research_desk/playbook.tsv`、产业研究笔记、已确认研究生成初始主题页（不编造）
  - 待确认：优先迁移哪些主题

**v0.4.1 验收**：为主题页生成可追溯的关键事实链接与 monitors；下一次研究能召回并引用主题页。

---

## v0.4.2 — 四个研报 Skill 接入统一研究库

目标：`qs-morning` / `qs-weekly` / `qs-spot` / `qs-index` 成为统一研究系统的输出形式，而不是孤立脚本。

- [ ] **0.4.2-01 路径与环境解耦**
  - 移除旧 `D:/.../QuantStudio` 绝对路径与硬编码 Python 路径；配置 `legacy_root`/端口/字体/浏览器路径
  - 保留旧 `research_desk/desk.py` 作为可选引擎或逐步移植核心；不复制 22GB 数据/全部旧脚本
  - 待确认：直接调用旧后端 vs 迁入 thesisfolio（建议先只读适配）
- [ ] **0.4.2-02 接入统一知识库**
  - 四类研报引用 `event/thesis/evidence/outcome`；研报中的数字/事实带 evidence key；报告归档入库可查
  - `qs-weekly` 的“观点迁移”直接读取上周 thesis 版本；`qs-morning` 读取隔夜 events
- [ ] **0.4.2-03 保留现有出稿/核验链**
  - 保留旧系统的来源校验、checks.jsonl、PDF/HTML 输出与证据键；不降低研究严谨度
- [ ] **0.4.2-04 许可与依赖核对**
  - 逐项核对旧项目和第三方 skill/数据源使用条款；不把受限数据打进公共仓库

**v0.4.2 验收**：在 thesisfolio 内能跑通四类研报各 1 期，输出关联到统一 DB 的事件/thesis/证据；无硬编码旧路径。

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
