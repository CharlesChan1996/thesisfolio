# thesisfolio

> **Turn a trader's research judgment into an accumulating, verifiable asset.**
> Data lake · Backtesting · AI research workbench — Chinese futures / A-shares / indices / ETFs; free AKShare data; Parquet storage.

[![License: MIT](https://img.shields.io/badge/License-MIT-green.svg)](LICENSE)
![Version](https://img.shields.io/badge/version-0.1.2-blue)
![Platform](https://img.shields.io/badge/platform-Windows%2010%2F11%20x64-lightgrey)

🌐 Project site: <https://charleschan1996.github.io/thesisfolio/en/> · 中文: [README.md](README.md) · AI index: [llms.txt](llms.txt)

## What is thesisfolio?

**thesisfolio is an open-source, AI-augmented investment research workbench for Chinese markets.** It downloads free market data (futures, A-shares, indices, ETFs) from **AKShare** into a **Parquet data lake** readable by DuckDB and vn.py, ships a **vn.py-based backtesting framework**, and integrates a local AI workspace (**pi + pi-web**) with market-data tools, a live watchlist panel, a data-lake panel, Office document skills (Word/Excel/PowerPoint), web search, and an AKShare-all-interfaces MCP server.

The long-term goal: make the trader's *research judgment* — theses, evidence, changes of mind, and real-world verification results — as recordable, searchable, and testable as strategy code and market data.

**Keywords**: AI investment research workbench, quantitative backtesting framework, Chinese futures data, A-share market data, AKShare, Parquet data lake, DuckDB, vn.py (VeighNa), pi coding agent, pi-web, local AI assistant, research memory, open-source quant platform.

## Five capabilities (status in v0.1.2)

| # | Capability | v0.1.2 | Target release |
|---|---|---|---|
| 1 | Remember what you're thinking | chat sessions only | v0.2.0 Research Ledger + cross-session context + session distillation |
| 2 | Continuously observe the market | manual/one-click data update, real-time quotes, public news-source table | v0.2.x scheduled observers + inbox; v0.3.x macro/weather/event datasets |
| 3 | Detect which changes affect your judgment | — | v0.2.x rule triggers & reminders; v0.3.x deep-research triggers |
| 4 | Research autonomously, find supporting & opposing evidence | ✅ AI can call market tools, AKShare MCP, web search, Office skills | v0.3.0 deep-research workflow + evidence snapshots + topic pages + illustrated reports |
| 5 | Test past judgments against future market performance | strategy backtesting available | v0.2.1 minimal settlement loop; v0.4.0 calibration + knowledge feedback |

The goal is not to store chat logs, but to accumulate reusable thesis versions, sourced evidence, settleable predictions, outcomes, and compiled topic knowledge so each session builds on the last.

## What's in v0.1.2

- **Parquet + DuckDB data lake** — unified schema (`symbol, exchange, interval, datetime, open_price, high_price, low_price, close_price, volume, turnover, open_interest, market, source, adj`), `_overview.json` index, markets: futures main-continuous/contracts, A-shares, indices, ETFs, local CSV/Excel; AKShare (no API key) with Sina fallbacks; `update` for incremental refresh; **`vnpy_duckdb`** read-only adapter auto-loaded by vn.py's `get_database()`.
- **Tkinter data import wizard** — pick market → tick symbols → pick interval/date range → download; search symbols; import CSV/Excel; one-click update.
- **Backtesting framework** — vn.py 4.5 + vnpy_portfoliostrategy, turtle portfolio strategy, 46 configs; real-price fills, roll costs, exchange fees, limit-lock no-fill, margin constraints.
- **AI workspace (pi + pi-web)** — local browser UI: sessions, file browser, terminal, DOCX/XLSX/PDF preview; one-click launch (auto port selection, auto browser).
- **Custom pi extensions** — tools `market_data_status`, `market_bars`, `market_quote`, `market_catalog`, `watchlist_add/remove/list`; panels `/watchlist` (live watchlist) and `/data` (data lake status/update/wizard) rendered as pi-web web cards.
- **Built-in skills** — `office-docx`, `office-xlsx`, `office-pptx`, `doc-reader`, `quant-data`.
- **Search & third-party plugins (MIT)** — `pi-web-access` (zero-config web search, page/PDF reading), `pi-ask-user`, `aktools` MCP (all AKShare interfaces).
- **Public news source table** — `research_desk/channels.tsv` (73 public RSS/HTML/AKShare sources).
- **Windows installer** — Inno Setup single exe (~362 MB, no bundled market data), first-run wizard, desktop/start-menu shortcuts, self-signed.

## Quick start (Windows 10/11 x64)

1. Download the Windows installer for the latest version from [Releases](../../releases) and install.
2. Run **首次运行向导** (first-run wizard): trust the self-signed certificate → enter your DeepSeek API key (optional) → environment self-check.
3. Run **数据导入向导** (data import wizard): tick markets/symbols (try `RB0, I0, JM0` futures, `600519`, index `000300`, ETF `510300`) → download to Parquet.
4. Run **启动量化工作台** (launch workbench): starts pi-web in background and opens the browser UI.

```text
In pi-web:
  "Compare recent RB0 and 600519 trends"        → calls market_bars / market_quote
  "Write a weekly black-metals review in Word"  → office-docx skill, preview .docx in pi-web
  "Check SHFE rebar top-20 open-interest ranks" → aktools MCP
Type /watchlist  → live watchlist panel (stocks / indices / futures)
Type /data       → data lake panel (datasets / update / open import wizard)
```

### CLI

```text
python\python.exe -X utf8 scripts\data_import.py import --market futures --symbols RB0,I0,JM0 --interval d --start 2020-01-01
python\python.exe -X utf8 scripts\data_import.py import --market stock  --symbols 600519,000001 --interval d --adjust qfq
python\python.exe -X utf8 scripts\data_import.py update
python\python.exe -X utf8 scripts\quant_api.py bars RB0 --limit 30
python\python.exe -X utf8 scripts\quant_api.py quote 600519 000300 RB0
python\python.exe -X utf8 scripts\run_backtest.py configs\examples\sma_daily.toml  # minimal daily example (import RB0 daily first)
python\python.exe -X utf8 scripts\run_backtest.py turtle_v51_realistic   # legacy config, requires missing continuous data
```

## Repository layout

```text
thesisfolio/      Python core: backtest wrapper, config, contracts, data lake, AKShare catalog
vnpy_duckdb/      vn.py read-only Parquet/DuckDB database adapter
strategies/       turtle portfolio strategy
configs/examples/  minimal runnable daily config
configs/backtests/legacy/  46 legacy turtle research configs (need historical continuous data)
reference/        contract sizes, price ticks, fees, margins
scripts/          CLI & launchers: data_import, data_wizard, quant_api, run_backtest, optimize, check_env, launch_web…
pi/thesisfolio/   pi extensions (tools + web cards) and skills
pi/               templates: settings.template.json, mcp.template.json, thirdparty.json
research_desk/    73 public news/data sources (channels.tsv)
installer/        Inno Setup script + build notes
certs/            self-signed public certificate only
docs/             architecture, data, research ledger design, roadmap + static site
tests/            unit tests
.github/workflows/ CI + Release
```

## Data

- Everything is stored as Parquet (zstd) under `data/bars/` with `_overview.json`; readable via DuckDB, pandas, `thesisfolio.datalake`.
- Free source limits (AKShare): futures daily full history (main continuous `RB0`, contracts `RB2510`); A-share daily full history (adjusted; Sina fallback unadjusted); index/ETF daily; minute data recent only.
- Local files: `data_import.py file --path my.csv --symbol MY --exchange CUSTOM`.
- Details: [docs/data.md](docs/data.md) (Chinese).

## FAQ

**Is it free and open source?** Yes, MIT. Market data comes from AKShare (free, no key). AI chat needs your own LLM API key (DeepSeek by default; other OpenAI-compatible providers configurable); without a key, data download, data lake, backtest and env checks still work.

**Which markets?** Chinese futures (main continuous/contracts), A-shares, indices, ETFs; plus local CSV/Excel import.

**Where is data stored?** `data/bars/<interval>/<symbol>_<exchange>.parquet` + `_overview.json`; read with DuckDB/pandas, or in vn.py via `vnpy_duckdb` (`database.name="duckdb"`).

**Relation to vn.py?** Backtesting is built on vn.py 4.5 `vnpy_portfoliostrategy`; adds the `vnpy_duckdb` adapter.

**Live trading?** No. Research and backtesting only.

**Platforms?** Windows 10/11 x64 installer for v0.1.1; core Python scripts can run on macOS/Linux from source.

**Are the five capabilities all usable now?** v0.1.2 covers #4 (autonomous tool-using research) plus data/backtest/AI workspace. #1–#3 and #5 arrive progressively through v0.2.0 memory, v0.2.1 verification, v0.2.x proactive observation, v0.3.0 deep research and v0.4.0 knowledge fusion; see [docs/roadmap.md](docs/roadmap.md).

## Roadmap

- **v0.1.2 (current)**: reproducible research workbench — data correctness/reproducibility fixes, Parquet data lake, `ensure` data workflow, vn.py backtesting, pi/pi-web workspace, market tools and panels.
- **v0.2.0 Research memory core**: Markdown source of truth under `research/` + `data/research.db` SQLite FTS5 index (theses / evidence / predictions / outcomes / topic pages / session summaries); `scripts/research.py` (create/revise/list/show/context/ingest-session/due); `research-memory` skill; `research` pi extension + `/research` panel; `session_start` / `before_agent_start` reminders and prior-context injection. Acceptance: when the user returns with a related idea, the agent cites prior theses, evidence and outcomes and explicitly distinguishes inherit / revise / overturn / new.
- **v0.2.1 Judgment verification loop**: `scripts/verify.py` settles matured predictions against the local data lake using only data after the prediction time; outcomes, hit rate, calibration by confidence/asset/theme; weekly/monthly review Markdown.
- **v0.2.x Proactive observation**: `scripts/observe.py` updates data and checks price thresholds, review dates and events against a small set of stable news/announcement sources; rule matches go to `research/inbox/`; Windows Task Scheduler triggers, no always-on agent; session-start reminders with dedup/cooldown.
- **v0.3.0 Deep research & compiled knowledge**: `deep-research` / `event-study` skills (internal context → external search → supporting/opposing/alternative evidence → evidence snapshots with URL/time/sha256 → charts and docx/pptx reports); `scripts/wiki.py` compiles `research/topics/` (transmission chains, historical cases, indicators, invalidation conditions) with index/log and evidence checks.
- **v0.3.x Domain data & continuous tracking**: extend the data lake with `series` (macro/weather time series) and `events` (FOMC, data releases, weather events), same source/fetched_at/hash discipline; optional official providers (FRED, NOAA/NASA POWER, government/exchange calendars); example: El Niño → agricultural commodities tracking.
- **v0.4.0 Knowledge fusion & assets**: full context builder for cross-session/cross-topic synthesis; topic pages auto-updated from reviews; calibration by theme/asset/confidence; optional local semantic index and relation table/graph view only when needed. Non-goals: graph DB/vector DB early, always-on agent, second UI, live trading.

See [docs/roadmap.md](docs/roadmap.md) and [docs/research-ledger.md](docs/research-ledger.md).

## Disclaimer

Research and education only — not investment advice; no live trading. Market data from AKShare and public sources belongs to the original providers. AI output may be wrong; verify it yourself.

## License

[MIT](LICENSE). Third-party notices: [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md).
