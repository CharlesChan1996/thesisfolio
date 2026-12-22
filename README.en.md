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
| 2 | Continuously observe the market | manual/one-click data update, real-time quotes, public news-source table | v0.3.0 observe engine; v0.3.2 news watch; v0.3.3 push; v0.5.0 macro/weather/event data |
| 3 | Detect which changes affect your judgment | — | v0.3.0 rules + inbox; v0.3.3 proactive push; v0.4.0 deep-research triggers |
| 4 | Research autonomously, find supporting & opposing evidence | ✅ AI can call market tools, AKShare MCP, web search, Office skills | v0.4.0 deep-research workflow + evidence snapshots + illustrated reports; v0.4.1 topic knowledge compilation |
| 5 | Test past judgments against future market performance | strategy backtesting available | v0.2.1 minimal settlement loop; v0.6.1 calibration + knowledge feedback |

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

**Are the five capabilities all usable now?** v0.1.2 covers #4 (autonomous tool-using research) plus data/backtest/AI workspace. #1–#3 and #5 arrive through v0.2.0 memory, v0.2.1 verification, v0.3.0–v0.3.3 observation/reminders/news/push, v0.4.0–v0.4.1 deep research/topic knowledge, v0.5.0–v0.5.1 domain data/recipes and v0.6.0–v0.6.1 knowledge fusion/calibration; see [docs/roadmap.md](docs/roadmap.md).

## Roadmap

Version numbers are re-planned from the current **v0.1.2** baseline. No `.x` placeholders; every release has an explicit number and acceptance criteria.

