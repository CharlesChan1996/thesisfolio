---
name: research-review
description: 按需生成研究复盘/校准分析（可编辑提示）。当用户要求复盘、检查命中率、总结过去判断或生成周/月研究回顾时使用；不强制固定模板。
---

# 研究复盘提示（可编辑）

本文件是复盘提示，不是固定报告模板。你可以按用户目标、样本量和数据情况自行决定分析角度、章节和输出形式。

## 可用工具

- `research_stats` / `scripts/research.py stats`：可信统计（命中率、样本量、分组只数 `verified` outcome；`manual`/`legacy_unknown` 在 `pending_review` 单列），**不做固定分桶或硬门槛**
- `research_context` / `scripts/research.py context`：召回相关旧观点、事件、证据、反证、预测、outcome、决策记录
- `scripts/research.py prediction_list` / `thesis_show`：查看预测与结果
- `scripts/verify.py`：确定性结算到期预测（只使用预测时点之后的数据；不要让模型编造结算数值）

## 复盘时可自行决定

- 总结哪些观点被验证/推翻/仍待观察（引用 thesis/prediction/outcome ID）
- 哪些反证/替代解释被忽略
- 样本是否足够、是否存在过拟合/前视/成本低估风险
- 需要修订或新增哪些 thesis / topic / 待研究问题
- 是否需要提醒用户下一次复查日期
- 输出可以是简洁文字、Markdown 报告或 docx/pptx；由用户需求决定

## 约束

- 数字以工具返回结果为准，不编造未查到的数据。
- 结算结果只引用 `verification_status=verified` 的确定性结果；手填/旧记录须标明待核对，不得当已验证引用。
- 旧观点不删除，只追加版本；修改前先向用户确认。
