# Roadmap

目标：把 thesisfolio 从“AI 辅助投研执行台”升级为“可积累、可验证、可主动跟踪、可跨会话融合的研究资产工作台”。

版本号从当前基线 **v0.1.2** 之后重新编排，全部使用明确版本号，不使用 `.x` 占位。每个版本都必须有一个可验收的最小闭环。

| 版本 | 主题 | 核心交付 | 验收标准 |
|---|---|---|---|
| **v0.1.2**（当前基线） | 可复现的研究执行台 | 数据正确性与复现性补丁；Parquet 数据湖；`ensure` 数据工作流；vn.py 回测；pi/pi-web 工作台；行情工具与面板；统一 thesisfolio 命名 | 导入 1m 数据 → 双均线回测可跑通；缺数据回测前报错并可自动补齐 |
| **v0.2.0** | 研究记忆核心（跨会话起点） | `research/` Markdown 真源：观点（版本化、可证伪条件、置信度、期限、`next_review_at`）、证据、预测、结果、主题页、会话摘要；`data/research.db` SQLite FTS5 索引；`scripts/research.py`（`create / revise / list / show / context / ingest-session / due`）；`research-memory` skill；pi `research` 扩展（`thesis_create/update`、`evidence_add`、`prediction_add`、`context_search`）；`/research` 面板；`session_start` / `before_agent_start` 注入旧观点与到期项 | 第二次提出相关问题时，agent 自动引用上次观点、证据、结果，并明确区分继承/修订/推翻/新增；同一条观点只追加版本、不覆盖旧版本 |
| **v0.2.1** | 判断验证最小闭环 | `scripts/verify.py`：到期预测按数据湖行情结算，强制只使用预测时点之后的数据；写 `outcome`；命中率、按信心/品种/主题的校准统计；周/月复盘 Markdown；`/research` 显示待结算与近期结果 | 一条观点 → 一个预测 → 到期自动结算 → 生成复盘；前视数据被拒绝；校准结果可追溯 |
| **v0.3.0** | 主动观察引擎 | `scripts/observe.py --once/--dry-run`：更新数据湖；扫描到期日、价格阈值、事件日期、关键词和主题指标；规则命中写入 `research/inbox/`（Markdown + JSON）和 `research/observations/`；URL/内容哈希去重、规则冷却、安静时段字段；单实例锁与运行日志 | 手动运行 `observe.py --once` 能产出去重后的 inbox 项；同一事件不会重复刷屏 |
| **v0.3.1** | 调度与工作台内提醒 | 注册 Windows 任务计划（交易时段每 30 分钟 + 交易日 15:35 收盘任务）的 `install_schedule.ps1` / `安装定时任务.cmd`；pi 扩展监听 inbox：`session_start` 用 `ctx.ui.notify` 提示未读，`before_agent_start` 注入未读摘要，会话打开时定时轮询（`session_shutdown` 清理）；`/inbox` 面板（已读/忽略/让 AI 分析） | 不打开工作台时任务照常运行；下次打开工作台自动提示未读；点击后能进入对应观点/主题上下文 |
| **v0.3.2** | 新闻监听与规则匹配 | 从 `research_desk/channels.tsv` 只启用少量稳定 RSS 与 AKShare 快讯接口（不在第一版抓 73 个 HTML 页）；采集 `source/url/title/published_at/fetched_at/sha256/片段`；观点、主题页、自选股可声明 monitors（关键词/标的/阈值/事件/指标）；只对命中项按需调用 LLM 生成简短影响解读；来源可追溯 | 一条相关新闻能命中指定观点或主题并写入 inbox；重复新闻被去重；没命中的新闻不产生通知、不消耗 LLM |
| **v0.3.3** | 主动推送与每日摘要 | `scripts/notify.py` 可插拔通道：inbox、Windows Toast、通用 Webhook（飞书/钉钉/企业微信）、可选 SMTP；优先级 `info / review / urgent`；仅 `urgent` 弹系统通知；15:35 生成每日跟踪摘要（3–5 条要点）；支持 snooze/已读/静音时段；本地 `config/notify.toml`（不入库） | 用户关着工作台也能收到高优先级提醒；普通信息只进 inbox；一天不会被同一事项多次打扰 |
| **v0.4.0** | 深度研究与事件研究 | `deep-research` / `event-study` skills：拆解子问题 → 查内部 context → 外部检索（pi-web-access/aktools/数据湖）→ 强制查反证与替代解释 → 证据原文快照（URL、抓取时间、sha256）→ 数据分析与图表 → Markdown/docx/pptx 报告；`ask_user` 确认后生成观点/预测/主题更新 | 研究“美联储历次加息降息影响”可直接产出证据快照、图表、报告、主题页草稿和待确认观点 |
| **v0.4.1** | 主题知识编译（LLM wiki） | `scripts/wiki.py`：把证据/研究/复盘编译到 `research/topics/`（传导链、历史案例、监测指标、失效条件、开放问题）；维护 `research/raw/`、`topics/index.md`、`log.md`；证据可追溯到原文快照；主题页可声明 monitors 供观察引擎使用 | 主题页能说明“什么条件下有效/失效”，每条关键事实可追溯到证据；下一次研究能直接复用 |
| **v0.5.0** | 领域数据扩展（宏观/天气/事件） | 数据湖新增 `data/series/`（长表时间序列）与 `data/events/`（FOMC、经济数据发布、天气事件），统一 `source/fetched_at/hash` 与 manifest；Provider 契约；按需接官方公开源：FRED、NOAA/NASA POWER、政府/交易所日历 | 能下载并查询一条宏观/天气序列和一份事件日历，来源和版本可追溯 |
| **v0.5.1** | 场景模板与持续跟踪 | 预置可复用场景配方：美联储利率周期、厄尔尼诺与农产品；包含主题页模板、数据需求、监测规则、报告模板；用 `observe.py` 持续跟踪天气指标与价格，阈值触发提醒或 deep research | “跟踪今年厄尔尼诺对农产品影响”可从主题初始化 → 持续跟踪 → 触发提醒 → 生成报告走通 |
| **v0.6.0** | 跨会话知识融合 | Context Builder 完整版：跨会话、跨主题召回旧观点/证据/结果/主题页/历史事件；输出结构化 Research Brief（继承/修订/推翻/新增）；主题页自动更新；可选本地 embedding 语义召回与 SQLite 关系表/图谱视图（仅在结构化检索不足时启用） | 新问题能被旧资产直接增强；agent 能说明“哪些来自过去、哪些是新结论、哪些存在冲突” |
| **v0.6.1** | 校准与复盘反哺 | 校准统计按主题/品种/信心分桶；复盘结论、失效条件、有效传导链自动写回主题页/playbook；增加资产复用指标（引用旧观点次数、命中率、主题页更新频率） | 每次验证结果都进入知识库并影响下一次判断；能看出哪些知识在被验证、哪些在被淘汰 |
| **v0.7.0** | 资产治理与发布 | 稳定 CLI/API 与 schema 版本；数据/知识备份恢复与导出（Markdown/Parquet）；升级迁移；文档、英文 README、Windows 安装包与发布流程完善；可选知识图谱/语义索引作为插件 | 换机器可完整恢复 `data + research` 资产；版本升级不丢历史观点和证据 |
| **v1.0.0** | 稳定研究资产平台 | 核心闭环稳定：记忆 → 观察 → 主动提醒 → 深度研究 → 验证 → 复盘反哺；第三方 Provider/Notifier 插件机制；完整测试与发布 | 新用户按文档可完成“写入观点 → 主动跟踪 → 预测结算 → 复盘复用”的完整闭环 |

