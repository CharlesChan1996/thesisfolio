"""数据导入 CLI（AKShare 免 Key，全部落盘为 Parquet）

用法：
  python scripts/data_import.py list
  python scripts/data_import.py status
  python scripts/data_import.py import --market futures --symbols RB0,I0,JM0 --interval d --start 2020-01-01
  python scripts/data_import.py import --market stock  --symbols 600519,000001 --interval d --adjust qfq
  python scripts/data_import.py import --market index  --symbols 000300,000905 --interval d
  python scripts/data_import.py import --market etf    --symbols 510300 --interval d
  python scripts/data_import.py update
  python scripts/data_import.py file --path my.csv --symbol MY --exchange CUSTOM --interval d
"""
from __future__ import annotations

import argparse
import json
import sys
from datetime import datetime, timedelta
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from quantstudio import datacatalog as cat  # noqa: E402
from quantstudio import datalake  # noqa: E402

MARKET_LABELS = {"futures": "期货", "stock": "A股", "index": "指数", "etf": "ETF", "custom": "本地/自定义"}


def exchange_for(market: str, symbol: str) -> str:
    if market == "futures":
        return cat.futures_exchange(symbol)
    if market == "stock":
        return cat.stock_exchange(symbol)
    if market == "index":
        return cat.index_exchange(symbol)
    if market == "etf":
        return "SSE" if str(symbol).startswith("5") else "SZSE"
    return "CUSTOM"


def fetch(market: str, symbol: str, interval: str, start: str | None, end: str | None, adjust: str) -> pd.DataFrame:
    period = interval[:-1] if interval.endswith("m") else ""
    if market == "futures":
        if interval == "d":
            return cat.fetch_futures_daily(symbol, start, end)
        return cat.fetch_futures_minute(symbol, period, start, end)
    if market == "stock":
        if interval == "d":
            return cat.fetch_stock_daily(symbol, start, end, adjust)
        return cat.fetch_stock_minute(symbol, period, start, end, adjust)
    if market == "index":
        return cat.fetch_index_daily(symbol, start, end)
    if market == "etf":
        return cat.fetch_etf_daily(symbol, start, end, adjust)
    raise ValueError(f"不支持的市场：{market}")


def do_import(market: str, symbols: list[str], interval: str = "d", start: str | None = None,
              end: str | None = None, adjust: str = "", log=print, replace: bool = False) -> list[dict]:
    results = []
    for sym in symbols:
        sym = sym.strip()
        if not sym:
            continue
        try:
            log(f"[下载] {MARKET_LABELS.get(market, market)} {sym} {interval} ...")
            df = fetch(market, sym, interval, start, end, adjust)
            if df is None or not len(df):
                log(f"[空]   {sym} 没有返回数据")
                results.append(dict(symbol=sym, ok=False, error="empty"))
                continue
            ex = exchange_for(market, sym)
            requested_adj = adjust if market in ("stock", "etf") else ""
            actual_adj = str(df["adj"].iloc[0]) if "adj" in df.columns and len(df) else requested_adj
            existing_adj = datalake.dataset_adjust(sym, ex, interval)
            if requested_adj and actual_adj != requested_adj:
                if existing_adj:
                    log(f"[失败] {sym} 请求 {requested_adj}，但数据源回退为不复权；拒绝覆盖已有复权数据")
                    results.append(dict(symbol=sym, ok=False, error=f"adjust fallback: {requested_adj}->none"))
                    continue
                log(f"[提示] {sym} 请求 {requested_adj}，数据源回退为不复权，元数据按不复权记录")
            # 复权序列必须全量替换，不能与旧数据合并（复权因子会随时间变化）
            effective_replace = bool(replace or (requested_adj and actual_adj == requested_adj))
            entry = datalake.write_bars(df, symbol=sym, exchange=ex, interval=interval, market=market,
                                        source="akshare", adjust=actual_adj, replace=effective_replace)
            log(f"[ OK ] {sym}.{ex} {entry['count']} 行  {entry['start'][:10]} ~ {entry['end'][:10]}")
            results.append({**entry, "ok": True})
        except Exception as e:  # 单个失败不影响其它品种
            log(f"[失败] {sym}: {type(e).__name__}: {str(e)[:200]}")
            results.append(dict(symbol=sym, ok=False, error=f"{type(e).__name__}: {e}"))
    return results


