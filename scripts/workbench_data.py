"""v0.4.1 新工作台只读本地数据接口与样例种子。

用法：
  python scripts/workbench_data.py materials [--limit 50]
  python scripts/workbench_data.py seed-demo [--fixtures fixtures/v0.4.1] [--data-dir ...] [--research-dir ...]

只读命令不访问网络、不修改研究库；seed-demo 只写入指定的临时数据根目录。
"""
from __future__ import annotations

import argparse
import json
import os
import shutil
import sqlite3
import sys
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from thesisfolio import paths  # noqa: E402


def _now() -> str:
    from datetime import datetime, timezone, timedelta
    return datetime.now(timezone(timedelta(hours=8))).isoformat(timespec="seconds")


def _read_db_rows(db: Path, sql: str, params: tuple = ()) -> list[dict]:
    if not db.exists():
        return []
    try:
        conn = sqlite3.connect(f"file:{db.resolve().as_posix()}?mode=ro", uri=True)
        conn.row_factory = sqlite3.Row
        try:
            return [dict(r) for r in conn.execute(sql, params).fetchall()]
        finally:
            conn.close()
    except Exception:
        return []


def _parse_meta(raw: Any) -> dict:
    if isinstance(raw, dict):
        return raw
    if not raw:
        return {}
    try:
        d = json.loads(raw)
        return d if isinstance(d, dict) else {}
    except Exception:
        return {}


def _content_text(value: Any) -> str:
    if isinstance(value, str):
        return value
    if isinstance(value, list):
        out = []
        for part in value:
            if isinstance(part, dict) and part.get("type") == "text":
                out.append(str(part.get("text") or ""))
        return "\n".join(out)
    return ""


def load_materials(limit: int = 50) -> dict:
    """读取本地研究库 observation/event/evidence、行情摘要和自选；无数据返回空。"""
    data_root = paths.data_root()
    research_root = paths.research_root()
    db = paths.research_db()
    items: list[dict] = []

    # observation
    for r in _read_db_rows(db, "SELECT * FROM observation ORDER BY COALESCE(published_at, first_seen_at) DESC, created_at DESC LIMIT ?", (limit,)):
        meta = _parse_meta(r.get("metadata_json"))
        raw_path = meta.get("raw_path")
        raw_exists = False
        if raw_path:
            rp = Path(str(raw_path))
            if not rp.is_absolute():
                rp = research_root / rp
            raw_exists = rp.exists()
        items.append({
            "id": r["id"], "type": "observation", "kind": r.get("kind") or "note",
            "title": r.get("title") or "", "source": r.get("source") or "",
            "published_at": r.get("published_at") or "", "first_seen_at": r.get("first_seen_at") or "",
            "occurred_at": r.get("occurred_at") or "", "url": r.get("url") or "",
            "content": r.get("content") or "", "metadata": meta,
            "raw_path": raw_path or "", "raw_exists": raw_exists,
            "simulated": bool(meta.get("simulated", False)),
            "sort_time": r.get("published_at") or r.get("first_seen_at") or r.get("created_at") or "",
        })

    # event
    for r in _read_db_rows(db, "SELECT * FROM event ORDER BY COALESCE(occurred_at, first_seen_at) DESC, updated_at DESC LIMIT ?", (limit,)):
        count_row = _read_db_rows(db, "SELECT COUNT(*) AS n FROM event_observation WHERE event_id=?", (r["id"],))
        items.append({
            "id": r["id"], "type": "event", "kind": "event", "title": r.get("title") or "",
            "source": "研究库事件", "status": r.get("status") or "reported",
            "summary": r.get("summary") or "", "content": r.get("summary") or "",
            "published_at": r.get("occurred_at") or "", "first_seen_at": r.get("first_seen_at") or "",
            "observation_count": int(count_row[0]["n"]) if count_row else 0,
            "sort_time": r.get("occurred_at") or r.get("first_seen_at") or r.get("updated_at") or "",
        })

    # evidence
    for r in _read_db_rows(db, "SELECT * FROM evidence ORDER BY COALESCE(published_at, fetched_at) DESC, created_at DESC LIMIT ?", (limit,)):
        items.append({
            "id": r["id"], "type": "evidence", "kind": "evidence", "title": r.get("title") or "",
            "source": r.get("url") or "研究证据", "stance": r.get("stance") or "",
            "content": r.get("excerpt") or "", "published_at": r.get("published_at") or "",
            "first_seen_at": r.get("fetched_at") or "", "url": r.get("url") or "",
            "sort_time": r.get("published_at") or r.get("fetched_at") or r.get("created_at") or "",
        })

    items.sort(key=lambda x: str(x.get("sort_time") or ""), reverse=True)
    items = items[:limit]

    datasets: list[dict] = []
    try:
        from thesisfolio import datalake
        datasets = datalake.summary()
    except Exception:
        datasets = []

    watchlist: list[dict] = []
    wf = data_root / "watchlist.json"
    entries: list[dict] = []
    if wf.exists():
        try:
            raw = json.loads(wf.read_text(encoding="utf-8"))
            if isinstance(raw, list):
                for x in raw:
                    fields = _watchlist_fields(x)
                    if fields["code"]:
                        entries.append(fields)
        except Exception:
            entries = []
    seen_codes: set[str] = set()
    for item in entries:
        code = item["code"]
        if code in seen_codes:
            continue
        seen_codes.add(code)
        row = dict(item)
        try:
            from thesisfolio import datalake, result_feedback
            selected = result_feedback.select_dataset(
                code, "d", exchange=item.get("exchange"),
                market=item.get("market"))
            if selected["needs_choice"]:
                row.update({"needs_choice": True,
                            "candidates": selected["candidates"]})
            elif selected["entry"] is not None:
                entry = selected["entry"]
                df = datalake.query_bars(
                    symbol=entry["symbol"], interval="d",
                    exchange=entry.get("exchange") or None,
                    market=entry.get("market") or None)
                if df is not None and len(df):
                    last = df.iloc[-1]
                    row.update({"date": str(last["datetime"])[:10],
                                "close": float(last["close_price"]),
                                "source": str(last.get("source") or ""),
                                "unit": "", "exchange": entry.get("exchange"),
                                "market": entry.get("market")})
        except Exception:
            pass
        watchlist.append(row)
        if len(watchlist) >= 12:
            break

    return {
        "updated_at": _now(),
        "items": items,
        "datasets": datasets[:30],
        "dataset_count": len(datasets),
        "watchlist": watchlist,
        "data_root": data_root.name,
        "note": "只读本地资料；不访问网络。",
    }


