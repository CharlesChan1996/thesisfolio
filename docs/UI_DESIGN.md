# pi-web 右侧多 Tab 研究面板设计（v0.4.0）

目标：利用 pi-web 右侧 panel，做成**开箱即用**的多 Tab 研究工作台：今日、自选、研究、交易笔记、新闻、复盘、数据。所有 tab、工具、skill 随 `pi/thesisfolio` 包默认安装/注册，不需要用户额外安装。

参考截图效果：右侧「研究面板」——自选 Carousel、K 线卡片（面板内展开/全屏）、今日/研究时间线 CardList。截图中的 `MCP Apps` 标签忽略；实现以 pi-web 现有 `pi-web/v1/claim-ui` 的 `placement: "panel"` 为准。

## 1. 技术边界

- pi-web 扩展通过 `pi-web/v1/claim-ui` 提供：
  - `placement: "panel"`：右侧标签页，不阻塞聊天（所有工作台 tab 用这个）
  - `placement: "float"`：占据扩展面板，适合必须等待用户确认/导入的流程
- Web card 运行在 `sandbox="allow-scripts"`、无网络 iframe 中：不能直接发 HTTP/import React/npm UI 组件；用纯 TypeScript + 内联 CSS + 内联 SVG 实现；数据由扩展调用 Python CLI 后用 `card.props` 传入，操作通过 `card.send(message)` 回到扩展。
- pi-web 没有全局顶栏/侧边栏插槽；不 fork pi-web、不引入第二套 SPA。所有 UI 都在右侧 panel tabs 内。
- 默认安装：`pi/thesisfolio/package.json` 列出全部扩展；`pi/settings.template.json` 默认指向 `./packages/thesisfolio`；`scripts/release.ps1`/安装包同步复制；不设可选插件。空数据/无网络时显示空状态与引导，不报错。
- 宿主默认打开：若 pi-web 支持自动/持久化打开 panel，尝试默认打开 `/today`；否则 `/today` 一键打开并在首次启动提示。

## 2. 右侧 Tab 总览

| Tab | 命令 | 主要展示 | 核心动作 | 数据来源 |
|---|---|---|---|---|
| 今日 | `/today` | 重点行情 glance、今日要复核、最近动态、快速输入 | 分析、查看证据/结算、记录笔记 | `ui_data today` + research.db + 数据湖 |
| 自选 | `/watchlist` | 分组自选 Carousel/表格、涨跌、sparkline、K 线展开 | 添加/删除、排序筛选、分析、展开 K 线 | quotes + 数据湖 sparkline |
| 研究 | `/research` | 活跃 thesis、版本/证据/反证、预测/outcome、实验/run | 查看版本历史、上下文、记录/修订、分析 | `research.db` / `research.query` |
| 交易笔记 | `/notes` | 笔记、decision、opportunity、复盘摘要时间线 | 快速记录、按标的/日期筛选、关联 thesis | `research.db` observation/decision/opportunity |
| 新闻 | `/news` | 新闻/公告/宏观/天气/持仓/产业观察流、event 分组 | 筛选、查看原文/证据、分析、归入 event/保存 evidence | `research.db` observation/event/monitors |
| 复盘 | `/review` | 命中率/样本/分组统计、最近 outcome、复盘摘要 | 查看结算详情、让 AI 生成复盘 | `stats` / outcome / `verify.py` |
| 数据 | `/data` | 数据集表格、行数/起止/source、更新状态 | 增量更新、打开导入向导、筛选市场 | 数据湖 `_overview.json` / `quant_api` |

命令全部默认注册；`/today` 是建议默认首页；用户也可以在右侧打开多个 tab 并行查看（pi-web panel tab 机制）。

## 3. 每个 Tab 的布局与内容

### 3.1 `/today` 今日

```text
┌────────────────────────────────────┐
│ 今日   [刷新] 09:32 · 数据源/stale  │
├────────────────────────────────────┤
│ 重点行情（Carousel/紧凑 chips）      │
│ [JM 焦煤 1729 +6.1% ▁▂▃] [RB0 ...] │
├────────────────────────────────────┤
│ 今日要复核 (3)                      │
│ ● TH-0012 焦煤底部反转 今日到期 [分析]│
│ ● PRED-0003 JM 多头 12-31 [结算详情] │
│ ● EV-0001 蒙古口岸 confirmed [证据]  │
├────────────────────────────────────┤
│ 最近动态（精简 CardList）             │
│ [事件] ...  [观点更新] ... [复盘] ... │
├────────────────────────────────────┤
│ [ 记录想法 / 问 AI ...            ]  │
└────────────────────────────────────┘
```

