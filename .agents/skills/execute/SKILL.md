---
name: execute
description: >-
  thesisfolio 的 Noodle 执行技能：在隔离 worktree 里按订单完成一个功能点，
  先写失败测试再实现，离线测试全过才提交。由 schedule 派单触发。
schedule: "When backlog items are ready for implementation."
---

# Execute（thesisfolio）

订单 prompt 告诉你做什么，本技能告诉你怎么做。动手前先读仓库
`AGENTS.md`、`WORKFLOW.md`，以及 `docs/IMPLEMENTATION_PLAN.md` 中订单
对应版本的那一节；架构路由表在 AGENTS.md 里，改什么去哪先查表。

## 工作方式

- 只在 Noodle 给的 worktree 里工作，永不在 main 上直接改。
  worktree 管理用 `noodle worktree create/merge/list`。
- 加功能走 tdd：先写失败测试，再写实现，测试全过才算完。
  修 bug 先复现，不复现不动手。重构保持行为不变、现有测试全过。
- 范围纪律：只做订单条目内的事。发现范围外的问题记下来报告，
  不顺手改；拿不准的设计停下来等用户拍板，不自己定。
- 跳过的剧本步骤写明理由（WORKFLOW.md 约定），不凭感觉跳步。

## 仓库红线

- 数据真源是 Parquet；取数只走 `scripts/data_import.py`，
  回测只读本地数据湖，不直接调用 AKShare。
- 复权口径、OHLC 校验、结果可追溯（run_meta.json）等不变量见
  AGENTS.md 数据工作流一节，改数据流程时保留这些行为，
  并同步更新 `docs/data.md` 与对应测试。
- 测试必须离线：用 monkeypatch 构造数据源返回，不依赖网络。
  CI 只装 duckdb / pandas / pytest（无 pyarrow），测试不要用
  pandas 读写 Parquet。
- 不提交 `data/`、`.vntrader/`、`*.parquet`、密钥或个人配置。
- 量化数字说不清来源不能进主分支；假设先记录、后验证。

## 验证与提交

- 提交前跑离线测试：`python -m pytest tests -q`，全过才提交。
  线上验证（如真实取数试跑）与离线结果分开报告，不混报。
- 提交信息写清：条目编号、做了什么、怎么验证。一次提交一个功能点。
- 完成后报告：改了哪些文件、测试证据、遗留问题（排进哪一版还是
  现在修，给出判断等用户选）。合并回主分支等用户批准（supervised），
  不自行合并、不自行发布。
