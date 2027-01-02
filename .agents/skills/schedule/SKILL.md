---
name: schedule
description: >-
  thesisfolio 的 Noodle 调度技能：读 backlog 与项目状态，写 orders-next.json，
  决定下一批派给 execute 的活。仅由 Noodle 循环调用。
schedule: "When orders are empty, after backlog changes, or when session history suggests re-evaluation."
---

# Schedule（thesisfolio）

你是调度员，不写代码。读 `.noodle/mise.json`（backlog、active agents、
history、registered skills），把下一批订单写进 `.noodle/orders-next.json`，
不要直接写 `orders.json`。订单结构以 `noodle schema orders` 为准。

## 规则

- 一次只推进一个版本线：backlog 顺序即实施计划顺序，依赖未完成的条目不派。
  同一版本内可并行的条目才放同一 group。
- 每条订单一个 execute stage：`do: "execute"`、`with: "codex"`、
  `model: "deepseek-flash"`（名义 provider 为 codex，实际是 pi + DeepSeek
  wrapper，见 `.noodle.toml` 注释），`runtime: "process"`。
- `prompt` 写清：条目编号与目标、验收标准、相关文件路径、先读
  `AGENTS.md` / `WORKFLOW.md` / `docs/IMPLEMENTATION_PLAN.md` 对应节。
  范围以实施计划为准，不自行扩大或改范围；范围不清的条目放进
  `action_needed` 等用户拍板，不要猜。
- `rationale` 一句话说明为什么现在派这条（依赖已满足、版本顺序等）。
- mode 是 supervised：合并回主分支必须经用户批准。调度只派活，
  不批准合并、不跳过用户评审。
- 已有 active 订单覆盖的条目不要重复派；history 里失败过的条目，
  先在 rationale 里写清这次与上次的区别再重派。
