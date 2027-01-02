---
name: research-memory
description: 在 thesisfolio 中使用研究记忆：记录和修订可证伪观点、关联证据与事件、添加预测、检索旧观点/证据、沉淀会话。用户提出交易想法、要求记录观点、查找过去判断、更新观点或复盘时使用。
---

# 研究记忆（research.db）

## 原则

- 结构和时间真源是 `data/research.db`（SQLite）；Markdown 只是单向导出。
- 旧观点不删除、不覆盖：修订必须写 `reason`，生成新版本。
- 观点必须包含可证伪条件（`falsify_if`）、标的/主题、方向、置信度、期限和下次复查日。
- 证据与推断分开：evidence 标明 `support / oppose / alternative`，保存原文快照（URL + 抓取时间 + sha256）。
- 需要旧材料时按需 `research_context` / `research_records_search` 检索，引用 ID 并区分用户原话、模型推断与原始事实；是否沿用旧判断由问题本身决定，不套固定结论选项。
- 用户只说“记下这句话”时用 `research_judgment_save` 保存原话即可，不必先填表、写证伪条件或预测；修改判断追加新版本。
- 修改观点、写入会话沉淀前先用 `pi-ask-user` 让用户确认。

## 常用工具 / 命令

默认优先用通用原语 `research_record` / `research_query`（旧工具仍兼容，用于细粒度操作）。

对话里直接调用工具：`research_context`、`research_search`、`research_ingest`、`research_thesis_create`、`research_thesis_update`、`research_evidence_add`、`research_prediction_add`、`research_due`、`research_thesis_list`、`research_record`、`research_query`、`research_judgment_save`、`research_records_search`。

命令行等价：

```bash
python scripts/research.py context --question "焦煤现在还能做多吗"
python scripts/research.py thesis_create --title "..." --symbol JM --topic 焦煤 --direction long \
  --confidence 60 --falsify-if "日线收盘跌破 3000" --next-review-at 2026-12-31
python scripts/research.py thesis_revise --id TH-0001 --confidence 55 --reason "新证据出现"
python scripts/research.py evidence_add --thesis TH-0001 --stance oppose --title "..." --url ...
python scripts/research.py prediction_add --thesis TH-0001 --symbol JM --direction long --expiry 2026-12-31
python scripts/research.py search "焦煤"
python scripts/research.py query "焦煤" --brief
python scripts/research.py judgment_save --text "等实到数据再判断" --symbol M
python scripts/research.py records_search --keyword 周报 --symbol M
python scripts/research.py record --kind monitor --payload '{"name":"焦煤跟踪","symbols":["JM"],"keywords":["蒙古口岸"]}'
```

## 标准流程

1. **提出想法**：按需 `research_context` 看相关旧记录；要形成可证伪观点时再补齐字段建 thesis，只记判断则直接保存原话。
2. **收集证据**：新闻/公告先 `research_ingest` 归入 event（同事件转载共用 `event_title`），再 `research_evidence_add` 关联到观点并保存快照。
3. **持续更新**：事件进展用 `research_ingest`/CLI `event_update` 追加状态；观点改变用 `research_thesis_update` + `reason`。
4. **到期复查**：`research_due` 列出待复查观点与到期预测；提醒用户。
5. **会话沉淀**：会话结束用户说“沉淀一下”时，提取候选（新观点/修订/证据/待研究问题），让用户确认后写入；不复制完整聊天记录。
