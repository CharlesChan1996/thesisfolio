# 架构

## 整体

```
┌──────────────────────────── pi-web (浏览器界面) ────────────────────────────┐
│  会话 / 文件浏览 / 终端 / 预览(docx,xlsx,pdf)   |  /watchlist  /data 面板   │
└───────────────┬───────────────────────────────┴──────────────┬──────────────┘
                │ pi coding agent (Node)                        │ pi 扩展 (pi/quantstudio)
   ┌────────────┴────────────┐                    ┌──────────────┴───────────────┐
   │ 内置工具 read/bash/edit │                    │ quant-tools / watchlist /    │
   │ MCP: aktools (AKShare)  │                    │ data-panel (web cards)       │
   │ plugins: pi-web-access  │                    │ skills: office-*/doc-reader/ │
   │          pi-ask-user    │                    │         quant-data           │
   └────────────┬────────────┘                    └──────────────┬───────────────┘
                │ 调用 scripts/quant_api.py                     │
                ▼                                                ▼
   ┌────────────────────────── QuantStudio Python 核心 ──────────────────────────┐
   │  quantstudio/datalake.py     Parquet 数据湖读写 / _overview.json            │
   │  quantstudio/datacatalog.py  AKShare 适配器（期货/A股/指数/ETF/实时报价）    │
   │  quantstudio/backtest.py     vn.py 组合回测封装（缓存/换月/手续费/涨跌停）   │
   │  quantstudio/config.py       配置（settings.toml / configs/examples、backtests/legacy）│
   │  vnpy_duckdb                  vn.py Database 适配器（get_database() 自动加载）│
   └───────────────┬─────────────────────────────────┬───────────────────────────┘
                   ▼                                 ▼
          data/bars/*.parquet               scripts/: data_import.py data_wizard.py
          (1m/d; 统一 schema)               quant_api.py run_backtest.py optimize.py
```

## 数据流

1. **下载**：`data_wizard.py` / `data_import.py` 调 `datacatalog.fetch_*` → AKShare → 标准化为统一 schema → `datalake.write_bars`（Parquet zstd，按 (symbol, exchange, interval) 合并去重）→ 更新 `_overview.json`。
2. **读取**：
   - 回测：`vnpy_duckdb.Database.load_bar_data()` 读 `_overview.json` + Parquet → `BarData`（时区 `Asia/Shanghai`，`replace(tzinfo=DB_TZ)` 不依赖本机时区）
   - 工具/分析：`quant_api.py` → `datalake.query_bars()`（DuckDB 查 Parquet）
3. **实时行情**：`datacatalog.quotes()` 东财/新浪实时快照（磁盘缓存 15 秒），失败回退数据湖最近两日收盘。

## 设计取舍

- **数据全存 Parquet**：列式压缩（1m 约 16–20 B/行），DuckDB 直接查询，无需数据库服务/账号。
- **vnpy_duckdb 只读**：不实现写入（写数据统一走 `datalake`），接口语义对齐 `vnpy_postgresql`（含时区处理、`get_bar_overview`）。
- **pi 扩展用网页卡片（web card）**：不 fork pi-web，使用官方 `pi-web/v1/claim-ui` 钩子在右侧标签页绘制面板（`placement: "panel"`）；升级 pi-web 不破坏插件。
- **AI 工具薄封装**：`market_*` 等工具只是 `scripts/quant_api.py` 的 JSON/文本入口，CLI 可直接复用与调试。