def seed_demo(fixtures_dir: Path, data_dir: str | None = None, research_dir: str | None = None) -> dict:
    if data_dir:
        os.environ["THESISFOLIO_DATA_DIR"] = str(Path(data_dir).expanduser().resolve())
    if research_dir:
        os.environ["THESISFOLIO_RESEARCH_DIR"] = str(Path(research_dir).expanduser().resolve())
    import pandas as pd
    from thesisfolio import datalake
    from thesisfolio.research_store import ResearchStore

    fx = Path(fixtures_dir).expanduser().resolve()
    sample = fx / "sample_a"
    meta = json.loads((sample / "metadata.json").read_text(encoding="utf-8"))
    report = (sample / "report.md").read_text(encoding="utf-8")
    data_root = paths.data_root()
    research_root = paths.research_root()
    data_root.mkdir(parents=True, exist_ok=True)
    (research_root / "raw").mkdir(parents=True, exist_ok=True)
    (research_root / "exports").mkdir(parents=True, exist_ok=True)
    raw_path = research_root / "raw" / "sample_a_report.md"
    raw_path.write_text(report, encoding="utf-8")

    store = ResearchStore(paths.research_db(), research_root)
    try:
        obs_payload = {
            "title": meta["title"], "kind": meta.get("kind", "news"), "content": report,
            "source": meta["source"], "url": meta.get("url") or "fixture://v0.4.1/sample-a/report",
            "published_at": meta.get("published_at"), "first_seen_at": meta.get("first_seen_at"),
            "occurred_at": meta.get("published_at"),
            "metadata": {**meta, "raw_path": "raw/sample_a_report.md"},
            "event_title": "大豆到港周报（样例 A）", "event_status": "reported",
        }
        rec = store.record("observation", obs_payload)
        obs_id = (rec.get("observation") or rec).get("id")
    finally:
        store.close()

    bars_json = fx / "market" / "M0_daily.json"
    bars = json.loads(bars_json.read_text(encoding="utf-8"))
    df = pd.DataFrame(bars)
    df["datetime"] = pd.to_datetime(df["datetime"])
    bar_entry = datalake.write_bars(
        df, symbol="M0", exchange="DCE", interval="d", market="futures",
        source="fixture:sample-a", adjust="", replace=True,
    )

    wl = json.loads((fx / "watchlist.json").read_text(encoding="utf-8"))
    (data_root / "watchlist.json").write_text(json.dumps(wl, ensure_ascii=False), encoding="utf-8")

    return {
        "ok": True,
        "data_root": str(data_root),
        "research_root": str(research_root),
        "observation_id": obs_id,
        "raw_path": str(raw_path),
        "bars": {k: bar_entry.get(k) for k in ("symbol", "exchange", "interval", "count", "source", "adj")},
        "watchlist": [x.get("code") for x in wl if isinstance(x, dict)],
    }



