"""数据导入 CLI（AKShare 免 Key，全部落盘为 Parquet）

用法：
  python scripts/data_import.py list
  python scripts/data_import.py status
  python scripts/data_import.py import --market futures --symbols RB0,I0,JM0 --interval d --start 2020-01-01
  python scripts/data_import.py import --market stock  --symbols 600519,000001 --interval d --adjust qfq
  python scripts/data_import.py import --market index  --symbols 000300,000905 --interval d
  python scripts/data_import.py import --market etf    --symbols 510300 --interval d
  python scripts/data_import.py update
  python scripts/data_import.py ensure --config configs/examples/sma_1m.toml [--update]
  python scripts/data_import.py file --path my.csv --symbol MY --exchange CUSTOM --interval d
  python scripts/data_import.py fetch 豆粕 600519            # 单个/批量同一路径，默认近一年日线
  python scripts/data_import.py fetch --stdin               # 粘贴多行（中文名/代码混排）
  python scripts/data_import.py fetch --watchlist --update  # 只更新已有自选，不全库下载
  python scripts/data_import.py fetch --file list.txt       # 标的清单文件；OHLC 文件加 --symbol 走旧导入
  python scripts/data_import.py fetch 000001 --choice 000001=stock   # 冲突项补选
  python scripts/data_import.py export M0 --exchange DCE --out m0.csv  # 导出带口径 CSV
"""
from __future__ import annotations

import argparse
import sys
from datetime import datetime, timedelta
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from thesisfolio import datacatalog as cat  # noqa: E402
from thesisfolio import dataflow  # noqa: E402
from thesisfolio import datalake  # noqa: E402
from thesisfolio.config import load_backtest_config  # noqa: E402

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
            actual_source = str(df["source"].iloc[0]) if "source" in df.columns and len(df) else "akshare"
            entry = datalake.write_bars(df, symbol=sym, exchange=ex, interval=interval, market=market,
                                        source=actual_source, adjust=actual_adj, replace=effective_replace)
            log(f"[ OK ] {sym}.{ex} 成功 {entry['count']} 行  {entry['start'][:10]} ~ {entry['end'][:10]}"
                f"（来源 {entry['source']}，拒收 {entry.get('rejected_count', 0)} 根；位置 {entry.get('location', '')}）")
            results.append({**entry, "ok": True})
        except Exception as e:  # 单个失败不影响其它品种
            log(f"[失败] {sym}: {type(e).__name__}: {str(e)[:200]}")
            results.append(dict(symbol=sym, ok=False, error=f"{type(e).__name__}: {e}"))
    return results


def do_update(log=print, only: set[tuple[str, str, str]] | None = None) -> list[dict]:
    entries = datalake.load_overview()
    if not entries:
        log("数据湖为空，请先运行数据导入向导或 data_import.py import。")
        return []
    if only is not None:
        entries = [e for e in entries
                   if (e.get("symbol"), e.get("exchange"), e.get("interval")) in only]
        if not entries:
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
            actual_source = str(df["source"].iloc[0]) if "source" in df.columns and len(df) else e.get("source", "akshare")
            entry = datalake.write_bars(df, symbol=sym, exchange=ex, interval=interval, market=market,
                                        source=actual_source, adjust=actual_adj, replace=replace)
            log(f"[ OK ] {sym} 成功 {entry['count']} 行 {entry['start'][:10]} ~ {entry['end'][:16]}"
                f"（来源 {entry['source']}，拒收 {entry.get('rejected_count', 0)} 根；位置 {entry.get('location', '')}）")
            results.append({**entry, "ok": True})
        except Exception as ex2:
            log(f"[失败] {sym}: {type(ex2).__name__}: {str(ex2)[:160]}"
                f"；保留上次成功 {e.get('count')} 行至 {str(e.get('end'))[:10]}"
                f"（取得于 {e.get('fetched_at')}）")
            results.append(dict(symbol=sym, ok=False, error=str(ex2)))
    return results