def do_update(log=print) -> list[dict]:
    entries = datalake.load_overview()
    if not entries:
        log("数据湖为空，请先运行数据导入向导或 data_import.py import。")
        return []
    results = []
    for e in entries:
        market, sym, interval = e.get("market", ""), e["symbol"], e["interval"]
        if market not in ("futures", "stock", "index", "etf"):
            log(f"[跳过] {sym} ({market} {interval})：非 AKShare 数据源")
            continue
        last = pd.Timestamp(e["end"])
        adj = e.get("adj") if "adj" in e else datalake.dataset_adjust(sym, e.get("exchange", ""), interval)
        adj = adj or ""
        if adj and interval != "d":
            log(f"[跳过] {sym} {interval}：复权分钟线不支持增量更新，请重新 import --replace")
            results.append(dict(symbol=sym, ok=False, error="adjusted minute update unsupported"))
            continue
        # 复权日线：前/后复权因子会变化，必须从起点全量重取并替换，不能追加合并；
        # 不复权日线：从 last-5 天开始重取合并；分钟线：取源站最近数据合并。
        replace = bool(adj)
        if replace:
            start = pd.Timestamp(e["start"]).strftime("%Y-%m-%d")
        elif interval == "d":
            start = (last - timedelta(days=5)).strftime("%Y-%m-%d")
        else:
            start = None
        try:
            log(f"[更新] {sym} {interval}{'（复权全量重取）' if replace else ''} ...")
            df = fetch(market, sym, interval, start, None, adj)
            if df is None or not len(df):
                log(f"[空]   {sym} 未返回新数据")
                results.append(dict(symbol=sym, ok=False, error="empty"))
                continue
            actual_adj = str(df["adj"].iloc[0]) if "adj" in df.columns and len(df) else ""
            if adj and actual_adj != adj:
                log(f"[失败] {sym} 请求 {adj}，但数据源回退为不复权；拒绝覆盖已有复权数据")
                results.append(dict(symbol=sym, ok=False, error=f"adjust fallback: {adj}->{actual_adj or 'none'}"))
                continue
            ex = e.get("exchange") or exchange_for(market, sym)
            entry = datalake.write_bars(df, symbol=sym, exchange=ex, interval=interval, market=market,
                                        source=e.get("source", "akshare"), adjust=actual_adj, replace=replace)
            log(f"[ OK ] {sym} {entry['count']} 行 至 {entry['end'][:16]}")
            results.append({**entry, "ok": True})
        except Exception as ex2:
            log(f"[失败] {sym}: {type(ex2).__name__}: {str(ex2)[:160]}")
            results.append(dict(symbol=sym, ok=False, error=str(ex2)))
    return results


_COL_ALIASES = {
    "datetime": ["datetime", "date", "time", "timestamp", "日期", "时间", "交易日期"],
    "open_price": ["open", "open_price", "开盘", "开盘价"],
    "high_price": ["high", "high_price", "最高", "最高价"],
    "low_price": ["low", "low_price", "最低", "最低价"],
    "close_price": ["close", "close_price", "收盘", "收盘价"],
    "volume": ["volume", "vol", "成交量"],
    "turnover": ["turnover", "amount", "成交额", "成交金额"],
    "open_interest": ["open_interest", "hold", "oi", "持仓", "持仓量"],
}


def import_file(path: str, symbol: str, exchange: str = "CUSTOM", interval: str = "d",
                market: str = "custom", log=print) -> dict:
    p = Path(path)
    if not p.exists():
        raise FileNotFoundError(path)
    if p.suffix.lower() in (".xlsx", ".xls"):
        df0 = pd.read_excel(p)
    else:
        try:
            df0 = pd.read_csv(p, encoding="utf-8-sig")
        except UnicodeDecodeError:
            df0 = pd.read_csv(p, encoding="gbk")
    lower = {str(c).strip().lower(): c for c in df0.columns}
    raw = {str(c).strip(): c for c in df0.columns}
    mapping = {}
    for target, aliases in _COL_ALIASES.items():
        for a in aliases:
            if a.lower() in lower:
                mapping[target] = lower[a.lower()]
                break
            if a in raw:
                mapping[target] = raw[a]
                break
    missing = [k for k in ("datetime", "open_price", "high_price", "low_price", "close_price") if k not in mapping]
    if missing:
        raise ValueError(f"缺少列：{missing}；可用列名示例：date, open, high, low, close, volume, amount/成交额, open_interest/持仓")
    df = pd.DataFrame({k: df0[v] for k, v in mapping.items()})
    for k in ("volume", "turnover", "open_interest"):
        if k not in df.columns:
            df[k] = 0.0
    df["datetime"] = pd.to_datetime(df["datetime"])
    entry = datalake.write_bars(df, symbol=symbol, exchange=exchange, interval=interval, market=market,
                                source="file", adjust="", replace=True)
    log(f"[ OK ] 本地文件 -> {symbol}.{exchange} {interval}: {entry['count']} 行  {entry['start'][:10]} ~ {entry['end'][:10]}")
    return entry