_INSTRUMENT_NAMES: dict[str, tuple[str, str]] = {}
_EXCHANGE_NAMES = {
    "SHFE": "上海期货交易所", "DCE": "大连商品交易所", "CZCE": "郑州商品交易所",
    "CFFEX": "中国金融期货交易所", "INE": "上海国际能源交易中心", "GFEX": "广州期货交易所",
    "SSE": "上海证券交易所", "SZSE": "深圳证券交易所", "SEHK": "香港交易所",
    "NASDAQ": "纳斯达克", "US": "美国市场", "CUSTOM": "自定义",
}
_INTERVAL_LABELS = {"d": "日线", "1m": "1分钟", "5m": "5分钟", "15m": "15分钟", "30m": "30分钟", "60m": "60分钟"}
_FREQ_LABELS = {"1m": "分钟级", "5m": "分钟级", "15m": "分钟级", "30m": "分钟级", "60m": "分钟级", "d": "每日"}
_KIND_LABELS = {"news": "新闻", "announcement": "公告", "macro": "宏观", "weather": "天气",
                "market": "行情", "position": "持仓", "fundamental": "产业", "note": "笔记"}


def _instrument_table() -> dict[str, tuple[str, str]]:
    global _INSTRUMENT_NAMES
    if _INSTRUMENT_NAMES:
        return _INSTRUMENT_NAMES
    table: dict[str, tuple[str, str]] = {}
    try:
        from thesisfolio import datacatalog
        for code, name, ex in datacatalog.FUTURES_FALLBACK:
            table[str(code).upper()] = (str(name), str(ex))
        for code, name, ex in datacatalog.INDEX_DEFAULTS:
            table[str(code)] = (str(name), str(ex))
        for code, name, ex in datacatalog.ETF_DEFAULTS:
            table[str(code)] = (str(name), str(ex))
    except Exception:
        pass
    _INSTRUMENT_NAMES = table
    return table


def _instrument_meta(symbol: str, exchange: str = "") -> tuple[str, str]:
    code = str(symbol or "").strip()
    # 先走统一身份：同号代码按交易所定名，裸代码歧义时不默认指数名
    try:
        from thesisfolio.symbol_identity import (
            AmbiguousSymbolError, resolve_symbol)
        ident = resolve_symbol(code, exchange=exchange or None)
        return ident.name or ident.symbol, ident.exchange
    except AmbiguousSymbolError:
        return code, exchange or ""
    except Exception:
        pass
    table = _instrument_table()
    for key in (code.upper(), code):
        if key in table:
            name, ex = table[key]
            if not exchange or ex.upper() == exchange.upper():
                return name, exchange or ex
    return code, exchange or ""


def _watchlist_fields(entry) -> dict:
    """自选条目的身份字段：保留 market/exchange/identity 已有选择；
    裸代码有歧义且选择已知时 code 资格化为 vt_symbol，前端点开不串市场。"""
    if not isinstance(entry, dict):
        return {"code": str(entry).strip(), "name": str(entry).strip()}
    code = str(entry.get("code") or entry.get("symbol") or "").strip()
    identity = entry.get("identity") if isinstance(entry.get("identity"), dict) else {}
    market = entry.get("market") or identity.get("market")
    exchange = entry.get("exchange") or identity.get("exchange")
    out = {"code": code, "name": str(entry.get("name") or code),
           "market": market, "exchange": exchange}
    if code and ":" not in code and "." not in code and (market or exchange):
        try:
            from thesisfolio.symbol_identity import (
                AmbiguousSymbolError, resolve_symbol)
            try:
                resolve_symbol(code)
            except AmbiguousSymbolError:
                ident = resolve_symbol(code, market=market, exchange=exchange)
                out["code"] = ident.vt_symbol
                out["market"], out["exchange"] = ident.market, ident.exchange
                out["name"] = entry.get("name") or ident.name or code
        except Exception:
            pass
    return out