## 关键依赖关系

```text
v0.2.0 研究账本/context
   ├── v0.2.1 验证闭环
   ├── v0.3.0 观察引擎
   │      └── v0.3.1 调度 + 工作台提醒
   │             └── v0.3.2 新闻监听 + 规则
   │                    └── v0.3.3 推送 + 日报
   ├── v0.4.0 深度研究 + 事件研究
   │      └── v0.4.1 主题知识编译
   │             └── v0.5.1 场景模板
   └── v0.6.0 跨会话知识融合
          └── v0.6.1 校准反哺
                 └── v0.7.0 治理/发布
                        └── v1.0.0 稳定版
v0.5.0 领域数据 ─────→ v0.5.1 场景模板
```

## 近期任务（v0.2.0 起点）

- [ ] `research/` 目录结构 + Markdown frontmatter 规范 + SQLite FTS5 schema
- [ ] `scripts/research.py`：create/revise/list/show/context/ingest-session/due
- [ ] `research-memory` skill + pi `research` 扩展工具
- [ ] `/research` 面板 + `session_start` / `before_agent_start` 提醒与旧观点注入
- [ ] `scripts/verify.py` 最小到期结算
- [ ] 英文 README 与文档随版本同步

## 设计原则

- 会话不是资产：原始 pi session 保留作溯源，沉淀的是提炼后的观点、证据、预测、结果和主题知识。
- Parquet 存世界事实，Markdown 存研究资产，SQLite 存索引/关系/统计，pi session 存原始日志。
- 旧判断不删除：观点只追加版本；验证只使用预测时点之后的数据。
- 规则先行：定时观察与提醒用确定性规则，触发后才按需调用 LLM / deep research，不做 24 小时常驻 Agent。
- 复用现有界面：pi-web chat + 文件预览 + 薄 web card；不另做独立桌面应用或第二套 Web 服务。
- 保持简洁：不预先引入图数据库、向量数据库、实盘交易、多用户 SaaS。
