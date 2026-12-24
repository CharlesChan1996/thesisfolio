# pi-web 界面设计（v0.2.3 工作台 Widgets / Panels）

目标：让用户打开 thesisfolio 就能快速看到行情、今日需复核事项，并能一键让 AI 分析；保持简洁美观，不把 pi-web 做成第二套行情终端，也不 fork pi-web。

参考推文（UI 组件选型思路）：<https://x.com/awe0_io/status/2135953856253284813>

## 技术边界

- pi-web 扩展通过 `pi-web/v1/claim-ui` 提供两种展示：
  - `placement: "panel"`：右侧标签页，不阻塞聊天（工作台主要用）
  - `placement: "float"`：占据扩展面板位置，适合必须等待用户回答的确认/导入流程
- pi-web 没有全局顶栏/侧边栏插槽；不 fork pi-web 的前提下，widget 放在右侧 panel 内部，通过命令打开：`/today`、`/watchlist`、`/research`、`/review`、`/data`
- Web card 运行在 `sandbox="allow-scripts"`、无网络 iframe 中：不能发 HTTP、不能直接 import React/npm 组件。实现方式：纯 TypeScript + 内联 CSS + 内联 SVG sparkline；数据由扩展调用 Python CLI 后用 `card.props` 传入，用户操作通过 `card.send(message)` 回到扩展。
- 推文组件作为设计模式参考，不直接引依赖：
  - `number-flow` → 价格/涨跌幅数字变化动画
  - `cmdk` → 研究搜索命令面板（`/` 聚焦、键盘选择、分组结果）
  - `TanStack table` → 自选/数据表排序、过滤、紧凑列
  - `floating-ui` → hover 气泡/tooltip
  - `react-day-picker` → 复核/预测/事件迷你日历
  - `sonner` → 面板内 toast + `ctx.ui.notify`
  - `embla-carousel` → 窄面板横向卡片（可选）
  - `dnd-kit` → 自选拖动排序（低优先级）
  - `dropzone` → 数据面板拖入 CSV/Excel（低优先级）
  - `input-otp` → 不使用

## 信息架构与位置

```text
pi-web
├── 左侧：会话列表（现有）
├── 中间：AI 对话（主入口，保持干净）
└── 右侧 panel 标签页（可同时开多个）
    ├── 今日 /today       ← 新增，默认工作台首页
    ├── 自选 /watchlist   ← 现有升级为紧凑行情表
    ├── 研究 /research    ← 现有升级：观点/实验/事件 + 搜索
    ├── 复盘 /review      ← 新增：统计/复盘/日历
    └── 数据 /data        ← 现有，低优先级升级

不放全局悬浮窗/桌面小组件；只有需要用户确认的操作使用 float。
```

### `/today` 布局草案

```text
┌──────────────────────────────────────┐
│ 今日   [刷新]  更新 09:32 · 数据源AK  │  PanelHeader
├──────────────────────────────────────┤
│ RB0 +0.8% ▁▂▃▅  JM -1.2% ▁▃▂  IF ... │  MarketStrip（横向 chips + sparkline）
├──────────────────────────────────────┤
│ 自选 / 重点                           │  WatchTable
│ 代码   最新   涨跌%    sparkline      │
│ RB0   2948  +0.8%    ▁▂▃▅▆          │
│ JM    1197  -1.2%    ▅▃▂▁           │
├──────────────────────────────────────┤
│ 今日要复核 (3)                        │  TodayAgenda
│ ● TH-0012 焦煤底部反转  今日到期 [分析]│
│ ● PRED-0003 JM 多头      12-31 [查看] │
│ ● EV-0001 蒙古口岸       confirmed   │
├──────────────────────────────────────┤
│ 研究搜索 [ / 搜索观点 / 事件 / 证据 ]  │  ResearchSearch
└──────────────────────────────────────┘
```

## Widget 清单

### P0（先做）