def cmd_status(log=print) -> list[dict]:
    rows = datalake.summary()
    if not rows:
        log("数据湖为空（data/bars 下暂无数据）。请运行「数据导入向导.cmd」或 data_import.py import。")
        return rows
    log(f"{'市场':<8}{'代码':<12}{'交易所':<8}{'周期':<6}{'行数':>9}  {'起':<10}  {'止':<16}")
    for r in rows:
        log(f"{MARKET_LABELS.get(r['market'], r['market']):<8}{r['symbol']:<12}{r['exchange']:<8}{r['interval']:<6}"
            f"{r['count']:>9}  {r['start'][:10]:<10}  {r['end'][:16]}")
    return rows


def main(argv=None):
    ap = argparse.ArgumentParser(description="QuantStudio 数据导入（AKShare → Parquet）")
    sub = ap.add_subparsers(dest="cmd")

    sub.add_parser("list", help="列出可用市场/品种/周期")
    sub.add_parser("status", help="查看数据湖状态")

    p_imp = sub.add_parser("import", help="导入/下载数据")
    p_imp.add_argument("--market", required=True, choices=["futures", "stock", "index", "etf"])
    p_imp.add_argument("--symbols", required=True, help="逗号分隔，如 RB0,I0,600519,000300")
    p_imp.add_argument("--interval", default="d", choices=["d", "1m", "5m", "15m", "30m", "60m"])
    p_imp.add_argument("--start", default=None, help="YYYY-MM-DD")
    p_imp.add_argument("--end", default=None, help="YYYY-MM-DD")
    p_imp.add_argument("--adjust", default="qfq", choices=["", "none", "qfq", "hfq"])
    p_imp.add_argument("--replace", action="store_true", help="覆盖已有数据而不是合并")

    sub.add_parser("update", help="对数据湖已有数据集增量更新")

    p_file = sub.add_parser("file", help="导入本地 CSV/Excel 为 Parquet")
    p_file.add_argument("--path", required=True)
    p_file.add_argument("--symbol", required=True)
    p_file.add_argument("--exchange", default="CUSTOM")
    p_file.add_argument("--interval", default="d")

    a = ap.parse_args(argv)
    if a.cmd == "list":
        print("市场：futures 期货 / stock A股 / index 指数 / etf ETF")
        print("\n期货主力连续（节选）：")
        for it in cat.futures_main_list(refresh=True):
            print(f"  {it['symbol']:<6}{it['exchange']:<7}{it['name']}")
        print("\n常用指数：")
        for c, n, e in cat.INDEX_DEFAULTS:
            print(f"  {c:<8}{e:<6}{n}")
        print("\n常用 ETF：")
        for c, n, e in cat.ETF_DEFAULTS:
            print(f"  {c:<8}{e:<6}{n}")
        return 0
    if a.cmd == "status":
        cmd_status()
        return 0
    if a.cmd == "import":
        syms = [s for s in a.symbols.replace("，", ",").split(",") if s.strip()]
        res = do_import(a.market, syms, a.interval, a.start, a.end, "" if a.adjust == "none" else a.adjust, replace=a.replace)
        return 0 if any(r.get("ok") for r in res) else 1
    if a.cmd == "update":
        do_update()
        return 0
    if a.cmd == "file":
        import_file(a.path, a.symbol, a.exchange, a.interval)
        return 0
    ap.print_help()
    return 0


if __name__ == "__main__":
    sys.exit(main())
