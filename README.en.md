# thesisfolio

> **Turn a trader's research judgment into an accumulating, verifiable asset.**
> Data lake · Backtesting · AI research workbench — Chinese futures / A-shares / indices / ETFs; free AKShare data; Parquet storage.

[![License: MIT](https://img.shields.io/badge/License-MIT-green.svg)](LICENSE)
![Version](https://img.shields.io/badge/version-0.2.2-blue)
![Platform](https://img.shields.io/badge/platform-Windows%2010%2F11%20x64-lightgrey)

🌐 Project site: <https://charleschan1996.github.io/thesisfolio/en/> · 中文: [README.md](README.md) · AI index: [llms.txt](llms.txt)

## What is thesisfolio?

**thesisfolio is an open-source, AI-augmented investment research workbench for Chinese markets.** It downloads free market data (futures, A-shares, indices, ETFs) from **AKShare** into a **Parquet data lake** readable by DuckDB and vn.py, ships a **vn.py-based backtesting framework**, and integrates a local AI workspace (**pi + pi-web**) with market-data tools, a live watchlist panel, a data-lake panel, Office document skills (Word/Excel/PowerPoint), web search, and an AKShare-all-interfaces MCP server.

The long-term goal: make the trader's *research judgment* — theses, evidence, changes of mind, and real-world verification results — as recordable, searchable, and testable as strategy code and market data.

**Keywords**: AI investment research workbench, quantitative backtesting framework, Chinese futures data, A-share market data, AKShare, Parquet data lake, DuckDB, vn.py (VeighNa), pi coding agent, pi-web, local AI assistant, research memory, open-source quant platform.

## Five capabilities (status in v0.2.2)

| # | Capability | v0.2.2 | Target release |
|---|---|---|---|
| 1 | Remember what you're thinking | ✅ v0.2.0 information classification/index core: SQLite research DB + event/thesis/evidence/prediction + cross-session context | v0.2.1+ experiments/decisions/verification |
| 2 | Continuously observe the market | manual/one-click data update, real-time quotes, public news-source table | v0.3.0 collector/event dedupe; v0.3.2 interpretation/push; v0.5.0 macro/weather/event data |
| 3 | Detect which changes affect your judgment | — | v0.3.0 rules/inbox; v0.3.2 proactive push; v0.4.0 deep-research triggers |
| 4 | Research autonomously, find supporting & opposing evidence | ✅ AI can call market tools, AKShare MCP, web search, Office skills | v0.4.0 deep research/event study + evidence snapshots; v0.4.1 topic knowledge compilation |
| 5 | Test past judgments against future market performance | ✅ v0.2.2 no-lookahead `verify.py` settlement + free-form decision records + raw stats; strategy backtesting available | v0.6.1 review feedback |

The goal is not to store chat logs, but to accumulate reusable thesis versions, sourced evidence, settleable predictions, outcomes, and compiled topic knowledge so each session builds on the last.

## What's in v0.2.0

- **SQLite research DB** — `data/research.db` schema v1: observations (news/announcement/macro/weather/market/position/fundamental/note), events + status history, evidence snapshots, versioned theses, predictions, runs, decisions, outcomes, jobs, typed links; FTS5 trigram search with LIKE fallback; unified Asia/Shanghai time fields.
- **`scripts/research.py`** — ingest/import/classify/event/thesis/evidence/prediction/search/context/ingest-session/due/export/backup JSON CLI.
- **pi `research` extension + `/research` panel + `research-memory` skill** — research tools, session-start due reminders, `before_agent_start` prior-context injection, session distillation confirmed by the user.

## v0.1.2 baseline features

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

**Are the five capabilities all usable now?** v0.1.2 covers #4 (autonomous tool-using research) plus data/backtest/AI workspace. #1–#3 and #5 arrive through v0.2.0 classification/index core, v0.2.1 light-structure experiments, v0.2.2 deterministic verification/free-form decisions/stats, v0.3.0–v0.3.2 observation/three pages/push, v0.4.0–v0.4.1 deep research/topics, v0.5.0–v0.5.1 domain data/recipes and v0.6.0–v0.6.1 knowledge fusion/calibration. Feature-level plan: [docs/IMPLEMENTATION_PLAN.md](docs/IMPLEMENTATION_PLAN.md).

## Roadmap

**Feature-level review document: [docs/IMPLEMENTATION_PLAN.md](docs/IMPLEMENTATION_PLAN.md)** (review and confirm item by item). Version summary:

- **v0.1.2 (current baseline)** — reproducible research workbench: data lake, `ensure`, vn.py backtest, pi/pi-web, market tools and panels.
- **v0.2.0 (current)** — research information classification and index core (SQLite-first, implemented): `data/research.db`, `scripts/research.py`, `/research` panel and `research-memory` skill; `data/research.db` schema v1 (observation / event / evidence / thesis+version / run / prediction / outcome / decision / job / link), FTS5, migrations and backup basics; evidence snapshots (URL/fetched_at/sha256); unified time fields; event/reprint dedupe; `scripts/research.py` (ingest/classify/search/thesis/context/ingest-session/due); Context Builder v1; session distillation; pi `research` extension + `/research` panel; one-way Markdown export.
- **v0.2.1** ✅ — research experiments and hypothesis branches (light structure, model-led): optional parent/child theses; `run` audit records (model decides `spec_json`; auto-captured data manifest/results/commands); `experiment_create/update/list/show/compare`; optional `run_backtest.py` experiment recording; editable `research-method` skill (guidance, not hardcoded workflow); free-form typed links; failed/negative results searchable; optional stats helpers (not a hard gate).
- **v0.2.2** ✅ — verification, decision records and calibration (light structure): `verify.py` deterministically settles using only post-prediction data; free-form decision records with any role/count (no mandatory four roles); optional opportunity/shadow tracking; raw stats tools; editable `research-review` skill for model-generated reviews; results connected to context.
- **v0.2.3** — pi-web workbench UI and market widgets: unified `scripts/ui_data.py`; `/today` PanelHeader + MarketStrip (chips/red-up-green-down/sparkline/number transitions) + WatchTable + TodayAgenda + ResearchSearch (cmdk pattern); `/review` ReviewMiniStats + MiniCalendar; pi-web theme tokens/320px responsive/self-contained TS+CSS in sandboxed cards; no pi-web fork.
- **v0.3.0** — proactive observation engine: lightweight resident Python collector (no LLM) plus `--once`; configurable polling for news/announcements/bars/close tasks; source health monitoring; rule engine (keyword/symbol/threshold/event/indicator); job scheduling/retries; inbox, dedupe/cooldown/quiet hours; sleep catch-up with recorded delay.
- **v0.3.1** — in-app reminders and inbox integration: builds on v0.2.3 UI; `/inbox` unread/read/ignore/ask AI; collector inbox connected to `session_start` reminders and `before_agent_start` injection; panel polling/throttling; collector status/latency display.
- **v0.3.2** — event interpretation and proactive push: LLM interpretation only for rule hits (record model/prompt/token/time); `notify.py` supporting inbox, Windows Toast, generic Webhook, optional SMTP; `info/review/urgent` priority; only urgent triggers OS notification; 15:35 daily digest; snooze/quiet/cooldown.
- **v0.4.0** — deep research and event study: `deep-research` / `event-study` skills; internal context → external search → opposing/alternative evidence → evidence snapshots → charts/reports (Markdown/docx/pptx); two-stage blind historical event selection; dynamic supply-chain transmission (event→asset, versioned/confidence).
- **v0.4.1** — topic knowledge compilation and supply-chain knowledge base: `scripts/wiki.py` exports `research/topics/` one-way from SQLite (transmission chains/historical cases/indicators/invalidation/open questions); evidence traceability checks; typed links relation table and optional graph view; topic monitors.
- **v0.5.0** — domain data expansion: `data/series/` (macro/weather/positions/industry indicators) and `data/events/` (FOMC/data releases/weather events); Provider contract; optional FRED, NOAA/NASA POWER, government/exchange calendars.
- **v0.5.1** — scenario recipes and continuous tracking: Fed rate cycle, El Niño and agricultural commodities; topic/data/monitor/report templates; continuous tracking with threshold-triggered alerts or deep research.
- **v0.6.0** — cross-session knowledge fusion: Context Builder v2 cross-session/topic/event recall, output inherit/revise/overturn/new + conflicts + evidence; historical analogues; topic auto-update; optional local embeddings/relation graph when FTS is insufficient.
- **v0.6.1** — calibration feedback and asset metrics: calibration by confidence/asset/theme/event type; review conclusions/invalidation/transmission chains written back to topic/playbook; reuse metrics and AI-vs-human value statistics.
- **v0.7.0** — asset governance and release: schema migrations, backup/restore/export, stable CLI/API, Provider/Notifier plugin interfaces, docs/English README/installer release.
- **v1.0.0** — stable research asset platform: full loop memory → observation → reminders → deep research → experiments/verification → review feedback.

See [docs/roadmap.md](docs/roadmap.md), [docs/IMPLEMENTATION_PLAN.md](docs/IMPLEMENTATION_PLAN.md) and [docs/research-ledger.md](docs/research-ledger.md).

## Disclaimer

Research and education only — not investment advice; no live trading. Market data from AKShare and public sources belongs to the original providers. AI output may be wrong; verify it yourself.

## License

[MIT](LICENSE). Third-party notices: [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md).