1. **PanelHeader**：标题、刷新、`已更新 HH:MM`、数据源/stale 状态、轻量 spinner、行内错误提示。
2. **MarketStrip 行情条**：3–6 个重点标的（自选 + 活跃 thesis symbol）；代码/名称/最新价/涨跌幅（红涨绿跌）/近 20 根 sparkline；数字变化轻动效；点击 chip 让 AI 结合 `market_bars` + `research_context` 分析。
3. **WatchTable 自选表**：紧凑列（代码/名称/最新/涨跌%/成交或持仓/时间）；`/` 搜索过滤、列头排序；添加/删除复用 `quant_api.py watchlist`；轮询 15–30 秒，面板关闭停止。
4. **TodayAgenda 今日要复核**：`research.py due` + 近期 events + 未读 inbox；分组到期观点/预测/事件/未读；点击分析或查看；空状态引导“让 AI 记一条观点”。

### P1（研究体验）

5. **ResearchSearch 命令面板（cmdk 模式）**：搜索观点/事件/证据/实验/决策/观察；`/` 聚焦、↑↓、Enter、Esc；结果带 kind pill 与 ID；调 `research.py search/context`。
6. **ReviewMiniStats 复盘小卡**：命中率、已结算样本、最近 outcome（raw stats，不设固定门槛/模板）；点击“复盘”让 AI 用 `research-review` skill 生成分析。
7. **MiniCalendar 迷你日历**：月视图小格，标记 `next_review_at`、prediction expiry、event 日期；点击日期过滤 TodayAgenda，hover 显示文字。

### P2（后续按需）

8. DataLakeTable 数据面板升级（筛选/排序/进度/拖拽导入）
9. 自选拖动排序
10. 窄面板横向卡片/轮播

## 数据接口与刷新

统一入口避免每个 widget 各起一个 Python 进程：

```bash
python scripts/ui_data.py today       # 一次返回 today 所需全部 JSON
python scripts/ui_data.py watchlist   # quotes + sparkline
python scripts/ui_data.py research    # due/active/events/counts
python scripts/ui_data.py review      # stats + recent outcomes
```

`today` 返回结构草案：

```json
{
  "updated_at": "2026-12-23T09:32:00+08:00",
  "market": [
    {"symbol":"RB0","name":"螺纹钢","price":2948,"change_pct":0.8,
     "spark":[2930,2935,2940,2948],"source":"lake","time":"2026-12-23 15:00"}
  ],
  "watchlist": [],
  "due_theses": [],
  "due_predictions": [],
  "events": [],
  "unread": 0
}
```

- 轮询：行情 15–30s；research/due 60s；仅面板可见且会话活跃时运行；`session_shutdown` 清理定时器；超时/取消。
- 数据缺口显示 `-` 与来源提示，不显示假数字；`updated_at` 判断 stale。

## 视觉规范

- 使用 pi-web 主题 CSS 变量：`--bg`, `--bg-panel`, `--text`, `--text-muted`, `--border`, `--accent`, `--success`, `--danger`（带 fallback），适配深/浅色。
- 12–13px 字号；8px 间距基准；8–10px 圆角；1px 低对比边框；禁止霓虹渐变/重阴影。
- 涨跌颜色：红涨绿跌（`#e5484d` / `#30a46c`），中性灰；同时显示 +/- 与百分比，不只靠颜色。
- 表格紧凑行高 28–32px、sticky 表头、数字右对齐、`tabular-nums`。
- 微交互：刷新 spinner、数字轻滑、tooltip 延迟 150ms；骨架屏、空状态、错误/过期提示。

## 版本与验收

- 归入 **v0.2.3**（在 v0.3.0 active collector 之前）；v0.3.1 只做 collector → inbox/工作台提醒联动。
- 验收：打开 `/today` 10 秒内看到自选/重点行情、更新时间、到期/事件；红绿正确、缺失显示 `-`；点击 chip/行能让 AI 分析；刷新不阻塞聊天；320px 宽无横向溢出；不 fork pi-web、不引入第二套 SPA。
