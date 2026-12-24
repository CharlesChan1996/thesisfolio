# Roadmap

目标：把 thesisfolio 从“AI 辅助投研执行台”升级为“可积累、可验证、可主动跟踪、可跨会话融合的研究资产工作台”。

**功能点级执行主文档**：[`docs/IMPLEMENTATION_PLAN.md`](IMPLEMENTATION_PLAN.md)（逐条 review / 确认后推进）。本文件只保留版本主题与验收摘要。

| 版本 | 主题 | 核心交付 | 验收标准 |
|---|---|---|---|
| **v0.1.2**（当前基线） | 可复现的研究执行台 | 数据正确性与复现性补丁；Parquet 数据湖；`ensure` 数据工作流；vn.py 回测；pi/pi-web 工作台；行情工具与面板；统一 thesisfolio 命名 | 导入 1m 数据 → 双均线回测可跑通；缺数据回测前报错并可自动补齐 |
| **v0.2.0** ✅ | 研究信息分类与索引核心（SQLite-first） | `data/research.db` schema v1（observation/event/evidence/thesis+version/run/prediction/outcome/decision/job/link）、FTS5、schema 迁移与备份基础；证据快照 `research/raw/`（URL/fetched_at/sha256）；时间字段 `occurred_at/published_at/first_seen_at/analyzed_at/decided_at/tradable_at/outcome_at`；事件模型与转载去重；`scripts/research.py`（ingest/classify/search/thesis_create/revise/list/show/event_show/context/ingest-session/due）；Context Builder v1；会话沉淀；pi `research` 扩展与 `/research` 面板；Markdown 单向导出 | 用户用 AKShare 取数并录入信息后可按分类入库与检索；第二次问相关问题自动引用旧 thesis/event/evidence，明确继承/修订/推翻/新增；7 条转载归并为 1 个 event；旧版本只追加 |
| **v0.2.1** ✅ | 研究实验与假设分支（轻结构、模型自主） | 可选父子 thesis；`run` 审计记录（模型自主决定 `spec_json`，自动捕获数据 manifest/结果/命令）；`experiment_create/update/list/show/compare`；`run_backtest.py` 可选记录实验；可编辑 `research-method` skill（提示而非硬编码流程）；自由 typed link；失败/负结果可查，可选统计辅助（非强制门禁） | 模型可自主决定拆题与实验设计并记录可复现实验；可检索/比较历史尝试；无强制 A–G 模板、固定字段或固定步骤；改 skill/prompt 不改代码即可改变研究方式 |
| **v0.2.2** ✅ | 判断验证、决策记录与校准（轻结构） | `prediction`/`outcome`；`scripts/verify.py` 只用预测时点之后数据确定性结算（硬约束）；决策记录自由角色/任意条数（不强制四类）；可选 opportunity/影子跟踪；原始统计工具；可编辑 `research-review` skill 由模型按需生成复盘；结果接入 context | 预测可无前视结算、结果可复现；决策可自由记录；模型能读取 outcome/统计并自主生成复盘；不强制固定角色、顺序或报告模板 |
| **v0.2.3** | pi-web 工作台 UI 与行情 Widgets | 统一 `scripts/ui_data.py`（today/watchlist/research/review 单次 JSON）；`/today` PanelHeader + MarketStrip（chips/红涨绿跌/sparkline/数字动效）+ WatchTable + TodayAgenda + ResearchSearch（cmdk 模式）；`/review` ReviewMiniStats + MiniCalendar；pi-web 主题变量/320px 响应式/无网络 sandbox 纯 TS+CSS；不 fork pi-web | 打开 `/today` 10 秒内看到重点行情/更新时间/到期事件；点击 chip/行可让 AI 分析；刷新不阻塞聊天；不引入第二套 SPA |
| **v0.3.0** | 主动监听引擎（常驻 collector，不含 LLM） | `scripts/observe.py --daemon/--once` 轻量 Python 常驻采集（快讯 2–5 分钟、产业 15–60 分钟、公告按习惯、收盘任务）；源健康监测；规则引擎（关键词/标的/阈值/事件/指标）；`job` 调度与重试；写 `research/inbox/` 与 observations；去重/冷却/安静时段；休眠恢复补采并记录延迟；事件演化 | 关闭工作台后 collector 照常运行；新事件只生成 1 条去重 inbox；休眠恢复补采并显示延迟；无 LLM 全量调用 |
| **v0.3.1** | 工作台内提醒与 Inbox 集成 | 承接 v0.2.3 的 UI：`/inbox` 未读列表/已读/忽略/让 AI 分析；collector inbox 接入 `session_start` 提醒与 `before_agent_start` 注入；面板轮询/节流/清理；显示 collector 状态与延迟 | collector 产生的未读项在 `/inbox` 与 `/today` 正确显示；session_start 提醒、已读/忽略可用；不影响聊天 |
| **v0.3.2** | 事件解读与主动推送 | 仅对命中规则项调用 LLM 生成影响解读（记录模型/prompt 版本/token 成本/`analyzed_at`）；`scripts/notify.py`：inbox、Windows Toast、通用 Webhook（飞书/钉钉/企业微信）、可选 SMTP；优先级 `info/review/urgent`，仅 urgent 弹系统通知；15:35 每日跟踪摘要；snooze/已读/静音/冷却；本地 `config/notify.toml` | 工作台关闭时 urgent 能送达；普通项只进 inbox；日报生成；同事件不重复；LLM 只处理命中项 |
| **v0.4.0** | 深度研究与事件研究 | `deep-research` / `event-study` skills：查内部 context → 外部检索（pi-web-access/aktools/官方源）→ 支持/反证/替代解释 → 证据快照 → 图表与 Markdown/docx/pptx 报告；两阶段盲选历史事件（先选案例再揭示后续走势）；动态产业链传导路径（event→asset，保留版本/置信度）；`pi-ask-user` 确认后入库 | “美联储历次加息降息影响”或“蒙古口岸事件”可产出证据快照、事件研究表、图表、报告和待确认 event/thesis 更新；无前视 |
| **v0.4.1** | 主题知识编译与产业链知识库 | SQLite 结构化真源 + `research/topics/` 单向导出主题页（传导链/历史案例/监测指标/失效条件/开放问题）；`scripts/wiki.py` 编译/校验/冲突标注/级联更新；typed links 关系表与可选图视图（不引入 Neo4j）；主题页声明 monitors；初始主题来自旧 playbook/产业笔记 | 主题页关键事实可追溯到 evidence/raw；下一次研究能召回并引用；主题页 monitors 驱动 observe |
| **v0.5.0** | 领域数据扩展（series / events / 官方源） | 数据湖新增 `data/series/`（宏观/天气/持仓/产业指标长表）与 `data/events/`（FOMC/数据发布/天气事件/公告），统一 `source/fetched_at/hash` 与 manifest；Provider 契约；按需接 FRED、NOAA/NASA POWER、政府/交易所日历；进入 observe/topic 规则 | 能拉取查询一条宏观/天气序列与一份事件日历；来源可追溯；被主题页/规则使用 |
| **v0.5.1** | 场景模板与持续跟踪 | 场景配方：美联储利率周期、厄尔尼诺与农产品；包含主题页模板、数据需求、监测规则、报告模板、初始化命令；`observe.py` 持续跟踪天气/价格，阈值触发提醒或 deep research | 两个场景均可主题初始化 → 持续跟踪 → 阈值提醒 → 报告 |
| **v0.6.0** | 跨会话知识融合 | Context Builder v2：跨会话/跨主题/跨事件召回旧观点、结果、主题页、历史事件；结构化 Research Brief（继承/修订/推翻/新增 + 冲突 + 证据）；历史相似事件/类比；主题页自动更新（可追溯/确认）；可选本地 embedding 与 SQLite 关系图（FTS 不足时）；不引入独立图数据库为必需 | 新问题自动引用旧资产并说明继承/修订/推翻/新增；能发现跨主题关联与冲突 |
| **v0.6.1** | 校准反哺与资产指标 | 校准统计按信心/品种/主题/事件类型；复盘结论/失效条件/有效传导链写回 topic/playbook（人确认）；资产复用指标（引用次数/命中率/主题更新）；AI vs 人工 vs 基础规则价值统计；周/月资产健康报告 | 每次验证进入知识库并影响下一次判断；可衡量资产质量与 AI 实际贡献 |
| **v0.7.0** | 资产治理与发布 | schema 版本/升级迁移；数据+研究库备份恢复导出（Parquet+SQLite+Markdown+raw）；稳定 CLI/API 与 Provider/Notifier 插件接口；文档、英文 README、Windows 安装包与发布流程；权限/密钥/隐私测试 | 换机器可完整恢复 `data + research` 资产；升级不丢历史；插件可扩展 |
| **v1.0.0** | 稳定研究资产平台 | 记忆 → 观察 → 提醒 → 深度研究 → 实验/验证 → 复盘反哺 全闭环稳定；完整测试与可复现发布 | 新用户按文档完成“写入观点 → 跟踪 → 预测结算 → 复盘复用”完整闭环 |