| Version | Theme | Core deliverables | Acceptance |
|---|---|---|---|
| **v0.1.2** (current baseline) | Reproducible research workbench | Data correctness/reproducibility fixes; Parquet data lake; `ensure` data workflow; vn.py backtest; pi/pi-web workspace; market tools and panels; unified thesisfolio naming | Import 1m data → MA cross backtest runs; missing data fails fast and can auto-fetch |
| **v0.2.0** | Research memory core (cross-session start) | Markdown source of truth under `research/` (theses/evidence/predictions/outcomes/topics/session summaries) + `data/research.db` SQLite FTS5; `scripts/research.py` (`create/revise/list/show/context/ingest-session/due`); `research-memory` skill; pi `research` extension tools + `/research` panel; `session_start` / `before_agent_start` prior-context and due reminders | On a related second question the agent cites prior theses, evidence, outcomes and distinguishes inherit/revise/overturn/new; thesis versions are append-only |
| **v0.2.1** | Minimal judgment verification loop | `scripts/verify.py` settles matured predictions against the local data lake using only post-prediction data; outcomes, hit rate, calibration by confidence/asset/theme; weekly/monthly review Markdown | Thesis → prediction → auto settlement → review; look-ahead data rejected |
| **v0.3.0** | Proactive observation engine | `scripts/observe.py --once/--dry-run`: update data lake; check due dates, price thresholds, events, keywords, topic indicators; write `research/inbox/` + `research/observations/`; URL/content hash dedupe, rule cooldown, single-instance lock/log | Manual run produces deduped inbox items; same event never spams |
| **v0.3.1** | Scheduler and in-app reminders | `install_schedule.ps1` / `安装定时任务.cmd` registering Windows Task Scheduler (every 30 min during market hours + 15:35 close task); pi extension reads inbox: `session_start` notify, `before_agent_start` inject unread summary, polling while session open (cleanup on `session_shutdown`); `/inbox` panel (mark read / ignore / ask AI) | Tasks run while workbench is closed; next open shows unread reminder and links to thesis/topic |
| **v0.3.2** | News watch and rule matching | Enable only stable RSS + AKShare news endpoints from `research_desk/channels.tsv` (no 73-page HTML crawl in first version); store `source/url/title/published_at/fetched_at/sha256/snippet`; theses, topic pages and watchlist declare monitors (keyword/symbol/threshold/event/indicator); optional LLM brief only for matched items | Relevant news hits a specific thesis/topic and enters inbox; duplicates deduped; unmatched news produces no notification and no LLM cost |
| **v0.3.3** | Proactive push and daily digest | `scripts/notify.py` pluggable channels: inbox, Windows Toast, generic Webhook (Feishu/DingTalk/WeCom), optional SMTP; priorities `info / review / urgent`; only `urgent` triggers OS notification; 15:35 daily tracking digest; snooze/read/quiet hours; local `config/notify.toml` (not committed) | High-priority alerts reach user with workbench closed; routine info stays in inbox; same item never repeatedly interrupts within a day |
| **v0.4.0** | Deep research and event study | `deep-research` / `event-study` skills: decompose subquestions → internal context → external search (pi-web-access/aktools/data lake) → mandatory opposing/alternative evidence → evidence snapshots (URL, fetched_at, sha256) → charts and Markdown/docx/pptx report; `ask_user` confirmation before new thesis/prediction/topic updates | Researching historical Fed hiking/cutting cycles yields evidence snapshots, charts, report, topic draft and proposed thesis |
| **v0.4.1** | Topic knowledge compilation (LLM wiki) | `scripts/wiki.py` compiles evidence/research/reviews into `research/topics/` (transmission chains, historical cases, indicators, invalidation conditions, open questions); maintains `research/raw/`, `topics/index.md`, `log.md`; evidence traceability; topic pages can declare monitors | Topic page states when a pattern works/fails and every key fact is traceable; next research reuses it directly |
| **v0.5.0** | Domain data (macro/weather/events) | Data lake adds `data/series/` (time series) and `data/events/` (FOMC, data releases, weather events), same `source/fetched_at/hash` + manifest; Provider contract; optional official sources: FRED, NOAA/NASA POWER, government/exchange calendars | One macro/weather series and one event calendar can be fetched/queried with provenance |
| **v0.5.1** | Scenario recipes and continuous tracking | Reusable recipes: Fed rate cycle, El Niño and agricultural commodities; topic page templates, data requirements, monitor rules, report templates; `observe.py` tracks weather indicators and prices, thresholds trigger reminders or deep research | "Track this year's El Niño impact on agriculture" runs topic init → tracking → alert → report end to end |
| **v0.6.0** | Cross-session knowledge fusion | Full Context Builder: cross-session/cross-topic recall of prior theses/evidence/outcomes/topic pages/events; structured Research Brief (inherit/revise/overturn/new); topic auto-update; optional local embeddings and relation table/graph view only when needed | New questions are augmented by prior assets; agent states what is inherited, new, or contradicted |
| **v0.6.1** | Calibration and review feedback | Calibration by theme/asset/confidence; review conclusions, invalidation conditions and effective transmission chains written back to topic pages/playbooks; asset reuse metrics (citations, hit rate, topic update frequency) | Every verification feeds knowledge and affects the next judgment; visible which knowledge is validated or retired |
| **v0.7.0** | Asset governance and release | Stable CLI/API and schema versioning; data/knowledge backup/restore/export (Markdown/Parquet); upgrade migrations; docs, English README, Windows installer and release process; optional graph/semantic index plugins | `data + research` assets fully restored on a new machine; upgrades never lose history |
| **v1.0.0** | Stable research asset platform | Stable loop: memory → observation → proactive alerts → deep research → verification → review feedback; third-party Provider/Notifier plugin mechanism; complete tests and release | New user can complete "write thesis → active tracking → prediction settlement → review reuse" end to end |

### Key dependencies

```text
v0.2.0 ledger/context
   ├── v0.2.1 verification loop
   ├── v0.3.0 observe → v0.3.1 scheduler/reminders → v0.3.2 news watch/rules → v0.3.3 push/digest
   ├── v0.4.0 deep research/event study → v0.4.1 topic compilation → v0.5.1 scenario recipes
   └── v0.6.0 knowledge fusion → v0.6.1 calibration feedback → v0.7.0 governance/release → v1.0.0 stable
v0.5.0 domain data → v0.5.1 scenario recipes
```

See [docs/roadmap.md](docs/roadmap.md) and [docs/research-ledger.md](docs/research-ledger.md).

## Disclaimer

Research and education only — not investment advice; no live trading. Market data from AKShare and public sources belongs to the original providers. AI output may be wrong; verify it yourself.

## License

[MIT](LICENSE). Third-party notices: [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md).