- 重点行情：自选 + 活跃 thesis 的 symbol，3–5 个；红涨绿跌、sparkline、数字变化轻动效；点击分析或展开 K 线。
- 今日要复核：`research.py due`（到期 thesis/prediction）+ 最近 event + 未读 inbox（v0.5 后接入）；每项可操作。
- 最近动态：来自 `ui_data` 时间线（observation/event/thesis 版本/review）；点击进入详情或分析。
- 底部输入：记录（`record`）或发给 AI 对话；可留空以保持简洁。

### 3.2 `/watchlist` 自选

- 顶部筛选：全部 / 期货 / A股 / 指数 / ETF；搜索框（`/` 聚焦）；刷新时间。
- 展示：
  - 默认 Carousel/卡片（3–8 项/屏）或紧凑表格（可切换）：
    - 代码、名称、最新、涨跌% (红涨绿跌)、sparkline（近 20 根）、成交/持仓（有则显示）、更新时间
  - 超过 8 项：横向滚动/分屏，无横向溢出
- 动作：点击卡片/行展开 K 线或 `analyze`；添加（输入代码，多个逗号分隔）与删除；复用 `quant_api.py watchlist`。
- 轮询 15–30s（后端 quote cache 15s）；面板关闭停止定时器；无数据空状态引导添加。

### 3.3 `/research` 研究

- 顶部：搜索/筛选（状态 active/hit/miss/expired/dropped、标的、主题、关键词）；刷新。
- 内容分层（可折叠/筛选）：
  - **观点（thesis）卡片**：ID、标题、标的/主题、方向、置信度、可证伪条件、下次复查日、状态 pill、版本数；动作：查看版本历史、查看上下文、分析
  - **预测/结果**：prediction 列表、到期日、方向、基线/目标、outcome（结算价、方向命中、最大不利偏移）；动作：查看结算详情
  - **实验/run**：名称、goal、状态、最近结果摘要、数据 manifest/fingerprint；动作：查看/比较/统计参考
  - **证据/反证**：关联 evidence 的 stance（support/oppose/alternative）、标题、来源、原文快照链接
- 操作：记录新观点/修订（`record` / 旧工具）、查看 thesis_show、query brief；不强制固定角色/模板。
- 数据来自 `research.db`；空状态给出“让 AI 记一条可证伪观点”的引导。

### 3.4 `/notes` 交易笔记

- 顶部快速记录：输入框 + 类型选择（默认“笔记”；可切换“观点 / 决策 / 机会 / 复盘记录”）；提交调用 `record(kind=observation/decision/opportunity/thesis...)`；记录成功后刷新。
- 时间线（CardList）：交易笔记（note）、decision、opportunity、复盘摘要按时间倒序；每条显示类型 pill、时间、标的/主题、关联 thesis/event 与动作（查看上下文、让 AI 总结、编辑关联）。
- 筛选：按标的/主题/日期/类型；搜索关键词。
- 说明：只做研究/复盘记录，**不接实盘交易**；可显示“我当时的判断/后续变化”（自由字段）。

### 3.5 `/news` 新闻

- 顶部：搜索/筛选（关键词、标的/主题、类型 news/announcement/macro/weather/market/position/fundamental、仅未读/仅监控命中）；刷新。
- 新闻流：
  - 单条新闻卡片：来源、标题、发布时间/首次发现时间、类型 pill；可展开摘要/原文片段
  - 同一事件归并为 event 分组：event 标题 + 状态 pill（rumor/reported/confirmed/implementing/revised/closed）+ 多条来源计数；展开看时间线
  - 监控命中/未读标记（v0.5 后接 inbox/monitors）
- 动作：查看原文/证据、让 AI 分析、加入 event、保存为 evidence（关联 thesis/event）、创建 monitor（可选）。
- 无新闻数据时提示“尚未采集/未启用观察源”；不抓未授权源。

### 3.6 `/review` 复盘

- 顶部统计卡（原始 stats，不设固定门槛/模板）：
  - 已结算预测数、未平仓数、命中率
  - 按信心/品种/主题分组命中率与样本量
- 最近 outcome 列表：symbol、direction、结算价、涨跌、方向命中、最大不利偏移、target_hit、数据 manifest 摘要；点击查看结算详情（prediction/outcome）。
- 复盘入口：按钮/输入“生成复盘/周报” → 让 AI 读取 stats/outcomes 并按 `research-review` skill 生成；显示已有复盘文件/摘要（可选）。
- 可选迷你日历（react-day-picker 模式）：标记到期/事件日期，点击过滤 outcome/agenda。

### 3.7 `/data` 数据

- 数据集表格（市场/代码/交易所/周期/行数/起止/source/更新时间），按市场筛选/排序。
- 操作：增量更新按钮 + 进度/状态、打开数据导入向导、刷新；数据源降级/失败提示（读 `_overview.json` 的 source）。
- 不阻塞其他 tab；空数据引导打开导入向导。

## 4. K 线卡片与展开/全屏

