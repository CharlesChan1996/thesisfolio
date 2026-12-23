# pi 扩展包（thesisfolio）

`thesisfolio/` 是随安装包内置的 pi 包（`pi-agent/packages/thesisfolio`）：

- `extensions/quant-tools.ts` — 工具：`market_data_status`、`market_bars`、`market_quote`、`market_catalog`
- `extensions/watchlist.ts` + `web/watchlist-card.ts` — `/watchlist` 右侧面板（自选行情）+ `watchlist_add/remove/list`
- `extensions/data-panel.ts` + `web/data-card.ts` — `/data` 右侧面板（数据湖状态 / 增量更新 / 打开导入向导）
- `extensions/research.ts` + `web/research-card.ts` — `research_*` 工具 + `/research` 面板（待复查/活跃观点/事件）+ `session_start` 到期提醒 + `before_agent_start` 注入旧观点上下文
- `skills/` — `office-docx`、`office-xlsx`、`office-pptx`、`doc-reader`、`quant-data`、`research-memory`

安装（安装包内置后自动加载）：`settings.template.json` 中的 `packages` 指向 `./packages/thesisfolio`、
`./packages/pi-ask-user`、`./packages/pi-web-access`。第三方插件版本见 `thirdparty.json`；
`mcp.template.json` 配置 `aktools` MCP（依赖便携 Python 中的 `aktools-mcp`）。
