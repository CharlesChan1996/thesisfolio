# Roadmap

目标：让研究判断从“会话里的临时结论”变成可积累、可检索、可验证、可复用的资产。
按“先闭环、再主动、再泛化、最后融合”的顺序推进，每个版本都要有可验收的最小闭环，不预先引入重型基础设施。

| 版本 | 主题 | 内容 | 验收 |
|---|---|---|---|
| **v0.1.2** ✅ | 可复现的研究执行台 | 数据正确性与复现性补丁；AKShare→Parquet 数据湖、`ensure` 数据工作流、vn.py 回测、pi/pi-web 工作台、行情工具与面板、统一 thesisfolio 命名 | 导入 1m 数据 → 双均线回测可跑通；缺数据回测前报错并能自动补齐 |
| **v0.2.0** | 研究记忆核心（跨会话起点） | `research/` Markdown 真源（观点/证据/预测/结果/主题页/会话摘要）+ `data/research.db` SQLite FTS5 索引；`scripts/research.py`（create/revise/list/show/context/ingest-session/due）；`research-memory` skill；pi `research` 扩展工具与 `/research` 面板；`session_start`/`before_agent_start` 注入到期提醒与旧观点上下文 | 第二次问相关问题时，agent 自动引用上次观点、证据和结果，并明确区分继承/修订/推翻/新增 |
| **v0.2.1** | 判断验证最小闭环 | `scripts/verify.py`：预测到期按数据湖行情结算（只使用预测时点之后的数据）；`outcome`、命中率、按信心/品种/主题校准；周/月复盘 Markdown | 一条观点 → 一个预测 → 到期自动结算 → 生成复盘；旧观点只追加版本 |
| **v0.2.x** | 主动观察与提醒 | `scripts/observe.py`：更新数据湖，检查价格阈值/到期日/事件；只接少量稳定公开新闻与公告源；规则匹配写入 `research/inbox/`，去重与冷却；Windows 任务计划触发，不常驻 Agent；工作台打开时提醒 | 到期或触发条件满足时，下次打开工作台自动提示；同一事项不重复打扰 |
| **v0.3.0** | 深度研究与主题知识（LLM wiki） | `deep-research` / `event-study` skills：拆解问题 → 查内部 context → 外部检索 → 支持/反证/替代解释 → 证据快照（URL、抓取时间、sha256）→ 图表与 docx/pptx 报告；`scripts/wiki.py` 编译 `research/topics/`（传导链、历史案例、监测指标、失效条件）+ index/log + 证据校验 | 研究“美联储历次加息降息影响”产出主题知识页 + 图文报告 + 可复用监测规则 |
| **v0.3.x** | 领域数据与持续跟踪 | 数据湖扩展 `series`（宏观/天气时间序列）与 `events`（FOMC、经济数据发布、天气事件），统一 source/fetched_at/hash；按需接入官方公开源（FRED、NOAA/NASA POWER、政府/交易所日历）；典型场景：厄尔尼诺 → 农产品价格与天气持续跟踪 | 持续跟踪一个历史事件或天气主题，数据、证据和提醒可追溯 |
| **v0.4.0** | 知识融合与资产化 | 完整 context builder 支持跨会话/跨主题“举一反三”；主题页自动更新；复盘结论反写 playbook；校准统计按主题/品种/信心分桶；可选本地语义检索与关系表/图谱视图（仅在需要时） | 新问题能被旧观点、证据、复盘和主题页直接增强；积累的资产可衡量（命中率、复用次数、主题页更新） |

## 设计原则

- 会话不是资产：原始 pi session 保留作溯源，沉淀的是提炼后的观点、证据、预测、结果和主题知识。
- Parquet 存世界事实，Markdown 存研究资产，SQLite 存索引/关系/统计，pi session 存原始日志。
- 旧判断不删除：观点只追加版本；验证只使用预测时点之后的数据。
- 证据与推断分开：原文事实、模型推断、人的决定分字段记录。
- 规则先行：定时观察与提醒用确定性规则，触发后才按需调用 LLM / deep research，不做 24 小时常驻 Agent。
- 复用现有界面：pi-web chat + 文件预览 + 薄 web card；不另做独立桌面应用或第二套 Web 服务。
- 保持简洁：不预先引入图数据库、向量数据库、实盘交易、多用户 SaaS。

## 五件事与版本对应

1. **记住你在想什么** → v0.2.0（账本 + context + 会话沉淀 + 提醒）
2. **持续观察市场发生了什么** → v0.2.x（定时观察/inbox）；v0.3.x（宏观、天气、事件数据）
3. **主动发现哪些变化影响判断** → v0.2.x（阈值/到期/事件规则）；v0.3.x（触发深度研究）
4. **自主开展研究，找支持与反证** → v0.3.0（deep-research、证据快照、主题页、图文报告）
5. **用未来市场表现检验判断** → v0.2.1（最小验证闭环）；v0.4.0（校准、复盘反哺知识）

## 近期任务（v0.2.0 起点）

- [ ] `research/` 目录结构 + Markdown frontmatter 规范 + SQLite FTS5 schema
- [ ] `scripts/research.py`：create/revise/list/show/context/ingest-session/due
- [ ] `research-memory` skill + pi `research` 扩展工具
- [ ] `session_start` / `before_agent_start` 提醒与旧观点注入
- [ ] `scripts/verify.py` 最小到期结算
- [ ] 英文 README 与文档随版本同步