## 关键依赖

```text
v0.2.0 研究信息分类/索引核心（SQLite + FTS5 + 事件/观点/证据/预测）
   ├── v0.2.1 研究实验/假设分支
   ├── v0.2.2 判断验证/决策记录/校准
   ├── v0.2.3 工作台 UI/Widgets → v0.3.1 Inbox/提醒
   ├── v0.3.0 主动采集/监听 → v0.3.2 解读/推送
   ├── v0.4.0 深度研究/事件研究 → v0.4.1 主题知识编译
   └── v0.6.0 知识融合 → v0.6.1 校准反哺 → v0.7.0 治理/发布 → v1.0.0
v0.5.0 领域数据（series/events） → v0.5.1 场景模板
```

## 设计原则

- 会话不是资产：原始 pi session 保留作溯源，沉淀的是 event/evidence/thesis/run/decision/outcome 与主题知识。
- 数据获取统一走 AKShare / 公开源 + 现有 `data_import.py ensure`；行情 Parquet 数据湖；结构化研究记忆用 SQLite `research.db`；Markdown 仅单向导出，避免双真源。
- 旧判断不删除：只追加版本；验证只使用预测时点之后的数据；所有时间字段保留来源与时区。
- 规则先行：采集/去重/阈值/到期/回测/时间校验用确定性代码；LLM 只在命中后按需解读/研究，不做常驻 LLM 或自动下单。
- 复用 pi-web：三页先用 web card/panel 验证，不另做第二套 SPA；旧本地原型（cloud-research-workbench 等）不产品化。
- **流程留给模型，约束留给系统**：数据时间、证据溯源、版本不可覆盖、验证无前视由代码强制；研究流程/角色/模板放在可编辑 skill/prompt，不硬编码成固定状态机或强制模板。
- 保持简洁：不预先引入 Neo4j、向量数据库、多 Agent 编排、实盘交易、多用户 SaaS。
