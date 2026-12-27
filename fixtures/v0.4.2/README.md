# v0.4.2 验收证据（四屏与全局草稿）

本目录保存 v0.4.2 的自动化验收报告与四屏截图（1440×1024，来自离线 mock 模型 + 样例 A 数据）：

- `acceptance_report.json`：`node workbench/acceptance_v042.mjs` 的 41 项检查结果（真实 Pi SDK + 本地 OpenAI-compatible mock 模型 + 无头 Chrome）
- `screenshots/01-research.png`：研究首页（最近更新/重要行情/重要新闻/研究记录入口）
- `screenshots/02-data.png`：数据目录（六列/搜索/筛选）
- `screenshots/03-news.png`：新闻（列表/正文/关联行情/事件演变/引用 chip）
- `screenshots/04-market.png`：行情（自选/K线/成交量/事件标记/周期可用性/图表引用）
- `screenshots/05-thread.png`：研究对话（引用核对/回答来源/可点击引用）

样例数据复用 `fixtures/v0.4.1/`（模拟样例 A 周报、M0 日线、自选）；所有测试只写临时目录，不触碰用户空库。

复现：

```bash
node workbench/acceptance_v042.mjs --report fixtures/v0.4.2/acceptance_report.json
python -m pytest tests -q
```

验收覆盖：四屏统一外框、数据目录与抽屉、新闻与关联行情/时间线、真实 K 线、周期诚实禁用、滚轮缩放区间还原、
跨页保留半句草稿与新闻+图表引用、只发送一次、移除引用后发送第二问只带剩余引用、移除后不自动补回、
回答引用跳转与返回原回答、局部搜索回车只筛选、中文输入法选词回车不发送、按研究问题分别保存草稿且刷新不串、
空数据/加载中/错误/重试状态、1366×768 与 360px 无横向溢出、网址/文本附件与图片不支持回退、
无未捕获浏览器异常、旧 v0.4.1 的 36 项验收与 47 个旧测试继续通过。
