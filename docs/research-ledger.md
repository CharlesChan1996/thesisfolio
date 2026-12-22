# 研究账本（Research Ledger）— v0.2 设计草案

> 目标：让「研究问题、判断依据、认知变化、真实验证结果」成为可积累、可检索、可检验的资产。

## 记录模型

| 记录 | 关键字段 | 说明 |
|---|---|---|
| 观点 `thesis` | id、版本、标题、方向/标的、期限、置信度(0-100)、**可证伪条件**、反向条件、下次复查日、状态(active/hit/miss/expired/dropped)、父问题 | 每次修改生成新版本，旧版本不可改 |
| 证据 `evidence` | id、thesis_id、stance(support/oppose/alternative)、来源类型、URL、标题、发布时间、抓取时间、原文片段、内容哈希 | 同一文章只记一次；冲突来源并存 |
| 观察 `observation` | id、时间、类型(行情/新闻/公告/宏观/持仓)、标的、指标、值、来源 | 由观察层自动写入 |
| 关联 `link` | from(observation/evidence)、to(thesis)、关系(支持/削弱/冲突/触发复查)、依据 | 模型推断与原文事实分开 |
| 判断变更 `decision` | id、thesis_id、时间、旧→新（观点/置信度/状态）、理由、触发因素(人工/观察/验证) | 记录「改主意的原因」 |
| 预测 `prediction` | id、thesis_id、标的、基准时点/价格、方向、目标区间、到期日、结算口径 | 到期自动结算 |
| 结果 `outcome` | prediction_id、结算时点、实际涨跌、方向命中、最大不利偏移、备注 | 仅用到期后可得数据 |
| 任务 `job` | 类型(watch/verify/review)、到期、状态 | 调度去重、失败重试 |

## 存储

- **Markdown 为真源**（人可读、git 可版本化、Obsidian 友好）：
  ```
  research/
  ├── theses/2026/TH-0001.md
  ├── journal/2026-12-22.md
  ├── reviews/2026-W52.md
  ├── topics/            # LLM wiki 式主题页（品种、产业链、口径、指标）
  └── inbox/             # 待复核变化
  ```
- **SQLite 索引**：`data/research.db`（同上表 + FTS5 全文检索），由脚本从 Markdown 同步导入，或 DB 为写入入口再导出 Markdown。

## 五件事对应的模块（v0.2+）

1. **记忆**：`/research` 观点看板面板；`thesis_create/update/list`、`journal_add`、`evidence_add` 工具；skill `research-memory`（怎么写可证伪判断）。
2. **观察**：`observer.py` + 定时任务（Windows 任务计划 / pi-background-tasks）：`data_import update` + 新闻源表 `research_desk/channels.tsv` 抓取 → `observation`。
3. **影响检测**：`impact.py` 规则（品种/关键词/阈值/事件/日期）→ `inbox` + pi-web 通知；二期 LLM 语义复筛。
4. **自主研究**：`research-method` skill：支持证据 → 强制反证/替代解释 → 证据入库（快照+哈希）→ 更新 thesis 版本 → `ask_user` 确认。
5. **判断验证**：`verify.py` 到期结算 prediction → `outcome` → 校准统计（按置信度分桶命中率）→ 周/月复盘报告。

## 原则

- 旧判断不删除：只追加版本；结果验证只看预测时点之后的数据。
- 证据与推断分开：原文事实、模型推断、人的决定分字段记录。
- 不要求全自动：先由人确认，再逐步开放自主流程。