def _exchange_name(exchange: str) -> str:
    return _EXCHANGE_NAMES.get(str(exchange or "").upper(), str(exchange or ""))


def _source_label(source: str) -> str:
    src = str(source or "")
    if src.startswith("fixture:"):
        return "本地样例（模拟）"
    return src or "未知来源"


def _rel_path(raw_path: str, research_root: Path) -> str:
    if not raw_path:
        return ""
    p = Path(str(raw_path))
    if not p.is_absolute():
        p = research_root / p
    try:
        return p.relative_to(research_root).as_posix()
    except Exception:
        return str(raw_path)


def _market_metadata_from_research() -> dict[str, dict]:
    """从本地 observation metadata 提取已标注的标的名称/单位/收盘时间，避免臆造单位。"""
    out: dict[str, dict] = {}
    db = paths.research_db()
    for r in _read_db_rows(db, "SELECT metadata_json FROM observation ORDER BY COALESCE(published_at, first_seen_at) DESC LIMIT 200"):
        meta = _parse_meta(r.get("metadata_json"))
        m = meta.get("market") if isinstance(meta.get("market"), dict) else None
        if not m or not m.get("symbol"):
            continue
        sym = str(m["symbol"]).upper()
        if sym not in out:
            out[sym] = {
                "name": m.get("name"), "unit": m.get("unit"), "close": m.get("close"),
                "close_at": m.get("close_at"), "simulated": bool(meta.get("simulated", False)),
            }
    return out


def _local_market_rows(materials: dict) -> list[dict]:
    from thesisfolio import datalake, result_feedback
    meta_map = _market_metadata_from_research()
    entries = datalake.load_overview()
    rows: list[dict] = []
    wl_entries = materials.get("watchlist") or []
    # 如果没有自选，保留空；概览/行情显示空状态，不偷偷引入未关注标的
    for w in wl_entries:
        fields = _watchlist_fields(w)
        code = fields["code"]
        if not code:
            continue
        # 经统一身份选唯一数据集：同号多份未消歧不混读，价格留空待选择
        selected = result_feedback.select_dataset(
            code, "d", exchange=fields.get("exchange"),
            market=fields.get("market"))
        sym = selected["symbol"]
        entry = selected["entry"]
        intervals = sorted({
            str(e.get("interval")) for e in entries
            if str(e.get("symbol", "")).upper() == sym.upper()
            and e.get("interval")
            and (entry is None or (
                e.get("exchange") == entry.get("exchange")
                and e.get("market") == entry.get("market")))})
        df = None
        if entry is not None:
            try:
                df = datalake.query_bars(
                    symbol=sym, interval="d",
                    exchange=entry.get("exchange") or None,
                    market=entry.get("market") or None)
            except Exception:
                df = None
        meta = {} if selected["needs_choice"] else meta_map.get(sym.upper(), {})
        ident_name = (selected.get("identity") or {}).get("name")
        name = meta.get("name") or fields.get("name") or ident_name \
            or _instrument_meta(sym, selected["exchange"])[0]
        if name == code:
            name = ident_name or _instrument_meta(sym, selected["exchange"])[0]
        exchange = selected["exchange"]
        unit = meta.get("unit") or ""
        row: dict = {
            "code": code, "symbol": sym,
            "vt_symbol": f"{sym}.{exchange}" if exchange else sym,
            "name": name,
            "market": selected["market"] or (
                "ambiguous" if selected["needs_choice"] else "futures"),
            "needs_choice": selected["needs_choice"],
            "candidates": selected["candidates"],
            "price": None, "change": None, "change_pct": None, "date": "", "time": "",
            "source": "", "source_label": "", "exchange": exchange,
            "exchange_name": _exchange_name(exchange),
            "unit": unit, "spark": [], "intervals": intervals, "bars_count": 0, "simulated": False,
        }
        if df is not None and len(df):
            last = df.iloc[-1]
            prev = df.iloc[-2] if len(df) >= 2 else last
            try:
                price = float(last["close_price"])
                prev_close = float(prev["close_price"])
            except Exception:
                price, prev_close = None, None
            exchange = str(last.get("exchange") or "")
            last_dt = str(last["datetime"])
            date = last_dt[:10]
            source = str(last.get("source") or "")
            row.update({
                "price": price,
                "change": round(price - prev_close, 6) if price is not None and prev_close is not None else None,
                "change_pct": round((price - prev_close) / prev_close * 100, 4) if price is not None and prev_close not in (None, 0) else None,
                "date": date, "time": f"截至 {date} 收盘",
                "source": source, "source_label": _source_label(source),
                "exchange": exchange, "exchange_name": _exchange_name(exchange),
                "spark": [round(float(x), 4) for x in df["close_price"].tail(20).tolist()],
                "bars_count": int(len(df)), "intervals": intervals,
                "simulated": source.startswith("fixture:") or bool(meta.get("simulated", False)),
                "market": str(last.get("market") or row["market"]),
            })
            if meta.get("close_at"):
                row["time"] = f"截至 {str(meta['close_at'])[11:16]} · {date}"
            row["unit"] = unit
        rows.append(row)
    return rows


