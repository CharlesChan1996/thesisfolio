# pi 扩展包（thesisfolio）

`thesisfolio/` 是随安装包内置的 pi 包（`pi-agent/packages/thesisfolio`）：

- `extensions/quant-tools.ts` — 工具：`market_data_status`、`market_bars`、`market_quote`、`market_catalog`
- `extensions/watchlist.ts` + `web/watchlist-card.ts` — `/watchlist` 右侧面板（自选行情）+ `watchlist_add/remove/list`
- `extensions/research.ts` — `research_*` 工具 + `session_start` 到期提醒 + `before_agent_start` 注入旧观点上下文；旧 `/research` 面板收拢到 workbench
- `extensions/workbench.ts` + `web/workbench-card.ts` — 默认多 Tab 工作台：`/today` `/watchlist` `/research` `/notes` `/news` `/review` `/data`（行情/时间线/K线/详情/复盘/数据）
- `skills/` — `office-docx`、`office-xlsx`、`office-pptx`、`doc-reader`、`quant-data`、`research-memory`

安装（安装包内置后自动加载）：`settings.template.json` 中的 `packages` 指向 `./packages/thesisfolio`、
`./packages/pi-ask-user`、`./packages/pi-web-access`。第三方插件版本见 `thirdparty.json`；
`mcp.template.json` 配置 `aktools` MCP（依赖便携 Python 中的 `aktools-mcp`）。
