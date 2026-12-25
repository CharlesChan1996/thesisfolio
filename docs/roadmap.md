# Roadmap

目标：把 thesisfolio 从“AI 辅助投研执行台”升级为“可积累、可验证、可主动跟踪、可跨会话融合的研究资产工作台”。

**功能点级执行主文档**：[`docs/IMPLEMENTATION_PLAN.md`](IMPLEMENTATION_PLAN.md)（逐条 review / 确认后推进）。本文件只保留版本主题与验收摘要；v0.2.2 之后按新版计划执行（原 v0.2.3–v0.6.x 已合并/收窄，见实施计划末尾对照表）。

| 版本 | 主题 | 核心交付 | 验收标准 |
|---|---|---|---|
| **v0.1.2** | 可复现的研究执行台 | Parquet 数据湖、`ensure`、vn.py 回测、pi/pi-web、统一命名 | 导入 1m → 双均线回测可跑通 |
| **v0.2.0** ✅ | 研究信息分类与索引核心（SQLite-first） | `research.db` schema v1、事件/转载去重、观点/证据/预测版本化、Context Builder、会话沉淀、`/research` 面板 | 第二次相关问题自动召回旧 thesis/event/evidence；7 条转载归并 1 个 event |
| **v0.2.1** ✅ | 研究实验与假设分支（轻结构、模型自主） | 可选父子 thesis、`run` 审计记录（自由 spec）、`experiment_*`、`--record-experiment`、`research-method` skill | 模型自主拆题/设计实验并可检索比较；无强制模板/固定步骤 |
| **v0.2.2** ✅ | 判断验证、决策记录与校准（轻结构） | `verify.py` 无前视确定性结算、自由 decision、可选 opportunity、`stats`、`research-review` skill、schema v2 | 预测可无前视结算；自由决策记录；模型按需生成复盘 |
| **v0.2.3** ✅ | 基础加固：Skill 自由度检查与数据源降级 | 三个 research skill 轻量 checklist（触发词/常识/默认选择/逃生舱）；行情源按市场可配置降级链；每次下载记录实际 source 与校验口径 | 三 skill 通过检查；模拟主源超时自动降级并可在 manifest 追溯实际 source |
| **v0.3.0** ✅ | 通用原语工具层 | `record(kind, payload)`（内部按 kind 校验）、`query(text, filters)`；`market`/`web`/`exec` 归类；`record(kind="monitor")` 订阅入口；pi 扩展薄封装；旧 CLI 兼容 | 仅用五原语完成“记录观点→检索历史→回测/验证→写入结论”；monitor 可登记；旧命令仍可用 |
| **v0.4.0** ✅ | 右侧多 Tab 研究面板（默认安装、开箱即用） | `pi-web/v1/claim-ui` panel 多 Tab：`/today`（重点行情 glance + 今日要复核 + 最近动态 + 快速输入）、`/watchlist`（分组自选 Carousel/表格 + sparkline + K 线展开）、`/research`（观点/版本/证据/预测/实验）、`/notes`（交易笔记/决策/机会时间线 + 快速记录）、`/news`（新闻/公告/宏观/事件流）、`/review`（stats/outcome/复盘/日历）、`/data`（数据集/更新/导入）；统一 `scripts/ui_data.py`；K 线卡片面板内展开；全部 tab/工具/skill 随包默认注册，空数据有引导；不依赖 MCP Apps、不 fork pi-web | 全新安装后 7 个 tab 默认可用无需额外安装；今日可看行情与待复核；自选 Carousel/表格/K 线展开；研究/笔记/新闻/复盘/数据信息完整；空状态/错误态/320px 无溢出；刷新不阻塞聊天 |
| **v0.4.1**（可选） | 多市场数据源 Provider（PanWatch `packages/marketdata` 裁剪） | 只引入 MIT `packages/marketdata` 子包（不引入 FastAPI/DB/TradingAgents/PWA/MCP/UI）；`thesisfolio/providers/panwatch.py` 适配 quotes/klines 为现有 DTO/数据湖 schema（HK/US/CN 日线，`adj=""`，记录实际 `panwatch:<vendor>`）；接入 v0.2.3 降级链/`config/data_sources.toml`，默认仍 AKShare；events/flash_news/news/fundamentals 先实抓验证后按需写入 observation；无 PanWatch UI/服务重复 | 启用后获取 HK/US/CN 报价与日K并记录实际 vendor/`adj=""`；禁用时现有 AKShare/回测/测试不回归；只引入 marketdata 子包并补 MIT notice；不引入 PanWatch 其他组件 |
| **【验证检查点】** | 流程节点（非版本号） | v0.4.0 后用至少一个完整季度真实使用；看 `stats`/`verify.py` 的真实命中率与校准；建议 ≥20 条已结算预测、跨 ≥3 品种/主题 | 未满足初步证据不进入 v0.5.0；期间只修 bug/UI/数据质量 |
| **v0.5.0** | 持续追踪（规则筛选候选 + 模型判断两层） | 筛选层（代码）：`channels.tsv`/AKShare/价格指标阈值、URL/哈希去重、冷却/安静时段、极简 `series/events` 数据入口；判断层（模型）：定时新会话、读候选 + `query` 历史上下文、写回 `research.db`；只做收件箱（不做多通道推送）；工作台可见 + `session_start` 提醒 | 关闭工作台后筛选层运行；同一事件只生成 1 条去重候选；跨多日演化正确追加同一 event；收件箱可追溯且有提醒 |
| **v0.6.0** | 深度研究与主题沉淀 | 原则性 deep-research skill（反证/替代解释、来源可追溯、不确定就明说、历史案例先选后揭示）；主题 summary 作为研究自然产出（不建 `wiki.py` 独立编译系统）；跨会话融合并入 `query`；证据可追溯保护 | 新问题无固定模板产出带来源研究笔记；主题 summary 增量更新可追溯到 thesis/event |
| **v0.7.0**（贯穿式） | 校准反哺 | 复用 `stats`/`experiment_stats` 按信心/品种/主题校准；复盘结论经人确认写回 topic summary 与 link | 持续运行习惯，每次预测结算后检查；无终点交付 |
| **暂不规划** | 资产治理/发布与 v1.0 | 原 v0.7/v1.0 的治理、备份发布、稳定平台 | 前面赌注验证有效后再谈包装发布 |