def build_workspace(limit: int = 120) -> dict:
    """四屏共享的数据快照（只读、不联网）：数据目录/新闻/行情/研究概览。"""
    materials = load_materials(limit=limit)
    items = materials.get("items") or []
    datasets = materials.get("datasets") or []
    updated_at = _now()

    # ---- catalog ----
    catalog: list[dict] = []
    for d in datasets:
        sym = str(d.get("symbol") or "")
        ex = str(d.get("exchange") or "")
        interval = str(d.get("interval") or "d")
        base_name, _ = _instrument_meta(sym, ex)
        try:
            from thesisfolio.symbol_identity import resolve_symbol
            _ident = resolve_symbol(sym, exchange=ex or None)
            if _ident.is_continuous and "主连" not in base_name:
                base_name += "主连"
        except Exception:
            pass
        source = str(d.get("source") or "")
        label = _INTERVAL_LABELS.get(interval, interval)
        start = str(d.get("start") or "")[:10]
        end = str(d.get("end") or "")[:10]
        coverage = f"{start} ~ {end}" if start and end else "—"
        catalog.append({
            "id": f"ds:{sym}:{ex}:{interval}", "kind": "dataset", "name": f"{base_name}{label}",
            "source": _source_label(source), "source_raw": source, "verified": False,
            "coverage": coverage, "frequency": _FREQ_LABELS.get(interval, label),
            "latest": end or "—", "status": "样例" if source.startswith("fixture:") else "已获取",
            "acquired": True, "mine": False, "simulated": source.startswith("fixture:"),
            "symbol": sym, "exchange": ex, "interval": interval, "count": int(d.get("count") or 0),
            "description": f"本地 Parquet 数据湖 · {d.get('count')} 根 · 来源 {_source_label(source)}",
            "type": "market", "code": sym, "aliases": [],
            "coverage_local": coverage if start and end else "", "coverage_upstream": "",
            "latest_observation": end, "last_success_at": str(d.get("fetched_at") or ""),
            "last_failure": None, "update_failed": False,
            "definition_status": "", "data_version": d.get("version"),
            "primary_action": "update", "primary_action_label": "更新",
            "search_text": f"{base_name} {sym} {ex} {source}".lower(),
            "ref": {"kind": "dataset", "symbol": sym, "exchange": ex, "interval": interval},
        })
    for it in items:
        if it.get("type") not in ("observation", "evidence"):
            continue
        meta = it.get("metadata") or {}
        published = it.get("published_at") or it.get("first_seen_at") or ""
        kind_label = _KIND_LABELS.get(str(it.get("kind") or ""), str(it.get("kind") or "资料"))
        source = str(it.get("source") or "未知来源")
        coverage = str(meta.get("observed_period") or (published[:10] if published else "—"))
        snippet = " ".join(str(it.get("content") or "").split())[:180]
        catalog.append({
            "id": f"mat:{it['id']}", "kind": "material", "name": str(it.get("title") or it["id"]),
            "source": source, "source_raw": source, "verified": False,
            "coverage": coverage or "—", "frequency": kind_label,
            "latest": published or "—", "status": "样例" if it.get("simulated") else "已获取",
            "acquired": True, "mine": True, "simulated": bool(it.get("simulated")),
            "material_id": it["id"], "material_type": it.get("type"), "published_at": it.get("published_at") or "",
            "first_seen_at": it.get("first_seen_at") or "", "url": it.get("url") or "",
            "raw_path": it.get("raw_path") or "", "description": snippet,
            "type": "news" if it.get("kind") in ("news", "announcement") else "indicator",
            "code": "", "aliases": [], "coverage_local": coverage or "",
            "coverage_upstream": "", "latest_observation": published,
            "last_success_at": it.get("first_seen_at") or "", "last_failure": None,
            "update_failed": False, "definition_status": "", "data_version": None,
            "primary_action": "update", "primary_action_label": "更新",
            "search_text": f"{it.get('title') or ''} {source}".lower(),
            "ref": {"kind": "material", "id": it["id"]},
        })
    # 0.4.4-02：我的定义 + 71 个公开源候选进同一目录（候选不标已验证）
    try:
        from thesisfolio import dataset_catalog as _dc
        from thesisfolio import dataset_view as _dv
        _mine = _dc.list_definitions()
        _cands = [c for c in _dc.import_channel_candidates()
                  if c.id not in {d.id for d in _mine}]
        _rows = _dv.build_rows(_mine + _cands, datasets,
                               runtime=_dv.load_runtime(),
                               mine_ids={d.id for d in _mine})
        for _r in _rows:
            _r["simulated"] = False
            _r["source_raw"] = _r["source"]
        catalog.extend(_rows)
    except Exception:
        pass
    _order = {"dataset": 0, "material": 1, "definition": 2}
    catalog.sort(key=lambda r: (_order.get(r["kind"], 3),
                                0 if r.get("mine") else 1,
                                str(r.get("name") or "")))

    # ---- news ----
    news_items: list[dict] = []
    for it in items:
        if it.get("type") not in ("observation", "evidence"):
            continue
        news_items.append({
            "id": it["id"], "type": it.get("type"), "kind": it.get("kind") or "news",
            "kind_label": _KIND_LABELS.get(str(it.get("kind") or ""), "资料"),
            "title": it.get("title") or "", "source": it.get("source") or "",
            "published_at": it.get("published_at") or "", "first_seen_at": it.get("first_seen_at") or "",
            "url": it.get("url") or "", "content": it.get("content") or "",
            "metadata": it.get("metadata") or {}, "raw_path": it.get("raw_path") or "",
            "raw_exists": it.get("raw_exists", False), "simulated": bool(it.get("simulated")),
            "content_hash": it.get("content_hash") or "",
            "sort_time": it.get("published_at") or it.get("first_seen_at") or "",
        })
    news_items.sort(key=lambda x: str(x.get("sort_time") or ""), reverse=True)
    events = [it for it in items if it.get("type") == "event"]

    # ---- market ----
    market_rows = _local_market_rows(materials)
    selected_market = next((r for r in market_rows if r.get("price") is not None), market_rows[0] if market_rows else None)

    # ---- overview ----
    latest_change = None
    if news_items:
        top = news_items[0]
        # 从正文中剥离来源/发布时间/首次获取/标题等头部行，只保留事实正文；不编造摘要
        body_lines = []
        for line in str(top.get("content") or "").splitlines():
            line_s = line.strip()
            if not line_s:
                continue
            if line_s in (str(top.get("title") or "").strip(), str(top.get("source") or "").strip()):
                continue
            if line_s.startswith(("发布时间：", "发布时间:", "首次获取：", "首次获取:", "标题：", "标题:")):
                continue
            body_lines.append(line_s)
        summary = " ".join(" ".join(body_lines).split())
        latest_change = {
            "id": top["id"], "type": top["type"], "kind": top["kind"], "title": top.get("title") or "",
            "summary": summary[:220], "source": top.get("source") or "",
            "published_at": top.get("published_at") or "", "first_seen_at": top.get("first_seen_at") or "",
            "simulated": top.get("simulated", False), "url": top.get("url") or "",
            "raw_path": top.get("raw_path") or "", "metadata": top.get("metadata") or {},
        }
    elif events:
        ev = events[0]
        latest_change = {
            "id": ev["id"], "type": "event", "kind": "event", "title": ev.get("title") or "",
            "summary": ev.get("summary") or "", "source": "研究库事件",
            "published_at": ev.get("published_at") or "", "first_seen_at": ev.get("first_seen_at") or "",
            "simulated": bool(ev.get("simulated")), "url": "", "raw_path": "", "metadata": {},
            "status": ev.get("status") or "",
        }
    def _same_doc(a: dict, b: dict) -> bool:
        if not a or not b:
            return False
        if a.get("id") and a.get("id") == b.get("id"):
            return True
        for key in ("url", "content_hash", "title"):
            av, bv = str(a.get(key) or "").strip(), str(b.get(key) or "").strip()
            if av and bv and av == bv:
                return True
        return False
    key_news = []
    for n in news_items:
        if _same_doc(n, latest_change):
            continue
        key_news.append({
            "id": n["id"], "title": n["title"], "source": n["source"],
            "published_at": n["published_at"], "first_seen_at": n["first_seen_at"],
            "kind": n["kind"], "kind_label": n["kind_label"], "simulated": n["simulated"],
        })
        if len(key_news) >= 4:
            break
    key_markets = [r for r in market_rows if r.get("price") is not None][:3]

    # research records (for 研究记录 drawer; 只读 summary)
    records = {"theses": [], "events": []}
    db = paths.research_db()
    for r in _read_db_rows(db, "SELECT id,title,symbol,topic,direction,confidence,status,updated_at FROM thesis ORDER BY updated_at DESC LIMIT 30"):
        records["theses"].append(r)
    records["events"] = [{"id": e.get("id"), "title": e.get("title"), "status": e.get("status"),
                          "updated_at": e.get("first_seen_at") or ""} for e in events[:20]]

    return {
        "updated_at": updated_at,
        "catalog": catalog,
        "news": {"items": news_items, "events": events},
        "market": {"rows": market_rows, "selected": selected_market.get("code") if selected_market else None},
        "overview": {"latest_change": latest_change, "markets": key_markets, "news": key_news,
                     "records": records, "has_any": bool(news_items or market_rows or datasets)},
        "meta": {"materials": len(items), "datasets": len(datasets), "simulated_demo": any(it.get("simulated") for it in items)},
    }


