# pi-web 一页式工作台 UI 设计（v0.4.0）

目标：给用户一个简洁的“一页式工作台”——**顶部快速看行情，中间看研究与事件时间线，底部直接输入触发记录/分析**。先基于 pi-web 现有 `claim-ui` panel 实现；不 fork pi-web、不引入第二套 SPA；MCP Apps 只做兼容性评估。

参考推文（UI 组件选型思路）：<https://x.com/awe0_io/status/2135953856253284813>

## 技术边界

- pi-web 扩展通过 `pi-web/v1/claim-ui` 提供：
  - `placement: "panel"`：右侧标签页，不阻塞聊天（工作台主入口）
  - `placement: "float"`：占据扩展面板，适合确认/导入等必须等待用户回答的流程
- pi-web 当前没有全局顶栏/侧边栏插槽；不 fork 的前提下，工作台放在右侧 panel 中，通过 `/workbench` 或 `/today` 命令打开。
- Web card 在 `sandbox="allow-scripts"`、无网络 iframe 中运行：**不能直接发 HTTP/import React/npm UI 组件**；用纯 TypeScript + 内联 CSS + 内联 SVG 实现；数据由扩展调用 Python `scripts/ui_data.py` 后用 `card.props` 传入，用户操作通过 `card.send(message)` 回到扩展。
- MCP Apps（`ui://` 资源、fullscreen/carousel/card list display modes）只做兼容性评估（0.4.0-01）；除非确认 pi-web 宿主支持或明确愿意改宿主，默认继续用 `claim-ui`。

## 信息架构：一页工作台

```text
右侧 panel：/workbench（或 /today）
┌──────────────────────────────────────────┐
│ 工作台   [刷新]  更新 09:32 · stale/源状态 │  顶栏（轻量）
├──────────────────────────────────────────┤
│ 行情 glance：RB0 +0.8% ▁▂▃▅  JM -1.2% ...│  紧凑行情 chips / 自选表（横向可滚动）
├──────────────────────────────────────────┤
│ 时间线（query 结果流，按时间倒序）          │
│ [event] EV-0001 蒙古口岸       confirmed  │
│ [thesis] TH-0012 焦煤底部反转   confidence│
│ [prediction] PRED-0003 JM 多头   12-31    │
│ [observation] 新闻/公告/宏观...            │
├──────────────────────────────────────────┤
│ [ 输入：记录想法 / 提问 / 让 AI 分析… ]     │  触发 record 或发送给 AI
└──────────────────────────────────────────┘
```

不做五个写死的固定组件；行情 glance、时间线、输入框是**一个页面里的三个连续区域**。行情区域保证“打开即可看盘”，时间线保证“研究资产可浏览”，输入框保证“随时记录/提问”。

## 主要区域与 Widgets

### P0（v0.4.0 必做）

1. **行情 glance（顶部）**
   - 3–8 个重点标的：来自自选 + 活跃 thesis 的 symbol；`代码/名称/最新/涨跌幅/近 20 根 sparkline`
   - 红涨绿跌（中国市场习惯）；数字变化轻动效（number-flow 模式）；数据缺失显示 `-`
   - 点击 chip → 打开 panel 内 K 线图或让 AI 分析
2. **统一时间线流（中部）**
   - `query` 结果混合展示 observation/event/thesis/prediction/outcome/decision；每条带类型 pill、ID、标题、时间、状态/置信度、来源
   - 支持类型过滤/搜索（cmdk 模式：`/` 聚焦、↑↓、Enter）；点击卡片让 AI 基于 `research_context`/`query` 分析
   - 新增记录后时间线可刷新追加
3. **输入框（底部）**
   - 直接输入文字：可按约定触发 `record(kind,payload)`（如“记录 / 记一条观点…”），或作为对话发给 AI
   - 支持 `/` 快捷搜索；提交后时间线刷新；不阻塞会话
4. **Panel 顶栏与状态**
   - 标题、刷新、`已更新 HH:MM`、数据源/stale 状态；刷新 spinner、行内错误；轻量 toast（sonner 模式）

### P1（v0.4.0 可选/同版迭代）