## 关键依赖

```text
v0.2.3 基础加固（skill checklist + 数据源降级）
   └── v0.3.0 通用原语（record/query/market/web/exec）
          └── v0.4.0 多 Tab 研究面板（claim-ui）
                 └── v0.4.1 可选 PanWatch marketdata Provider
                        └── 【验证检查点：≥1 季度真实使用】
                        └── v0.5.0 持续追踪（筛选层 + 模型判断 + 收件箱）
                               └── v0.6.0 深度研究原则 + 主题沉淀
                                      └── v0.7.0 校准反哺（持续）
```

## 设计原则

- **流程留给模型，约束留给系统**：数据时间、证据溯源、版本不可覆盖、验证无前视、确定性结算由代码强制；研究流程/角色/模板放在可编辑 skill/prompt，不硬编码成固定状态机或强制模板。
- 会话不是资产：原始 pi session 保留作溯源，沉淀的是 observation/event/evidence/thesis/run/decision/outcome 与主题 summary。
- 数据获取统一走 AKShare / 公开源 + 现有 `data_import.py ensure`；行情 Parquet 数据湖；结构化研究记忆用 SQLite `research.db`；Markdown 仅单向导出，避免双真源。
- 旧判断不删除：只追加版本；验证只使用预测时点之后的数据；所有时间字段保留来源与时区。
- 规则先行：筛选层用确定性代码，语义判断/研究交给模型；不做常驻 LLM；不接实盘、不自动下单。
- 复用 pi-web：UI 先基于现有 `claim-ui` panel；不 fork pi-web、不引入第二套 SPA；MCP Apps 仅作评估，不作为硬依赖。
- 保持克制：不预先引入 Neo4j、向量数据库、多 Agent 编排、多通道推送、场景模板、多用户 SaaS。
