# thesisfolio 工作流（pstack 剧本式）

2026-12-27 采用 Poteto pstack 的思路管理本仓库。核心：每类活对应一本剧本，
步骤抄成清单逐项执行，跳过的步骤写明理由，不凭感觉跳步。
用户只出判断：做什么、选哪个方案、合不合并。执行、测试、盯 CI 由代理完成。

## 任务剧本

- 加功能：feature 剧本 + tdd。先写失败测试，再写实现，测试全过才算完。
- 修 bug：bug-fix 剧本。先复现，再修；不复现不动手。
- 重构：refactoring 剧本。行为不变，现有测试全过才算完。
- 查问题：investigation 剧本。只调查不动代码，先交结论。
- 性能问题：perf-issue 剧本。先量再改，改完再量，数字说话。
- 原型验证：prototype 剧本。快速做出来验证想法，不进主分支。
- 大改动：architect + multi-phase-plan。分阶段，每阶段可独立验证。
- 拿不准的设计：arena。几个方案同时做出来比，用户拍板。
- 活多并行：swarm。拆给子代理并行，主代理汇总。

## 分支与 PR

- 主分支只进合并过的东西，每次改动开一个分支。
- 开 PR：opening-a-pr + make-pr-easy-to-review。改动拆小，
  说明写清为什么改、怎么验证、影响范围。
- PR 托管：babysit 盯到合并。CI 红用 fix-ci，冲突用
  fix-merge-conflicts，评论用 get-pr-comments 逐条处理。
- 合并：shipping 剧本。合并前测试全过、说明完整。

## 质量把关

- 合并前过 thermo-nuclear-review，专挑代码质量问题。
- 原则检查清单：修根因不修症状（principle-fix-root-causes）、
  减法优先（principle-subtract-before-you-add）、每个数字解释来源
  （principle-explain-the-number）、先证明能跑通
  （principle-prove-it-works）、攻击前提（principle-attack-the-premise）。
- 量化代码特别要求：回测结果的数字说不清来源，不能进主分支；
  假设先记录、后验证，复盘看推理链哪一环对哪一环错。

## 经验沉淀

- 每次踩坑用 reflect 复盘，教训写进本仓库 AGENTS.md
  （principle-encode-lessons-in-structure），下次代理进来自动遵守。
- 会话中断用 pause-safely 收尾，回来用 session-pickup 接上。