def ensure_config(config_path: str, update: bool = False, log=print) -> list[dict]:
    """按回测配置检查数据覆盖：缺则下载，已覆盖则跳过；update=True 时对已覆盖数据集增量更新。"""
    cfg = load_backtest_config(config_path)
    if cfg.data_source != "db":
        msg = f"data.source={cfg.data_source} 不是数据湖，无法自动补齐；请自行准备 continuous 数据"
        log(f"[失败] {cfg.name}: {msg}")
        return [dict(config=cfg.name, ok=False, error=msg)]

    entries = datalake.load_overview()
    reqs = dataflow.config_requirements(cfg, entries)
    results: list[dict] = []
    pending_update: list[dict] = []

    for req in reqs:
        entries = datalake.load_overview()
        status = dataflow.assess_requirement(req, entries)
        if status["status"] == "unsupported":
            reason = "; ".join(status["reasons"])
            log(f"[不支持] {cfg.name} {req['vt_symbol']} {req['interval']}：{reason}")
            results.append(dict(config=cfg.name, vt_symbol=req["vt_symbol"], action="check", ok=False, error=reason))
            continue
        if status["status"] in ("ok", "unknown"):
            # unknown=覆盖待核对：端点齐但中间/日历无法核对，重下载也解决不了，
            # 跳过但如实标注，不声称覆盖完整（0.4.3-03）
            e = status["existing"]
            label = "已覆盖" if status["status"] == "ok" else "覆盖待核对"
            if update:
                pending_update.append(req)
                log(f"[检查] {req['vt_symbol']} {req['interval']} {label}，稍后增量更新")
            else:
                log(f"[跳过] {req['vt_symbol']} {req['interval']} {label}（{e.get('start', '')[:10]} ~ {e.get('end', '')[:16]}）")
                results.append(dict(config=cfg.name, vt_symbol=req["vt_symbol"], action="skip", ok=True,
                                    coverage_status=status["status"], coverage_label=label,
                                    **{k: e.get(k) for k in ("symbol", "exchange", "interval", "market", "source", "adj", "count", "start", "end")}))
            continue

        existing = status.get("existing") or dataflow.find_entry(entries, req["symbol"], req["exchange"], req["interval"])
        requested_start = req["start"].strftime("%Y-%m-%d") if req.get("start") else None
        requested_end = req["end"].strftime("%Y-%m-%d") if req.get("end") else None
        fetch_start = requested_start
        if status["status"] == "partial" and existing:
            if req.get("start") and not dataflow._start_covered(existing.get("start", ""), req["start"], req["interval"]):
                fetch_start = requested_start
            elif req.get("adjust"):
                # 复权序列必须从最早历史全量重取，避免因子变化造成断层
                fetch_start = pd.Timestamp(existing["start"]).strftime("%Y-%m-%d")
            else:
                # 不复权只补末端窗口，合并去重即可
                fetch_start = (pd.Timestamp(existing["end"]) - pd.Timedelta(days=2)).strftime("%Y-%m-%d")

        log(f"[补齐] {req['vt_symbol']} {req['interval']}（{status['status']}：{'; '.join(status['reasons'])}）")
        res = do_import(req["market"], [req["symbol"]], interval=req["interval"],
                        start=fetch_start, end=requested_end, adjust=req["adjust"], log=log)
        got = res[0] if res else dict(ok=False, error="no result")
        if not got.get("ok"):
            results.append(dict(config=cfg.name, vt_symbol=req["vt_symbol"], action="fetch", ok=False,
                                error=got.get("error", "fetch failed")))
            continue
        after = dataflow.assess_requirement(req, datalake.load_overview())
        if after["status"] == "unknown":
            # 下载成功但覆盖待核对（日历未知）：如实标注，不冒充完整
            results.append(dict(config=cfg.name, vt_symbol=req["vt_symbol"], action="fetch", ok=True,
                                coverage_status="unknown", coverage_label="覆盖待核对",
                                **{k: got.get(k) for k in ("count", "start", "end")}))
        elif after["status"] != "ok":
            reason = "; ".join(after["reasons"])
            log(f"[未覆盖] {req['vt_symbol']} {req['interval']} 下载后仍不足：{reason}")
            results.append(dict(config=cfg.name, vt_symbol=req["vt_symbol"], action="fetch", ok=False,
                                error=reason, **{k: got.get(k) for k in ("count", "start", "end")}))
        else:
            results.append(dict(config=cfg.name, vt_symbol=req["vt_symbol"], action="fetch", ok=True,
                                **{k: got.get(k) for k in ("symbol", "exchange", "interval", "market", "source", "adj", "count", "start", "end")}))

    if pending_update:
        targets = {(r["symbol"], r["exchange"], r["interval"]) for r in pending_update}
        upd = do_update(log=log, only=targets)
        by_key = {(r.get("symbol"), r.get("exchange"), r.get("interval")): r for r in upd}
        for req in pending_update:
            key = (req["symbol"], req["exchange"], req["interval"])
            got = by_key.get(key)
            if got is None:
                log(f"[跳过] {req['vt_symbol']} {req['interval']} 不需要更新")
                results.append(dict(config=cfg.name, vt_symbol=req["vt_symbol"], action="update",
                                    ok=False, error="update skipped (unsupported source)"))
            else:
                results.append(dict(config=cfg.name, vt_symbol=req["vt_symbol"], action="update", **got))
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
    log(f"[ OK ] 本地文件 -> {symbol}.{exchange} {interval}: 成功 {entry['count']} 行  "
        f"{entry['start'][:10]} ~ {entry['end'][:10]}"
        f"（拒收 {entry.get('rejected_count', 0)} 根；位置 {entry.get('location', '')}）")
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