def kline_payload(symbol: str, interval: str = "d", limit: int = 400,
                  exchange: str | None = None) -> dict:
    from thesisfolio import datalake, result_feedback
    raw = str(symbol or "").strip()
    interval = str(interval or "d").strip()
    # 经统一身份选唯一数据集：同号多份未消歧返回 needs_choice，不混读；
    # 支持裸代码、vt_symbol（000001.SZSE）、stock:/idx: 前缀、--exchange
    selected = result_feedback.select_dataset(raw, interval, exchange=exchange)
    sym = selected["symbol"]
    entry = selected["entry"]
    entries = datalake.load_overview()
    available = sorted({
        str(e.get("interval")) for e in entries
        if str(e.get("symbol", "")).upper() == sym.upper() and e.get("interval")
        and (entry is None or (e.get("exchange") == entry.get("exchange")
                               and e.get("market") == entry.get("market")))})
    df = None
    if entry is not None:
        df = datalake.query_bars(
            symbol=sym, interval=interval,
            exchange=entry.get("exchange") or None,
            market=entry.get("market") or None)
    meta_map = _market_metadata_from_research()
    meta = {} if selected["needs_choice"] else meta_map.get(sym.upper(), {})
    ident_name = (selected.get("identity") or {}).get("name")
    name, ex = _instrument_meta(sym, selected["exchange"])
    name = meta.get("name") or ident_name or name or sym
    bars = []
    source = ""
    exchange = selected["exchange"] or ("" if selected["needs_choice"] else ex)
    adj = ""
    market = selected["market"]
    if df is not None and len(df):
        df = df.tail(max(1, min(2000, int(limit))))
        for _, r in df.iterrows():
            bars.append({
                "time": str(r["datetime"])[:16],
                "date": str(r["datetime"])[:10],
                "open": float(r["open_price"]), "high": float(r["high_price"]),
                "low": float(r["low_price"]), "close": float(r["close_price"]),
                "volume": float(r.get("volume", 0.0) or 0.0),
                "turnover": float(r.get("turnover", 0.0) or 0.0),
            })
        last = df.iloc[-1]
        source = str(last.get("source") or "")
        exchange = str(last.get("exchange") or ex)
        market = str(last.get("market") or "")
        adj = str(last.get("adj") or "")
    if selected["needs_choice"]:
        feedback = result_feedback.feedback_for_dataset(
            sym, exchange or None, interval)
    elif bars:
        # 反馈结构（0.4.3-05）：与 ui_data/unified_fetch 同一份，前端按此接线
        feedback = result_feedback.feedback_for_dataset(
            sym, exchange or None, interval,
            limit=max(1, min(2000, int(limit))), entry=entry)
    else:
        feedback = result_feedback.failure_feedback(
            "本地没有该标的K线", symbol=sym, exchange=exchange,
            interval=interval)
    return {
        "updated_at": _now(), "symbol": sym,
        "vt_symbol": f"{sym}.{exchange}" if exchange else sym,
        "name": name,
        "exchange": exchange, "exchange_name": _exchange_name(exchange),
        "interval": interval, "interval_label": _INTERVAL_LABELS.get(interval, interval),
        "bars": bars, "count": len(bars), "source": source, "source_label": _source_label(source),
        "adjust": adj, "market": market, "unit": meta.get("unit") or "",
        "needs_choice": selected["needs_choice"],
        "candidates": selected["candidates"],
        "simulated": source.startswith("fixture:") or bool(meta.get("simulated", False)),
        "available_intervals": available,
        "feedback": feedback,
    }