5. **K 线图（panel 内展开，fullscreen 视宿主能力）**
   - 点击行情 chip/时间线里的 symbol → panel 内展开蜡烛图 + 成交量 + MA 等基础叠加，支持缩放/拖拽
   - 若 pi-web/MCP Apps 宿主支持 fullscreen，再适配全屏；不独立设计绘图协议
6. **自选行情横向/分屏卡片（carousel 模式）**
   - 自选 >8 项时分页/横向滚动；每屏 3–8 项、每卡最多 1 个 CTA；无横向溢出
7. **新闻/研究动态卡片流**
   - 与时间线共享数据；支持筛选/排序；新 observation 自动/手动刷新追加；点击卡片触发 AI 分析

### P2（后续按需）

- 数据湖详情/导入拖拽（dropzone 模式）
- 自选拖动排序（dnd-kit 模式）
- 多图表叠加/技术指标高级配置

## 数据接口与刷新

新增统一 UI 数据入口（单次 Python 调用，避免每个 widget 各起进程）：

```bash
python scripts/ui_data.py workbench   # 行情 glance + 时间线 + 计数 + updated_at
python scripts/ui_data.py watchlist   # quotes + sparkline
python scripts/ui_data.py timeline --limit 50
python scripts/ui_data.py kline SYMBOL --limit 120
```

`workbench` 返回结构草案：

```json
{
  "updated_at": "2026-12-23T09:32:00+08:00",
  "market": [
    {"symbol":"RB0","name":"螺纹钢","price":2948,"change_pct":0.8,
     "spark":[2930,2935,2940,2948],"source":"lake","time":"2026-12-23 15:00"}
  ],
  "timeline": [
    {"kind":"event","id":"EV-0001","title":"蒙古口岸","status":"confirmed","at":"..."},
    {"kind":"thesis","id":"TH-0012","title":"焦煤底部反转","confidence":60,"at":"..."}
  ],
  "counts": {"events": 2, "theses": 3, "unread": 0}
}
```

- 轮询：行情 15–30s；时间线/研究 60s；只在 panel 可见且会话活跃时运行；`session_shutdown` 清理定时器；超时/取消。
- 行情复用 `quant_api.py`/`datacatalog.quotes` 的 15 秒缓存；sparkline 来自本地数据湖近 20 根收盘；`query` 复用 `research.py` FTS5/LIKE。
- 数据缺失/无数据源时显示 `-`/空状态，不编造数字；`updated_at` 判断 stale。

## 视觉规范

- 使用 pi-web 主题 CSS 变量（`--bg`, `--bg-panel`, `--text`, `--text-muted`, `--border`, `--accent`, `--success`, `--danger`，带 fallback），适配深/浅色。
- 12–13px 字号；8px 间距基准；8–10px 圆角；1px 低对比边框；禁止霓虹渐变/重阴影。
- 涨跌红涨绿跌（`#e5484d` / `#30a46c`），中性灰；同时显示 +/- 与百分比，不只靠颜色。
- 表格/时间线紧凑行高 28–32px，sticky 表头，数字右对齐，`tabular-nums`。
- 微交互：刷新 spinner、数字轻滑、tooltip 延迟 150ms；骨架屏/空状态/错误态；320px 窄面板无横向溢出。
- 参考组件映射（不直接引入依赖）：`number-flow`→数字动效；`cmdk`→时间线/搜索键盘操作；`TanStack table`→自选表排序过滤；`floating-ui`→tooltip；`react-day-picker`→日期过滤/迷你日历（可选）；`sonner`→面板内 toast；`embla-carousel`→carousel 分屏；`dnd-kit`/`dropzone`→后期。

## 验收

- 打开 `/workbench`（或 `/today`）即见：行情 glance、统一时间线、输入框、更新时间/stale 状态
- 点击标的可在 panel 内打开 K 线图；自选 >8 项时可分屏/滚动且无横向溢出
- 新增 observation 后时间线能刷新追加；点击卡片/输入文字可让 AI 分析或触发记录
- 刷新/轮询不阻塞聊天；数据缺失不编造；深/浅主题可读；320px 无横向溢出
- 不 fork pi-web、不引入第二套 SPA；MCP Apps 迁移仅在 0.4.0-01 评估确认后进行
