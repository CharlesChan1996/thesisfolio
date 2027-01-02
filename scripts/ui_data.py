"""工作台 UI 数据接口（v0.4.0）：为 pi-web 右侧多 Tab 面板提供纯 JSON。

用法：
  python scripts/ui_data.py today
  python scripts/ui_data.py watchlist
  python scripts/ui_data.py research
  python scripts/ui_data.py notes
  python scripts/ui_data.py news [--kind news] [--query 焦煤] [--limit 50]
  python scripts/ui_data.py review
  python scripts/ui_data.py data
  python scripts/ui_data.py kline JM0 [--interval d] [--limit 120]
  python scripts/ui_data.py detail --type thesis --id TH-0001

所有数字来自本地数据湖或 research.db；缺失返回空/`-`，不编造。
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from thesisfolio import datacatalog as cat  # noqa: E402
from thesisfolio import datalake, market_chart, paths, result_feedback  # noqa: E402
from thesisfolio.research_store import ResearchStore, normalize_dt, now_iso  # noqa: E402

WATCHLIST_FILE = lambda: datalake.DATA_DIR / "watchlist.json"  # noqa: E731
_NEWS_KINDS = ("news", "announcement", "macro", "weather", "market", "position", "fundamental")
_INDEX_CODES = {c for c, _, _ in cat.INDEX_DEFAULTS}


def _qualified_code(entry) -> str:
    """自选条目带 market/exchange 时保留消歧信息：裸代码有歧义才加市场
    前缀（stock:000001），无歧义代码保持原样，不丢已有选择。"""
    if not isinstance(entry, dict):
        return str(entry).strip()
    code = str(entry.get("code") or entry.get("symbol") or "").strip()
    if not code or ":" in code or "." in code:
        return code
    market, exchange = entry.get("market"), entry.get("exchange")
    identity = entry.get("identity") if isinstance(entry.get("identity"), dict) else {}
    market = market or identity.get("market")
    exchange = exchange or identity.get("exchange")
    if not market and not exchange:
        return code
    from thesisfolio.symbol_identity import AmbiguousSymbolError, resolve_symbol
    try:
        resolve_symbol(code)
        return code  # 裸代码本身无歧义
    except AmbiguousSymbolError:
        try:
            ident = resolve_symbol(code, market=market, exchange=exchange)
        except Exception:
            return code
        prefix = "idx" if ident.market == "index" else ident.market
        return f"{prefix}:{ident.symbol}"
    except Exception:
        return code


def _watchlist_codes() -> list[str]:
    f = WATCHLIST_FILE()
    if not f.exists():
        return []
    try:
        data = json.loads(f.read_text(encoding="utf-8"))
        if isinstance(data, list):
            out = []
            for x in data:
                code = _qualified_code(x)
                if code and code not in out:
                    out.append(code)
            return out
    except Exception:
        pass
    return []


def _market_of(code: str) -> str:
    c = str(code).strip()
    if c.isdigit() and len(c) == 6:
        if c in _INDEX_CODES:
            return "index"
        if c.startswith(("51", "56", "58", "15", "16")):
            return "etf"
        return "stock"
    return "futures"


def _spark(code: str, limit: int = 20) -> list[float]:
    # 经统一身份选唯一数据集；同号多份未消歧时不混读，返回空
    candidates = [str(code)]
    if str(code).isalpha():  # 期货品种如 JM -> JM0（主连）
        candidates.append(str(code).upper() + "0")
    for sym in candidates:
        try:
            selected = result_feedback.select_dataset(sym, "d")
            entry = selected["entry"]
            if selected["needs_choice"] or entry is None:
                continue
            df = datalake.query_bars(
                symbol=entry["symbol"], interval="d",
                exchange=entry.get("exchange") or None,
                market=entry.get("market") or None)
            if df is not None and len(df):
                return [round(float(x), 4)
                        for x in df["close_price"].tail(limit).tolist()]
        except Exception:
            continue
    return []


def _quote_row(code: str, pool: dict | None = None, spark: bool = True) -> dict:
    q = None
    if pool:
        q = pool.get(code) or pool.get(code.upper())
    if q is None:
        try:
            qs = cat.quotes([code])
            q = qs[0] if qs else None
        except Exception:
            q = None
    q = q or {}
    price = q.get("price", 0.0) or 0.0
    change_pct = q.get("change_pct")
    name = q.get("name") or code
    row = {
        "code": code, "symbol": code, "name": name,
        "market": "ambiguous" if q.get("needs_choice") else _market_of(
            code.split(":", 1)[-1].split(".", 1)[0]),
        "price": price if price else None,
        "change": q.get("change"), "change_pct": change_pct,
        "source": q.get("source") or "none", "time": q.get("time") or "",
        "needs_choice": bool(q.get("needs_choice")),
        "candidates": q.get("candidates") or [],
    }
    if ":" in code:  # stock:000001 / idx:000001 已消歧，市场按前缀
        row["market"] = {"idx": "index"}.get(
            code.split(":", 1)[0].lower(), code.split(":", 1)[0].lower())
    if spark and price:
        row["spark"] = _spark(code)
    return row


def _market_rows(codes: list[str], spark: bool = True) -> list[dict]:
    rows = []
    # 一次批量取 quote，避免多次请求
    pool = {}
    try:
        for q in cat.quotes(codes):
            if q.get("code"):
                pool[str(q["code"])] = q
                pool[str(q["code"]).upper()] = q
    except Exception:
        pass
    for code in codes:
        rows.append(_quote_row(code, pool, spark))
    return rows


def _active_symbols(store: ResearchStore) -> list[str]:
    out = []
    for t in store.list_theses(status="active", limit=100):
        if t.get("symbol"):
            s = str(t["symbol"]).strip()
            if s and s not in out:
                out.append(s)
    return out


def _today_codes(store: ResearchStore) -> list[str]:
    codes = []
    for c in _watchlist_codes() + _active_symbols(store):
        if c and c not in codes:
            codes.append(c)
    return codes


def _timeline_cards(store: ResearchStore, limit: int = 15) -> list[dict]:
    cards: list[dict] = []
    for o in store._rows("SELECT * FROM observation ORDER BY COALESCE(published_at, first_seen_at) DESC LIMIT ?", (limit,)):
        k = o.get("kind") or "news"
        cards.append({
            "kind": "observation", "id": o["id"], "pill": {"news": "新闻", "announcement": "公告", "macro": "宏观",
                "weather": "天气", "market": "行情", "position": "持仓", "fundamental": "产业", "note": "笔记"}.get(k, k),
            "title": o.get("title") or "", "at": o.get("published_at") or o.get("first_seen_at") or "",
            "status": k, "action": {"label": "查看原文", "type": "observation", "target": o["id"]},
        })
    for e in store.list_events(limit=limit):
        cards.append({
            "kind": "event", "id": e["id"], "pill": "事件", "title": e.get("title") or "",
            "at": e.get("updated_at") or e.get("first_seen_at") or "", "status": e.get("status") or "",
            "action": {"label": "查看证据", "type": "event", "target": e["id"]},
        })
    for t in store.list_theses(limit=limit):
        cards.append({
            "kind": "thesis", "id": t["id"], "pill": "观点", "title": t.get("title") or "",
            "at": t.get("updated_at") or t.get("created_at") or "",
            "status": t.get("status") or "", "confidence": t.get("confidence"),
            "action": {"label": "查看版本历史", "type": "thesis", "target": t["id"]},
        })
    for o in store.list_outcomes(limit=limit):
        hit = o.get("direction_hit")
        label = o.get("verification_label") or "待核对"
        cards.append({
            "kind": "review", "id": o["id"], "pill": "复盘",
            "title": (f"{label} 1 条预测：方向{'命中' if hit else '未命中'}"
                      if hit is not None else f"{label} 1 条预测"),
            "at": o.get("settled_at") or "",
            "status": o.get("verification_status") or "pending_review",
            "action": {"label": "查看结算详情", "type": "outcome", "target": o.get("prediction_id")},
        })
    # 关联 prior 版本变化，供 UI 显示（有版本时使用最新两版）
    cards.sort(key=lambda c: str(c.get("at") or ""), reverse=True)
    return cards[:limit]


def get_today(store: ResearchStore) -> dict:
    codes = _today_codes(store)
    market = _market_rows(codes[:8], spark=True) if codes else []
    due = store.due()
    due_theses = [dict(t, pill="观点") for t in due.get("theses", [])]
    due_predictions = [dict(p, pill="预测") for p in due.get("predictions", [])]
    events = store.list_events(limit=10)
    return {
        "updated_at": now_iso(), "codes": codes, "market": market,
        "due_theses": due_theses, "due_predictions": due_predictions,
        "events": events, "recent_timeline": _timeline_cards(store, 15),
        "counts": {"due_theses": len(due_theses), "due_predictions": len(due_predictions),
                   "events": len(events), "unread": 0},
    }


def get_watchlist(store: ResearchStore) -> dict:
    codes = _watchlist_codes()
    return {"updated_at": now_iso(), "watchlist": _market_rows(codes, spark=True), "codes": codes}


def get_research(store: ResearchStore, status: str | None = None, symbol: str | None = None) -> dict:
    theses = []
    for t in store.list_theses(status=status, symbol=symbol, limit=100):
        full = store.get_thesis(t["id"]) or t
        # 精简给 UI 的卡片字段，保留版本/预测/证据摘要
        theses.append({
            "id": full.get("id"), "title": full.get("title"), "symbol": full.get("symbol"),
            "topic": full.get("topic"), "direction": full.get("direction"),
            "confidence": full.get("confidence"), "falsify_if": full.get("falsify_if"),
            "next_review_at": full.get("next_review_at"), "status": full.get("status"),
            "version_count": len(full.get("versions") or []), "versions": full.get("versions") or [],
            "predictions": full.get("predictions") or [], "evidence": full.get("evidence") or [],
            "decisions": full.get("decisions") or [], "experiments": full.get("experiments") or [],
        })
    return {
        "updated_at": now_iso(), "theses": theses,
        "events": store.list_events(limit=20),
        "experiments": store.list_experiments(limit=50),
        "stats": store.stats(),
    }


def get_notes(store: ResearchStore, symbol: str | None = None) -> dict:
    items: list[dict] = []
    for o in store._rows("SELECT * FROM observation WHERE kind='note' ORDER BY COALESCE(published_at, first_seen_at) DESC LIMIT 100"):
        items.append({"kind": "note", "id": o["id"], "pill": "笔记", "title": o.get("title") or "",
                      "content": o.get("content") or "", "at": o.get("published_at") or o.get("first_seen_at") or "",
                      "symbol": None, "action": {"label": "查看", "type": "observation", "target": o["id"]}})
    for d in store.list_decisions(limit=100):
        items.append({"kind": "decision", "id": d["id"], "pill": "决策", "title": d.get("choice") or d.get("role") or "决策",
                      "content": d.get("reason") or "", "at": d.get("decided_at") or d.get("created_at") or "",
                      "symbol": None, "thesis_id": d.get("thesis_id"), "role": d.get("role"),
                      "action": {"label": "查看", "type": "decision", "target": d["id"]}})
    for opp in store.list_opportunities(limit=100):
        items.append({"kind": "opportunity", "id": opp["id"], "pill": "机会", "title": opp.get("title") or "",
                      "content": opp.get("note") or "", "at": opp.get("updated_at") or "",
                      "symbol": opp.get("symbol"), "status": opp.get("status"),
                      "action": {"label": "查看", "type": "opportunity", "target": opp["id"]}})
    if symbol:
        items = [x for x in items if str(x.get("symbol") or "").upper() == symbol.upper()]
    items.sort(key=lambda x: str(x.get("at") or ""), reverse=True)
    return {"updated_at": now_iso(), "items": items}


def get_news(store: ResearchStore, *, kind: str | None = None, query: str | None = None, limit: int = 50) -> dict:
    kinds = [kind] if kind else list(_NEWS_KINDS)
    if query:
        res = store.query(query, kinds=["observation"], limit=limit)
        ids = [r["id"] for r in res.get("results", [])]
        obs = []
        for oid in ids:
            row = store._one("SELECT * FROM observation WHERE id=?", (oid,))
            if row and row.get("kind") in kinds:
                obs.append(row)
    else:
        marks = ",".join("?" for _ in kinds)
        obs = store._rows(f"SELECT * FROM observation WHERE kind IN ({marks}) ORDER BY COALESCE(published_at, first_seen_at) DESC LIMIT ?",
                          tuple(kinds) + (limit,))
    events = store.list_events(limit=limit)
    return {"updated_at": now_iso(), "news": obs, "events": events, "kinds": kinds}


def get_review(store: ResearchStore) -> dict:
    stats = store.stats()
    reviews = []
    rdir = store.research_dir / "reviews"
    if rdir.exists():
        reviews = [{"name": p.name, "path": str(p)} for p in sorted(rdir.glob("*.md"), reverse=True)[:20]]
    return {"updated_at": now_iso(), "stats": stats, "reviews": reviews}


def get_kline(symbol: str, interval: str = "d", limit: int = 120,
              exchange: str | None = None) -> dict:
    # 经统一身份选唯一数据集：同号多份未消歧返回 needs_choice，不混读；
    # 支持裸代码、vt_symbol（000001.SZSE）、stock:/idx: 前缀、--exchange
    selected = result_feedback.select_dataset(symbol, interval,
                                              exchange=exchange)
    if selected["entry"] is None and not selected["needs_choice"] \
            and str(symbol).isalpha():
        main_continuous = result_feedback.select_dataset(
            str(symbol).upper() + "0", interval, exchange=exchange)
        if main_continuous["entry"] is not None:
            selected = main_continuous
    if selected["needs_choice"]:
        feedback = result_feedback.feedback_for_dataset(
            selected["symbol"], exchange, interval)
        return {"updated_at": now_iso(), "symbol": selected["symbol"],
                "interval": interval, "bars": [], "needs_choice": True,
                "candidates": selected["candidates"],
                "note": feedback.get("error") or "代码有多个含义，请选择",
                "feedback": feedback}
    entry = selected["entry"]
    used = selected["symbol"]
    derived_from = None
    if entry is None and interval in ("w", "m"):
        alt = result_feedback.select_dataset(symbol, "d", exchange=exchange)
        if alt["entry"] is not None:
            selected, entry, used, derived_from = alt, alt["entry"], alt["symbol"], "d"
    df = None
    if entry is not None:
        try:
            d = datalake.query_bars(
                symbol=used, interval=derived_from or interval,
                exchange=entry.get("exchange") or None,
                market=entry.get("market") or None)
            if d is not None and len(d):
                df = d if derived_from else d.tail(limit)
        except Exception:
            df = None
    if df is None or not len(df):
        return {"updated_at": now_iso(), "symbol": used, "interval": interval,
                "exchange": selected["exchange"], "market": selected["market"],
                "vt_symbol": f"{used}.{selected['exchange']}"
                if selected["exchange"] else used,
                "bars": [], "note": "数据湖没有该标的K线，请导入数据",
                "fetch_command": market_chart.fetch_command(used, interval),
                "feedback": result_feedback.failure_feedback(
                    "数据湖没有该标的K线，请导入数据", symbol=used,
                    exchange=selected["exchange"], interval=interval)}
    bars = []
    for _, r in df.iterrows():
        bars.append({
            "time": str(r["datetime"])[:16], "date": str(r["datetime"])[:10],
            "open": float(r["open_price"]), "high": float(r["high_price"]),
            "low": float(r["low_price"]), "close": float(r["close_price"]),
            "volume": float(r.get("volume", 0.0) or 0.0),
        })
    if derived_from:
        bars = market_chart.aggregate_bars(bars, interval)[-limit:]
    # 反馈结构（0.4.3-05）：条数/首尾/缺口/真实来源/位置/口径/查表/切片，
    # 前端按此接线，不另算一份
    feedback = result_feedback.feedback_for_dataset(
        used, entry.get("exchange") or None, interval, limit=limit,
        entry=entry)
    return {"updated_at": now_iso(), "symbol": used, "interval": interval,
            "exchange": entry.get("exchange", ""),
            "market": entry.get("market", ""),
            "vt_symbol": f"{used}.{entry.get('exchange', '')}",
            "bars": bars, "derived_from": derived_from,
            "source": str(df["source"].iloc[-1]) if "source" in df.columns and len(df) else "",
            "feedback": feedback}


def get_data() -> dict:
    datasets = []
    for row in datalake.summary():
        # 列表只带反馈摘要（不带 chart/table 行、不落切片），点开再取全量
        row = {**row, "feedback": result_feedback.feedback_for_dataset(
            row["symbol"], row["exchange"], row["interval"],
            record=False, include_rows=False)}
        datasets.append(row)
    return {"updated_at": now_iso(), "datasets": datasets}


def export_dataset(symbol: str, interval: str = "d", exchange: str | None = None,
                   start: str | None = None, end: str | None = None,
                   out: str | None = None) -> dict:
    """导出带口径 CSV（0.4.3-05）；out 为空只返回文本与反馈。"""
    result = result_feedback.export_csv(symbol, exchange, interval, start=start,
                                        end=end, path=out)
    return {"updated_at": now_iso(), **result}


def get_detail(store: ResearchStore, dtype: str, ident: str) -> dict:
    dtype = str(dtype or "").lower()
    if dtype == "thesis":
        obj = store.get_thesis(ident)
    elif dtype == "event":
        obj = store.get_event(ident)
    elif dtype == "evidence":
        obj = store._one("SELECT * FROM evidence WHERE id=?", (ident,))
    elif dtype == "observation":
        obj = store._one("SELECT * FROM observation WHERE id=?", (ident,))
    elif dtype == "decision":
        obj = store._one("SELECT * FROM decision WHERE id=?", (ident,))
    elif dtype == "opportunity":
        obj = store._one("SELECT * FROM opportunity WHERE id=?", (ident,))
    elif dtype == "experiment" or dtype == "run":
        obj = store.get_experiment(ident)
    elif dtype in ("outcome", "prediction"):
        obj = store._one("SELECT * FROM prediction WHERE id=?", (ident,))
        if obj:
            obj["outcome"] = store.get_outcome(ident)
    else:
        obj = None
    return {"updated_at": now_iso(), "type": dtype, "id": ident, "detail": obj}


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="thesisfolio UI 数据接口（JSON）")
    ap.add_argument("--db", default=None)
    ap.add_argument("--research-dir", default=None)
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("today")
    sub.add_parser("watchlist")
    p = sub.add_parser("research"); p.add_argument("--status", default=None); p.add_argument("--symbol", default=None)
    p = sub.add_parser("notes"); p.add_argument("--symbol", default=None)
    p = sub.add_parser("news"); p.add_argument("--kind", default=None); p.add_argument("--query", default=None); p.add_argument("--limit", type=int, default=50)
    sub.add_parser("review")
    sub.add_parser("data")
    p = sub.add_parser("kline"); p.add_argument("symbol"); p.add_argument("--interval", default="d"); p.add_argument("--limit", type=int, default=120); p.add_argument("--exchange", default=None)
    p = sub.add_parser("export"); p.add_argument("symbol"); p.add_argument("--interval", default="d"); p.add_argument("--exchange", default=None); p.add_argument("--start", default=None); p.add_argument("--end", default=None); p.add_argument("--out", default=None)
    p = sub.add_parser("detail"); p.add_argument("--type", required=True); p.add_argument("--id", required=True)
    args = ap.parse_args(argv)
    db = Path(args.db) if args.db else paths.research_db()
    rdir = Path(args.research_dir) if args.research_dir else paths.research_root()
    store = ResearchStore(db, rdir)
    try:
        if args.cmd == "today":
            out = get_today(store)
        elif args.cmd == "watchlist":
            out = get_watchlist(store)
        elif args.cmd == "research":
            out = get_research(store, status=args.status, symbol=args.symbol)
        elif args.cmd == "notes":
            out = get_notes(store, symbol=args.symbol)
        elif args.cmd == "news":
            out = get_news(store, kind=args.kind, query=args.query, limit=args.limit)
        elif args.cmd == "review":
            out = get_review(store)
        elif args.cmd == "data":
            out = get_data()
        elif args.cmd == "kline":
            out = get_kline(args.symbol, args.interval, args.limit, exchange=args.exchange)
        elif args.cmd == "export":
            out = export_dataset(args.symbol, args.interval, args.exchange,
                                 args.start, args.end, args.out)
        elif args.cmd == "detail":
            out = get_detail(store, args.type, args.id)
        else:
            out = {}
        print(json.dumps(out, ensure_ascii=False, indent=2, default=str))
        return 0
    except Exception as e:
        print(json.dumps({"ok": False, "error": f"{type(e).__name__}: {e}"}, ensure_ascii=False))
        return 1
    finally:
        store.close()


if __name__ == "__main__":
    sys.exit(main())