def cmd_fetch(a, log=print) -> int:
    """0.4.3-04 统一取数：中文名/代码/粘贴多行/自选/清单文件共用 unified_fetch。"""
    import json as _json

    from thesisfolio import unified_fetch

    inputs: list[str] = list(a.inputs or [])
    if a.stdin:
        inputs.append(sys.stdin.read())
    watchlist = None
    if a.watchlist:
        wf = datalake.DATA_DIR / "watchlist.json"
        try:
            watchlist = _json.loads(wf.read_text(encoding="utf-8")) if wf.exists() else []
        except Exception as e:
            log(f"[失败] 自选文件读不了：{wf}（{e}）")
            return 1
        if not watchlist:
            log("[提示] 自选为空（data/watchlist.json 无条目）")
    if a.file and not Path(a.file).exists():
        log(f"[失败] 文件不存在：{a.file}")
        return 1
    if a.file:
        if unified_fetch.is_ohlc_file(a.file):
            if not a.symbol:
                log("[失败] OHLC 数据文件需 --symbol 指定标的（旧文件导入）")
                return 1
            import_file(a.file, a.symbol, a.exchange, a.interval or "d", log=log)
            return 0
        inputs += unified_fetch.parse_symbol_file(a.file)
    if not inputs and not watchlist:
        log("[失败] 没有输入：给中文名/代码，或 --stdin / --watchlist / --file")
        return 1
    selections = {}
    for choice in a.choice or []:
        if "=" in choice:
            k, v = choice.split("=", 1)
            selections[k.strip()] = v.strip()
    res = unified_fetch.fetch_inputs(
        inputs, fetch, watchlist=watchlist, selections=selections or None,
        interval=a.interval, start=a.start, end=a.end,
        adjust=None if a.adjust is None else ("" if a.adjust == "none" else a.adjust),
        update=a.update)
    for item in res["items"]:
        ident = item.get("identity") or {}
        label = ident.get("vt_symbol") or item["raw"]
        if item.get("ok"):
            tag = "本地" if item["action"] == "local" else " OK "
            fb = item.get("feedback") or {}
            gaps = fb.get("gaps") or {}
            gap_text = (f"，缺口 {gaps['missing_count']}（{gaps.get('label', '')}）"
                        if gaps.get("missing_count") else "")
            rejected = fb.get("rejected") or item.get("rejected") or []
            rej_text = ""
            if rejected:
                detail = "、".join(f"{r['reason']} {r['count']}" for r in rejected)
                rej_text = f"，拒收 {sum(r['count'] for r in rejected)} 根（{detail}）"
            log(f"[{tag}] {label} {item['interval']} 成功 {fb.get('count', item.get('count'))} 行 "
                f"{str(fb.get('actual_start') or item.get('start'))[:10]} ~ "
                f"{str(fb.get('actual_end') or item.get('end'))[:10]}"
                f"（来源 {fb.get('source') or item.get('source')}{gap_text}{rej_text}；"
                f"位置 {fb.get('location', '')}）")
        elif item["status"] == "needs_choice":
            opts = "、".join(f"{c['market']}:{c['symbol']}（{c['name']}）"
                              for c in item["candidates"])
            log(f"[待选] {item['raw']} 有多个含义：{opts}；"
                f"补选示例 --choice {item['raw']}={item['candidates'][0]['market']}")
        else:
            last = item.get("last_success") or {}
            keep = (f"；保留上次成功 {last.get('count')} 行 "
                    f"{str(last.get('actual_start'))[:10]} ~ "
                    f"{str(last.get('actual_end'))[:10]}"
                    f"（来源 {last.get('source')}，取得于 {last.get('fetched_at')}）"
                    if last else "")
            log(f"[失败] {label} {item['interval']}：{item.get('error')}{keep}")
    log(f"成功 {res['ok']}/{len(res['items'])} 项"
        + ("，已成功项可直接查看" if res["viewable"] and res["failed"] else ""))
    if res["failed"]:
        retry = " ".join(i["raw"] for i in res["failed"])
        log(f"只重试失败项：python scripts/data_import.py fetch {retry}")
    return 0 if res["viewable"] else 1