def dataset_sample_payload(dataset_id: str) -> dict:
    """0.4.4-03：按数据类型返回真实样本（最多五条）与一项主操作。"""
    from thesisfolio import dataset_catalog as dc
    from thesisfolio import dataset_view as dv
    defn = dc.get_definition(dataset_id)
    runtime = dv.load_runtime()
    materials = load_materials(limit=120)
    local = materials.get("datasets") or []
    row = dv.build_rows([defn], local, runtime=runtime)[0]
    bars, news_items, indicator_rows = [], [], []
    if defn.type == "market" and defn.locator.get("symbol"):
        k = kline_payload(str(defn.locator["symbol"]),
                          str(defn.locator.get("interval") or "d"), 30,
                          exchange=defn.locator.get("exchange"))
        bars = k.get("bars") or []
    elif defn.type in ("news", "subscription"):
        news_items = [{"title": it.get("title"), "publisher": it.get("source"),
                       "published_at": it.get("published_at")}
                      for it in materials.get("items") or []
                      if it.get("type") in ("observation", "evidence")]
    elif defn.type == "indicator":
        try:
            from thesisfolio.research_store import ResearchStore
            store = ResearchStore(paths.research_db(), paths.research_root())
            try:
                indicator_rows = dv.query_indicator(store, defn.name)
            finally:
                store.close()
        except Exception:
            indicator_rows = []
    sample = dv.typed_sample(defn, bars=bars, news_items=news_items,
                             indicator_rows=indicator_rows,
                             acquired=row["acquired"],
                             update_failed=row["update_failed"])
    return {"id": defn.id, "name": defn.name, "type": defn.type,
            "status": row["status"], "verified": row["verified"],
            "coverage_local": row["coverage_local"],
            "coverage_upstream": row["coverage_upstream"],
            "latest_observation": row["latest_observation"],
            "last_success_at": row["last_success_at"],
            "last_failure": row["last_failure"],
            "definition_version": defn.version,
            "data_version": row["data_version"], "sample": sample}


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="v0.4.1 工作台本地数据接口")
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("materials")
    p.add_argument("--limit", type=int, default=50)
    p = sub.add_parser("workspace")
    p.add_argument("--limit", type=int, default=120)
    p = sub.add_parser("kline")
    p.add_argument("symbol")
    p.add_argument("--interval", default="d")
    p.add_argument("--limit", type=int, default=400)
    p.add_argument("--exchange", default=None)
    p = sub.add_parser("dataset-sample")
    p.add_argument("dataset_id")
    p = sub.add_parser("seed-demo")
    p.add_argument("--fixtures", default=str(ROOT / "fixtures" / "v0.4.1"))
    p.add_argument("--data-dir", default=None)
    p.add_argument("--research-dir", default=None)
    args = ap.parse_args(argv)
    try:
        if args.cmd == "materials":
            out = load_materials(limit=args.limit)
        elif args.cmd == "workspace":
            out = build_workspace(limit=args.limit)
        elif args.cmd == "kline":
            out = kline_payload(args.symbol, args.interval, args.limit,
                                exchange=args.exchange)
        elif args.cmd == "dataset-sample":
            out = dataset_sample_payload(args.dataset_id)
        elif args.cmd == "seed-demo":
            out = seed_demo(Path(args.fixtures), data_dir=args.data_dir, research_dir=args.research_dir)
        else:
            out = {"error": f"unknown command: {args.cmd}"}
        print(json.dumps(out, ensure_ascii=False, indent=2, default=str))
        return 0
    except Exception as e:
        print(json.dumps({"error": f"{type(e).__name__}: {e}"}, ensure_ascii=False, indent=2))
        return 1


if __name__ == "__main__":
    sys.exit(main())