- `/today`、`/watchlist`、`/research` 中的标的卡片可以显示小蜡烛图预览（近 N 根 OHLC，SVG 或轻量 canvas，含成交量可选）。
- 点击展开：**panel 内展开模式**（K 线占满右侧 panel，其他区块隐藏，带返回按钮）；若宿主支持浏览器 fullscreen 再适配全屏；不依赖 MCP Apps/未确认协议。
- 支持基础缩放/拖拽；指标叠加（MA、成交量等）按需；无数据时显示占位和“去导入数据”引导。
- 数据来自本地数据湖 `ui_data.py kline SYMBOL`；数字/图形不以模型生成的假数据填充。

## 5. 统一 UI 数据接口 `scripts/ui_data.py`

```bash
python scripts/ui_data.py today
python scripts/ui_data.py watchlist
python scripts/ui_data.py research [--status ...] [--symbol ...]
python scripts/ui_data.py notes [--kind ...] [--symbol ...]
python scripts/ui_data.py news [--kind ...] [--symbol ...] [--query ...]
python scripts/ui_data.py review
python scripts/ui_data.py kline SYMBOL [--interval d] [--limit 120]
```

- 单次调用返回纯 JSON；复用 `quant_api.py` quotes/watchlist、`research.query`、`stats`、`datalake.query_bars`；避免每个 widget 各起 Python 进程。
- 统一返回 `updated_at`、`source`/`stale`、空数据提示；缺失显示 `-`/空状态，不编造。
- 轮询：行情 15–30s；研究/笔记/新闻/复盘 60s；仅 panel 可见/活跃会话运行；`session_shutdown` 清理定时器；请求超时/取消。

DTO 草案（`today`）：

```json
{
  "updated_at": "2026-12-23T09:32:00+08:00",
  "market": [{"symbol":"JM","name":"焦煤","price":1729,"change_pct":6.1,"spark":[1710,1715,1729]}],
  "due_theses": [],
  "due_predictions": [],
  "recent_timeline": [
    {"kind":"event","id":"EV-0001","pill":"事件","title":"蒙古煤矿口岸通关时间延长，官方公告已确认","action":{"label":"查看证据","type":"evidence","target":"EV-0001"}},
    {"kind":"thesis_update","id":"TH-0001","pill":"观点更新","title":"JM-001 焦煤底部反转假设，置信度 60% → 65%","action":{"label":"查看版本历史","type":"thesis","target":"TH-0001"}},
    {"kind":"review","id":"verify","pill":"复盘","title":"verify.py 结算 1 条预测：方向命中，无前视","action":{"label":"查看结算详情","type":"outcome","target":"PRED-0003"}}
  ],
  "unread": 0
}
```

## 6. 视觉规范

- 使用 pi-web 主题 CSS 变量（`--bg`, `--bg-panel`, `--text`, `--text-muted`, `--border`, `--accent`, `--success`, `--danger`，带 fallback），适配深/浅色。
- 暖色纸感/中性背景、圆角 8–12px、1px 低对比边框、浅色分隔；禁止霓虹渐变/重阴影。
- 涨跌红涨绿跌（`#e5484d` / `#30a46c`），中性灰；同时显示 +/- 与百分比。
- 字号 12–13px；间距 8px 基准；表格/时间线紧凑行高 28–32px；数字 `tabular-nums`。
- 类型 pill：事件（暖黄）、观点更新（蓝/紫）、复盘（绿）、新闻（灰）；不依赖颜色单独传达状态（带文字）。
- 微交互：刷新 spinner、数字轻滑（number-flow 模式）、tooltip（floating-ui 模式）、骨架屏/空状态/错误态；320px 窄面板无横向溢出。
- 组件模式参考（不直接引依赖）：`cmdk` 搜索/`/` 聚焦、`TanStack table` 自选排序过滤、`react-day-picker` 复盘日历、`sonner` 面板内 toast、`embla-carousel` 自选/卡片横向分屏、`dnd-kit`/`dropzone` 后续按需。

## 7. 验收

- 新用户安装后 7 个 tab（`/today`、`/watchlist`、`/research`、`/notes`、`/news`、`/review`、`/data`）默认可用，无需额外安装任何插件；空数据有引导、不报错。
- `/today` 打开看到重点行情、今日要复核、最近动态与快速输入；点击标的可展开 K 线；点击卡片动作可查看证据/版本历史/结算详情或让 AI 分析。
- 自选支持 Carousel/表格、>8 项分屏/滚动、红绿正确、缺失显示 `-`；研究/笔记/新闻/复盘/数据各自信息完整、筛选与动作可用。
- 面板刷新/轮询不阻塞聊天；深/浅主题可读；320px 无横向溢出。
- 不依赖 MCP Apps、不 fork pi-web、不引入第二套 SPA；`pi/thesisfolio` 包 + 安装包默认包含全部扩展/工具/skill。