def cmd_export(a, log=print) -> int:
    """0.4.3-05 导出带口径 CSV，并打印真实反馈摘要。"""
    from thesisfolio import result_feedback
    try:
        res = result_feedback.export_csv(
            a.symbol, a.exchange, a.interval, start=a.start, end=a.end,
            path=a.out)
    except Exception as e:
        log(f"[失败] 导出 {a.symbol}：{type(e).__name__}: {e}")
        return 1
    fb = res["feedback"]
    log(f"[ OK ] {fb['vt_symbol']} {a.interval} 成功 {res['count']} 行 "
        f"{str(res['actual_start'])[:10]} ~ {str(res['actual_end'])[:10]}"
        f"（来源 {res['source']}，缺口 {fb['gaps']['missing_count']}；"
        f"数据位置 {fb['location']}）")
    if res["path"]:
        log(f"CSV 已导出：{res['path']}")
    else:
        log(res["csv"])
    return 0


def main(argv=None):
    ap = argparse.ArgumentParser(description="thesisfolio 数据导入（AKShare → Parquet）")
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

    p_ensure = sub.add_parser("ensure", help="按回测配置检查并补齐数据（已覆盖则跳过）")
    p_ensure.add_argument("--config", required=True, help="回测配置名或 toml 路径")
    p_ensure.add_argument("--update", action="store_true", help="已覆盖的数据集也做增量更新")

    p_file = sub.add_parser("file", help="导入本地 CSV/Excel 为 Parquet")
    p_file.add_argument("--path", required=True)
    p_file.add_argument("--symbol", required=True)
    p_file.add_argument("--exchange", default="CUSTOM")
    p_file.add_argument("--interval", default="d")

    p_fetch = sub.add_parser("fetch", help="统一取数：中文名/代码/多行/自选/清单文件，默认近一年日线，先查本地按需补缺")
    p_fetch.add_argument("inputs", nargs="*", help="中文名或代码，如 豆粕 M0 600519")
    p_fetch.add_argument("--stdin", action="store_true", help="从标准输入粘贴多行")
    p_fetch.add_argument("--watchlist", action="store_true", help="取已有自选（data/watchlist.json）")
    p_fetch.add_argument("--file", default=None, help="标的清单文件，或 OHLC 数据文件（需 --symbol）")
    p_fetch.add_argument("--symbol", default=None, help="OHLC 文件的标的代码")
    p_fetch.add_argument("--exchange", default="CUSTOM", help="OHLC 文件的交易所")
    p_fetch.add_argument("--interval", default=None, choices=["d", "1m", "5m", "15m", "30m", "60m"])
    p_fetch.add_argument("--start", default=None, help="YYYY-MM-DD（默认近一年）")
    p_fetch.add_argument("--end", default=None, help="YYYY-MM-DD（默认今天）")
    p_fetch.add_argument("--adjust", default=None, choices=["", "none", "qfq", "hfq"],
                         help="默认沿用已有数据集口径，股票/ETF 日线默认 qfq")
    p_fetch.add_argument("--update", action="store_true", help="只更新本次已选项，不全库下载")
    p_fetch.add_argument("--choice", action="append", default=None,
                         help="冲突项补选，如 --choice 000001=stock")

    p_export = sub.add_parser("export", help="导出带口径 CSV（口径/来源/缺口/版本/摘要在文件头）")
    p_export.add_argument("symbol", help="标的代码，如 M0 / 600519")
    p_export.add_argument("--exchange", default=None, help="交易所，如 DCE / SSE")
    p_export.add_argument("--interval", default="d", choices=["d", "1m", "5m", "15m", "30m", "60m"])
    p_export.add_argument("--start", default=None, help="YYYY-MM-DD")
    p_export.add_argument("--end", default=None, help="YYYY-MM-DD")
    p_export.add_argument("--out", default=None, help="CSV 输出路径；不给则打印到 stdout")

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
    if a.cmd == "ensure":
        try:
            res = ensure_config(a.config, update=a.update)
        except Exception as e:
            print(f"[失败] ensure: {type(e).__name__}: {e}")
            return 1
        return 0 if res and all(r.get("ok") for r in res) else 1
    if a.cmd == "file":
        import_file(a.path, a.symbol, a.exchange, a.interval)
        return 0
    if a.cmd == "fetch":
        return cmd_fetch(a)
    if a.cmd == "export":
        return cmd_export(a)
    ap.print_help()
    return 0


if __name__ == "__main__":
    sys.exit(main())
