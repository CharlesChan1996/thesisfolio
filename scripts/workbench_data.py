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
_INTERVAL_LABELS = {"d": "日线", "1m": "分时", "5m": "5分钟", "15m": "15分钟", "30m": "30分钟", "60m": "60分钟", "w": "周线", "m": "月线"}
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
    from thesisfolio import datalake, market_chart, result_feedback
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
            "direction": "none", "adjust": str((entry or {}).get("adj") or ""),
            "has_data": False, "identity": selected.get("identity"),
            "fetch_command": market_chart.fetch_command(sym),
            "periods": market_chart.available_periods(intervals),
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
                "has_data": True, "adjust": str(last.get("adj") or ""),
                "direction": ("up" if price is not None and prev_close is not None and price > prev_close
                              else "down" if price is not None and prev_close is not None and price < prev_close
                              else "flat"),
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
    # 0.4.6：转载折叠成行、关注状态、事件时间线、两条来源状态。
    # items 是折叠后的行；materials 保留全部材料，引用按材料 ID 点回同一版本。
    from thesisfolio import news_feed as _nf
    _db = paths.research_db()
    _ev_map = {r["observation_id"]: (r["event_id"], r.get("role") or "")
               for r in _read_db_rows(
                   _db, "SELECT event_id, observation_id, role FROM event_observation")}
    for _it in news_items:
        _ev, _role = _ev_map.get(_it["id"], ("", ""))
        _it["event_id"], _it["event_role"] = _ev, _role
    _follows: list[dict] = []
    for _r in _read_db_rows(
            _db, "SELECT id, payload_json FROM job "
                 "WHERE kind='monitor' AND status='active'"):
        _p = _parse_meta(_r.get("payload_json"))
        if _p.get("follow_event_id"):
            _follows.append({"follow_id": _r["id"],
                             "event_id": _p["follow_event_id"],
                             "title": _p.get("title") or "",
                             "check_mode": _p.get("check_mode") or "manual_refresh",
                             "check_note": _nf.CHECK_NOTE})
    _follow_by_event = {f["event_id"]: f for f in _follows}
    news_rows = _nf.group_news(news_items)
    for _row in news_rows:
        _f = _follow_by_event.get(_row.get("event_id") or "")
        _row["followed"] = bool(_f)
        _row["follow_id"] = (_f or {}).get("follow_id") or ""
        if not _row.get("related"):
            _m = (_row.get("metadata") or {}).get("market") or {}
            if _m.get("symbol"):
                _row["related"] = [{"symbol": _m["symbol"],
                                    "reason": "材料标注的关联标的"}]
        _same_event = [x for x in news_items
                       if _row.get("event_id")
                       and x.get("event_id") == _row["event_id"]] or [_row]
        _meta = _row.get("metadata") or {}
        _row["timeline"] = _nf.build_timeline(
            _same_event, revisions=_meta.get("revisions"),
            actual=_meta.get("actual"))
    news_sources = _nf.source_status(paths.data_root())

    # ---- market ----
    market_rows = _local_market_rows(materials)
    selected_market = next((r for r in market_rows if r.get("price") is not None), market_rows[0] if market_rows else None)

    # ---- overview ----
    latest_change = None
    if news_rows:
        top = news_rows[0]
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
            "event_id": top.get("event_id") or "", "followed": bool(top.get("followed")),
            "relation": top.get("relation") or "original",
            "version": top.get("version") or 1,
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
    # 0.4.6-06：研究页只放与当前关注有关的少量更新；没有就不凑数重复推荐
    key_news = []
    for n in news_rows:
        if not n.get("followed") or _same_doc(n, latest_change):
            continue
        key_news.append({
            "id": n["id"], "title": n["title"], "source": n["source"],
            "published_at": n["published_at"], "first_seen_at": n["first_seen_at"],
            "kind": n["kind"], "kind_label": n["kind_label"], "simulated": n["simulated"],
            "event_id": n.get("event_id") or "", "followed": True,
            "relation": n.get("relation") or "original",
            "version": n.get("version") or 1,
        })
        if len(key_news) >= 3:
            break
    key_markets = [r for r in market_rows if r.get("price") is not None][:3]

    # research records (for 研究记录 drawer; 只读 summary)
    records = {"theses": [], "events": [], "questions": []}
    db = paths.research_db()
    for r in _read_db_rows(db, "SELECT id,question,symbol,topic,status,created_at,updated_at,last_opened_at FROM research_question ORDER BY COALESCE(last_opened_at,updated_at) DESC LIMIT 30"):
        records["questions"].append(r)
    for r in _read_db_rows(db, "SELECT id,title,symbol,topic,direction,confidence,status,updated_at FROM thesis ORDER BY updated_at DESC LIMIT 30"):
        records["theses"].append(r)
    records["events"] = [{"id": e.get("id"), "title": e.get("title"), "status": e.get("status"),
                          "updated_at": e.get("first_seen_at") or ""} for e in events[:20]]

    return {
        "updated_at": updated_at,
        "catalog": catalog,
        "news": {"items": news_rows, "materials": news_items, "events": events,
                 "sources": news_sources, "follows": _follows,
                 "check_note": _nf.CHECK_NOTE},
        "market": {"rows": market_rows, "selected": selected_market.get("code") if selected_market else None},
        "overview": {"latest_change": latest_change, "markets": key_markets, "news": key_news,
                     "records": records, "has_any": bool(news_items or market_rows or datasets)},
        "meta": {"materials": len(items), "datasets": len(datasets), "simulated_demo": any(it.get("simulated") for it in items)},
    }


def kline_payload(symbol: str, interval: str = "d", limit: int = 400,
                  exchange: str | None = None) -> dict:
    """0.4.5：真实序列 + 依来源开放的周期 + 事件锚点 + 版本/口径。

    周/月线由本地日线聚合，5/15/60 分由本地分钟线按交易时段聚合；
    分时缺失不从日线伪造。缺数据保留所选标的并给出直接获取命令。
    """
    from thesisfolio import datalake, market_chart, result_feedback
    raw = str(symbol or "").strip()
    interval = str(interval or "d").strip()
    limit = max(1, min(2000, int(limit)))
    selected = result_feedback.select_dataset(raw, interval, exchange=exchange)
    sym = selected["symbol"]
    entry = selected["entry"]
    derived_from = None
    if entry is None and not selected["needs_choice"]:
        spec = next((srcs for k, _l, srcs in market_chart.PERIODS if k == interval), None)
        for src in (spec or ()):
            alt = result_feedback.select_dataset(raw, src, exchange=exchange)
            if alt["entry"] is not None:
                selected, entry, derived_from = alt, alt["entry"], src
                sym = selected["symbol"]
                break
    entries = datalake.load_overview()
    if entry is not None:
        scope = {(entry.get("exchange"), entry.get("market"))}
    elif selected.get("identity"):
        scope = {(selected["identity"].get("exchange"),
                  selected["identity"].get("market"))}
    else:
        scope = None
    available = sorted({
        str(e.get("interval")) for e in entries
        if str(e.get("symbol", "")).upper() == sym.upper() and e.get("interval")
        and (scope is None or (e.get("exchange"), e.get("market")) in scope)})
    periods = market_chart.available_periods(available)
    source_interval = derived_from or interval
    df = None
    if entry is not None:
        df = datalake.query_bars(
            symbol=sym, interval=source_interval,
            exchange=entry.get("exchange") or None,
            market=entry.get("market") or None)
    meta_map = _market_metadata_from_research()
    meta = {} if selected["needs_choice"] else meta_map.get(sym.upper(), {})
    ident_name = (selected.get("identity") or {}).get("name")
    name, ex = _instrument_meta(sym, selected["exchange"])
    name = meta.get("name") or ident_name or name or sym
    bars = []
    source = ""
    exchange_out = selected["exchange"] or ("" if selected["needs_choice"] else ex)
    adj = ""
    market = selected["market"]
    if df is not None and len(df):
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
        exchange_out = str(last.get("exchange") or ex)
        market = str(last.get("market") or "")
        adj = str(last.get("adj") or "")
        if derived_from:
            bars = market_chart.aggregate_bars(bars, interval)
        bars = bars[-limit:]
    # 事件与行情按真实时间联动：本地资料中标注了该标的的条目
    events = []
    if bars and not selected["needs_choice"]:
        raw_events = []
        for it in load_materials(limit=200).get("items") or []:
            m = (it.get("metadata") or {}).get("market") or {}
            if str(m.get("symbol") or "").upper() != sym.upper():
                continue
            meta_it = it.get("metadata") or {}
            raw_events.append({
                "id": it.get("id"), "title": it.get("title"),
                "published_at": it.get("published_at") or it.get("occurred_at")
                or it.get("first_seen_at"),
                "source": it.get("source"),
                "version": str(meta_it.get("version") or meta_it.get("observed_period") or ""),
                "url": it.get("url") or "",
            })
        events = [e for e in market_chart.anchor_events(raw_events, bars, interval)
                  if e.get("visible")]
    caliber = (entry or {}).get("caliber") if isinstance((entry or {}).get("caliber"), dict) else None
    if not caliber:
        caliber = {"price_kind": "close", "exchange": exchange_out, "adjust": adj,
                   "unit": meta.get("unit") or "unknown", "channel": source or "unknown"}
    elif meta.get("unit") and caliber.get("unit") in (None, "", "unknown"):
        caliber = {**caliber, "unit": meta["unit"]}
    if selected["needs_choice"]:
        feedback = result_feedback.feedback_for_dataset(
            sym, exchange_out or None, interval)
    elif bars:
        feedback = result_feedback.feedback_for_dataset(
            sym, exchange_out or None, source_interval,
            limit=limit, entry=entry)
    else:
        feedback = result_feedback.failure_feedback(
            "本地没有该标的K线", symbol=sym, exchange=exchange_out,
            interval=interval)
    identity = selected.get("identity") or {
        "symbol": sym, "exchange": exchange_out, "market": market, "name": name}
    return {
        "updated_at": _now(), "symbol": sym,
        "vt_symbol": f"{sym}.{exchange_out}" if exchange_out else sym,
        "name": name, "identity": identity,
        "exchange": exchange_out, "exchange_name": _exchange_name(exchange_out),
        "interval": interval, "interval_label": _INTERVAL_LABELS.get(interval, interval),
        "derived_from": derived_from,
        "bars": bars, "count": len(bars), "source": source,
        "source_label": _source_label(source),
        "adjust": adj, "market": market, "unit": meta.get("unit") or caliber.get("unit") or "",
        "price_caliber": caliber, "timezone": market_chart.TIMEZONE,
        "data_version": (entry or {}).get("version"),
        "digest": (entry or {}).get("digest") or "",
        "events": events,
        "fetch_command": market_chart.fetch_command(sym, interval),
        "needs_choice": selected["needs_choice"],
        "candidates": selected["candidates"],
        "simulated": source.startswith("fixture:") or bool(meta.get("simulated", False)),
        "available_intervals": available, "periods": periods,
        "feedback": feedback,
    }


def _watchlist_path() -> Path:
    return paths.data_root() / "watchlist.json"


def _read_watchlist() -> list[dict]:
    wf = _watchlist_path()
    if wf.exists():
        try:
            raw = json.loads(wf.read_text(encoding="utf-8"))
            if isinstance(raw, list):
                return [x if isinstance(x, dict) else {"code": str(x)} for x in raw]
        except Exception:
            pass
    return []


def watchlist_op(action: str, symbol: str = "", direction: int = 0) -> dict:
    """0.4.5-01：自选增删排序复用 watchlist.json；移出不删数据或引用。"""
    from thesisfolio import market_chart
    items = _read_watchlist()
    if action == "add":
        items = market_chart.watchlist_add(items, symbol)
    elif action == "remove":
        items = market_chart.watchlist_remove(items, symbol)
    elif action == "move":
        items = market_chart.watchlist_move(items, symbol, direction)
    elif action != "list":
        raise ValueError(f"未知自选操作：{action}")
    if action != "list":
        wf = _watchlist_path()
        wf.parent.mkdir(parents=True, exist_ok=True)
        tmp = wf.with_suffix(".json.tmp")
        tmp.write_text(json.dumps(items, ensure_ascii=False, indent=2), encoding="utf-8")
        tmp.replace(wf)
    return {"ok": True, "watchlist": items}


def compare_payload(primary: str, secondary: str, interval: str = "d",
                    limit: int = 400, mode: str = "normalized",
                    base_date: str | None = None) -> dict:
    """0.6.1-01：当前图叠加另一条本地序列对照（同周期重算、缺口留空）。

    两条都只读本地数据湖；任一缺数据如实返回获取路径，不伪造对照。
    差值只在同单位/同币种/同口径时开放，拒绝原因由 series_compare 给出。
    """
    from thesisfolio import market_chart, series_compare
    sides = {}
    for key, symbol in (("primary", primary), ("secondary", secondary)):
        k = kline_payload(str(symbol or ""), interval, limit)
        if k.get("needs_choice") or not k.get("bars"):
            reason = ("该代码有多个市场含义，请按市场消歧后再对照"
                      if k.get("needs_choice") else
                      f"{k.get('symbol') or symbol} 本地无{interval}数据，无法对照")
            return {"ok": False, "mode": mode, "reason": reason,
                    "fetch_command": k.get("fetch_command")
                    or market_chart.fetch_command(str(symbol or ""), interval),
                    "primary": primary, "secondary": secondary,
                    "interval": interval, "rows": []}
        caliber = dict(k.get("price_caliber") or {})
        sides[key] = {
            "symbol": k["symbol"], "vt_symbol": k["vt_symbol"],
            "name": k["name"], "exchange": k["exchange"],
            "market": k["market"], "interval": k["interval"],
            "unit": k.get("unit") or caliber.get("unit") or "",
            "currency": caliber.get("currency") or "",
            "adjust": k.get("adjust") or "",
            "price_caliber": caliber, "source": k.get("source") or "",
            "data_version": k.get("data_version"),
            "digest": k.get("digest") or "", "bars": k["bars"],
        }
    out = series_compare.compare_series(
        sides["primary"], sides["secondary"], mode=mode, base_date=base_date)
    out["csv"] = series_compare.export_csv(out)
    out["derived_note"] = ("基差/期限结构/内外盘专用计算暂缓：需现货规格、"
                           "地点、合约月、汇率时点与费用假设等依据，"
                           "当前无反复使用证据；差值/归一化可先复算。")
    return out


def instruments_payload(query: str) -> dict:
    """0.4.5-01：按代码或中文名找品种（主连与具体月份并列）。"""
    from thesisfolio import datalake, market_chart
    local = {str(e.get("symbol") or "").upper() for e in datalake.load_overview()}
    codes = [str(x.get("code") or "") for x in _read_watchlist()]
    return {"instruments": market_chart.search_instruments(
        query, watchlist_codes=codes, local_symbols=local)}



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


def _news_store():
    from thesisfolio.research_store import ResearchStore
    return ResearchStore(paths.research_db(), paths.research_root())


def news_refresh_op(source: str = "all") -> dict:
    """手动刷新财联社快讯 + EIA/USDA RSS（逐源隔离失败）。"""
    from thesisfolio import news_feed as nf
    at = _now()
    fetchers = nf.default_fetchers(at)
    if source != "all":
        if source not in fetchers:
            raise ValueError(f"未知新闻来源：{source}（可选 cls/eia/usda/all）")
        fetchers = {source: fetchers[source]}
    store = _news_store()
    try:
        return nf.refresh_sources(store, fetchers,
                                  runtime_root=paths.data_root(), at=at)
    finally:
        store.close()


def news_follow_op(action: str, target: str) -> dict:
    """0.4.6-05：关注/取消关注事件，写入研究记录并返回持久 ID。"""
    from thesisfolio import news_feed as nf
    store = _news_store()
    try:
        if action == "follow":
            return nf.follow_material(store, target)
        if action == "unfollow":
            event_id = target
            if not target.startswith("EV-"):
                event_id = nf._event_for_material(store, target) or target
            return nf.unfollow_event(store, event_id)
        if action == "list":
            return {"ok": True, "follows": nf.list_follows(store)}
        raise ValueError(f"未知关注操作：{action}")
    finally:
        store.close()


def news_unmerge_op(material_id: str) -> dict:
    from thesisfolio import news_feed as nf
    store = _news_store()
    try:
        return nf.unmerge(store, material_id)
    finally:
        store.close()


def source_op(payload: dict) -> dict:
    """0.4.7 个人来源：数据页与全局附件入口共用草稿/试取/目录定义。

    payload 经 stdin JSON 传入（文件正文不进命令行/日志）。action:
    preview（试取预览）/register（按 intent 登记或仅本次）/undo/refetch/
    disable/restore。凭据只收 credential_ref 配置名。
    """
    from thesisfolio import dataset_catalog as dc
    from thesisfolio import personal_source as ps
    action = str(payload.get("action") or "preview")
    root = paths.data_root()
    at = _now()
    if action == "undo":
        return {"ok": True, **ps.undo_register(root, str(payload.get("undo_id") or ""))}
    if action in ("disable", "restore"):
        defn = ps.update_source(root, str(payload.get("definition_id") or ""),
                                status="disabled" if action == "disable" else "verified")
        return {"ok": True, "definition_id": defn.id, "status": defn.status,
                "definition_version": defn.version}
    store = _news_store()
    try:
        if action == "refetch":
            return {"ok": True, **ps.refetch_source(
                root, str(payload.get("definition_id") or ""), at=at, store=store)}
        draft = ps.upsert_draft(root, entry=str(payload.get("entry") or "data_page"),
                                payload=payload)
        definitions = dc.list_definitions(root)
        try:
            definitions = definitions + [c for c in dc.import_channel_candidates()
                                         if c.id not in {d.id for d in definitions}]
        except Exception:
            pass
        trial = ps.trial_source(payload, definitions=definitions, at=at)
        out = {"ok": True, "draft_id": draft["draft_id"],
               "entries": draft["entries"], "trial": trial}
        if action == "register":
            intent = ps.classify_intent(str(payload.get("intent_text") or ""),
                                        str(payload.get("intent") or "register"))
            out.update(ps.register_source(
                root, trial, intent=intent["intent"], at=at, store=store,
                paid_or_new_auth=bool(payload.get("paid_or_new_auth"))))
            out["intent"] = intent
        return out
    finally:
        store.close()


def research_op(payload: dict) -> dict:
    """0.4.8 研究记录：payload 经 stdin JSON。action: freeze/complete/
    save_judgment/search/open/export/recall/clear_conversation/timing。"""
    from thesisfolio.research_record import ResearchRecords
    action = str(payload.get("action") or "search")
    store = _news_store()
    try:
        rec = ResearchRecords(store)
        if action == "freeze":
            return {"ok": True, "question": rec.freeze_question(
                str(payload.get("question") or ""), citations=payload.get("citations") or [],
                session_ref=payload.get("session_ref"), symbol=payload.get("symbol"),
                topic=payload.get("topic"), model=payload.get("model"))}
        if action == "complete":
            return {"ok": True, "question": rec.complete_question(
                str(payload.get("id") or ""), answer=str(payload.get("answer") or ""),
                status=str(payload.get("status") or "completed"),
                model=payload.get("model"))}
        if action == "save_judgment":
            return {"ok": True, "judgment": rec.save_judgment(
                str(payload.get("text") or ""), question_id=payload.get("id") or payload.get("question_id"),
                question=payload.get("question"), author=str(payload.get("author") or "user"),
                symbol=payload.get("symbol"), topic=payload.get("topic"),
                citations=payload.get("citations"), session_ref=payload.get("session_ref"))}
        if action == "search":
            return {"ok": True, "records": rec.search_records(
                str(payload.get("keyword") or ""), symbol=payload.get("symbol") or None,
                topic=payload.get("topic") or None, start=payload.get("start") or None,
                end=payload.get("end") or None, limit=int(payload.get("limit") or 50))}
        if action == "open":
            return {"ok": True, "record": rec.open_record(str(payload.get("id") or ""))}
        if action == "export":
            return {"ok": True, **rec.export_record(str(payload.get("id") or ""))}
        if action == "recall":
            return {"ok": True, "records": rec.recall(
                str(payload.get("keyword") or ""), symbol=payload.get("symbol") or None,
                topic=payload.get("topic") or None,
                selected_citation_ids=payload.get("selected_citation_ids"))}
        if action == "timing":
            return {"ok": True, **rec.timing_check(str(payload.get("id") or ""))}
        if action == "clear_conversation":
            return {"ok": True, **rec.clear_conversation(str(payload.get("session_ref") or ""))}
        raise ValueError(f"未知研究记录操作：{action}")
    finally:
        store.close()


def _tracking_schedule_op(store, payload: dict, action: str,
                          tid: str) -> dict:
    """0.5.1 定时计划 action（tracking-op 路由；此前误放在
    research_op 且 tid 未定义，工作台 schedule_* 实际不可达）。"""
    from thesisfolio import paths as _paths
    from thesisfolio.tracking_schedule import ScheduledTracking
    st = ScheduledTracking(store, data_dir=_paths.data_root())
    at = str(payload.get("at") or "")
    if action == "schedule_list":
        return {"ok": True, "schedules": st.list_schedules()}
    if action == "schedule_set":
        return {"ok": True, "schedule": st.set_schedule(
            tid, str(payload.get("frequency") or "daily"),
            time_of_day=str(payload.get("time_of_day") or "09:00"),
            weekday=int(payload.get("weekday") or 0),
            timezone=str(payload.get("timezone") or "Asia/Shanghai"),
            confirm=bool(payload.get("confirm")), at=at)}
    if action == "schedule_pause":
        return {"ok": True, "schedule": st.pause_schedule(tid, at=at)}
    if action == "schedule_resume":
        return {"ok": True, "schedule": st.resume_schedule(tid, at=at)}
    if action == "schedule_remove":
        return {"ok": True, "schedule": st.remove_schedule(tid, at=at)}
    if action == "pause_all":
        return {"ok": True, **st.pause_all(at=at)}
    if action == "resume_all":
        return {"ok": True, **st.resume_all(at=at)}
    if action == "source_disable":
        return {"ok": True, **st.disable_source(
            str(payload.get("source") or ""),
            reason=str(payload.get("reason") or ""), at=at)}
    if action == "source_enable":
        return {"ok": True, **st.enable_source(
            str(payload.get("source") or ""), at=at)}
    if action == "maintenance":
        return {"ok": True, **st.maintenance(
            str(payload.get("maintenance_action") or "upgrade"),
            data_dir=payload.get("data_dir") or None, at=at)}
    items = payload.get("items")
    if isinstance(items, dict):
        fetchers = {k: (lambda v=v: list(v or []))
                    for k, v in items.items()}
    else:
        from thesisfolio.tracking_schedule import _default_fetchers
        keys = sorted({s["key"] for v in st.list_schedules()
                       for s in v["sources"]})
        fetchers = _default_fetchers(_now(), keys)
    return {"ok": True, "collection": st.run_due(fetchers, at=at)}


def tracking_op(payload: dict) -> dict:
    """0.5.0 持续追踪：payload 经 stdin JSON。action: create/list/detail/
    check/pause/resume/end/add_object/remove_object/add_source/remove_source/
    mark_read/save_judgment/stance/model_draft/compare/unlink/resolve/
    legacy_list/legacy_enable/search/chart/summary/context/export。
    check 与命令行共用 ContinuousResearch.check_once；payload.items 可注入
    手动导入材料（离线），否则按来源 key 走新闻默认取数（cls/eia/usda）。
    0.5.1 定时计划 action: schedule_list/schedule_set/schedule_pause/
    schedule_resume/schedule_remove/pause_all/resume_all/run_due/
    source_disable/source_enable/maintenance（set 须 confirm=true）。
    0.5.2 变化提醒 action: alerts_home/alert_list/alert_read/
    alert_snooze/alert_mute/alert_unlink/rule_create/rule_list/
    rule_disable/alert_settings/alert_feedback/alert_evaluate。
    0.6.0 历史对照 action: history_start/history_detail/history_reveal/
    history_exclude/history_add/history_search/history_summary/
    history_export/history_toggle（先冻结候选，展开才揭示后续）。"""
    from thesisfolio import news_feed as nf
    from thesisfolio.tracking import ContinuousResearch
    action = str(payload.get("action") or "list")
    tid = str(payload.get("id") or payload.get("tracking_id") or "")
    store = _news_store()
    try:
        cr = ContinuousResearch(store)
        if action == "create":
            return {"ok": True, "tracking": cr.create_tracking(
                str(payload.get("question") or ""),
                origin_kind=str(payload.get("origin_kind") or "open"),
                origin_ref=str(payload.get("origin_ref") or ""),
                objects=payload.get("objects") or [],
                sources=payload.get("sources") or [],
                at=str(payload.get("at") or ""))}
        if action == "list":
            return {"ok": True, "trackings": cr.list_trackings(
                payload.get("status") or None)}
        if action == "detail":
            return {"ok": True, "tracking": cr.get_tracking(
                tid, as_of=payload.get("as_of") or None)}
        if action == "check":
            items = payload.get("items")
            if isinstance(items, dict):
                fetchers = {k: (lambda v=v: list(v or []))
                            for k, v in items.items()}
            else:
                view = cr.get_tracking(tid)
                defaults = nf.default_fetchers(_now())
                fetchers = {}
                for src in view["sources"]:
                    key = src["key"]
                    if key in defaults:
                        fetchers[key] = defaults[key]
                    else:
                        def _unwired(k=key):
                            raise ValueError(
                                f"来源 {k} 尚未接通自动取数，请手动导入材料")
                        fetchers[key] = _unwired
            return {"ok": True, "check": cr.check_once(
                tid, fetchers, at=str(payload.get("at") or ""))}
        if action in ("pause", "resume", "end"):
            return {"ok": True, "tracking": getattr(cr, action)(
                tid, at=str(payload.get("at") or ""))}
        if action == "add_object":
            return {"ok": True, "tracking": cr.add_object(
                tid, payload.get("object") or payload.get("symbol") or "")}
        if action == "remove_object":
            return {"ok": True, "tracking": cr.remove_object(
                tid, str(payload.get("object_id") or payload.get("symbol") or ""))}
        if action == "add_source":
            return {"ok": True, "tracking": cr.add_source(
                tid, payload.get("source") or "")}
        if action == "remove_source":
            return {"ok": True, "tracking": cr.remove_source(
                tid, str(payload.get("source_key") or payload.get("source") or ""))}
        if action == "mark_read":
            return {"ok": True, "tracking": cr.mark_read(
                tid, at=str(payload.get("at") or ""))}
        if action == "save_judgment":
            return {"ok": True, "judgment": cr.save_judgment(
                tid, str(payload.get("text") or ""),
                at=str(payload.get("at") or ""))}
        if action == "stance":
            return {"ok": True, "judgment": cr.record_stance(
                tid, str(payload.get("stance") or ""),
                reason=str(payload.get("reason") or ""),
                at=str(payload.get("at") or ""))}
        if action == "model_draft":
            return {"ok": True, "draft": cr.save_model_draft(
                tid, str(payload.get("text") or ""),
                at=str(payload.get("at") or ""))}
        if action == "compare":
            return {"ok": True, **cr.compare_versions(
                str(payload.get("material_id") or ""),
                str(payload.get("other_id") or ""))}
        if action == "unlink":
            return {"ok": True, **cr.unlink_material(
                tid, str(payload.get("material_id") or ""),
                reason=str(payload.get("reason") or ""))}
        if action == "resolve":
            return {"ok": True, **cr.resolve_association(
                tid, str(payload.get("material_id") or ""),
                linked=bool(payload.get("linked", True)))}
        if action == "legacy_list":
            return {"ok": True, "legacy_monitors": cr.list_legacy_monitors()}
        if action == "legacy_enable":
            return {"ok": True, "tracking": cr.enable_legacy_monitor(
                str(payload.get("monitor_id") or tid),
                confirm=bool(payload.get("confirm")))}
        if action == "search":
            return {"ok": True, "materials": cr.search_materials(
                tid, str(payload.get("keyword") or ""),
                as_of=payload.get("as_of") or None)}
        if action == "chart":
            return {"ok": True, "points": cr.chart_points(
                tid, as_of=payload.get("as_of") or None)}
        if action == "summary":
            return {"ok": True, "summary": cr.summary(
                tid, as_of=payload.get("as_of") or None)}
        if action == "context":
            return {"ok": True, **cr.model_context(
                tid, as_of=payload.get("as_of") or None)}
        if action == "export":
            return {"ok": True, **cr.export_tracking(
                tid, as_of=payload.get("as_of") or None)}
        if action.startswith("schedule_") or action in (
                "pause_all", "resume_all", "run_due", "source_disable",
                "source_enable", "maintenance"):
            return _tracking_schedule_op(store, payload, action, tid)
        if action in ("alerts_home", "alert_list", "alert_read",
                      "alert_snooze", "alert_mute", "alert_unlink",
                      "rule_create", "rule_list", "rule_disable",
                      "alert_settings", "alert_feedback", "alert_evaluate"):
            from thesisfolio.tracking_alerts import TrackingAlerts
            al = TrackingAlerts(store)
            at = str(payload.get("at") or "")
            alert_id = str(payload.get("alert_id") or "")
            if action == "alerts_home":
                return {"ok": True, **al.research_home(
                    at=at, market_updated=payload.get("market_updated"))}
            if action == "alert_list":
                return {"ok": True, "alerts": al.list_alerts(
                    tid, at=at, include_read=bool(payload.get("include_read")))}
            if action == "alert_read":
                return {"ok": True, "alert": al.mark_read(alert_id, at=at)}
            if action == "alert_snooze":
                return {"ok": True, "alert": al.snooze(
                    alert_id, until=str(payload.get("until") or ""), at=at)}
            if action == "alert_mute":
                return {"ok": True, "alert": al.mute(
                    alert_id, scope=str(payload.get("scope") or "stable"),
                    at=at)}
            if action == "alert_unlink":
                return {"ok": True, "alert": al.unlink(alert_id, at=at)}
            if action == "rule_create":
                return {"ok": True, "rule": al.add_rule(
                    tid, str(payload.get("kind") or ""),
                    indicator=str(payload.get("indicator") or ""),
                    operator=str(payload.get("operator") or ""),
                    threshold=payload.get("threshold"),
                    unit=str(payload.get("unit") or ""),
                    source_key=str(payload.get("source_key") or ""),
                    review_at=str(payload.get("review_at") or ""), at=at)}
            if action == "rule_list":
                return {"ok": True, "rules": al.list_rules(tid)}
            if action == "rule_disable":
                return {"ok": True, "rule": al.disable_rule(
                    str(payload.get("rule_id") or ""), at=at)}
            if action == "alert_settings":
                if payload.get("set"):
                    return {"ok": True, "settings": al.set_settings(
                        tid, model_enabled=payload.get("model_enabled"),
                        auto_analysis_enabled=payload.get(
                            "auto_analysis_enabled"),
                        max_tokens_per_call=payload.get("max_tokens_per_call"),
                        min_interval_seconds=payload.get(
                            "min_interval_seconds"),
                        daily_call_cap=payload.get("daily_call_cap"),
                        total_cost_cap=payload.get("total_cost_cap"), at=at)}
                return {"ok": True, "settings": al.get_settings(tid)}
            if action == "alert_feedback":
                return {"ok": True, "feedback": al.record_feedback(
                    alert_id, str(payload.get("label") or ""),
                    note=str(payload.get("note") or ""), at=at)}
            return {"ok": True, "evaluation": al.evaluate(
                tid, model_selected_ids=payload.get("model_selected_ids"),
                at=at)}
        if action.startswith("history_"):
            from thesisfolio.history_review import HistoryReview
            hr = HistoryReview(store)
            rid = str(payload.get("review_id") or "")
            if action == "history_start":
                return {"ok": True, "review": hr.start(
                    str(payload.get("question") or ""),
                    comparison_at=str(payload.get("comparison_at") or ""),
                    keywords=payload.get("keywords") or [],
                    symbols=payload.get("symbols") or [],
                    topics=payload.get("topics") or [],
                    related=[tuple(x) for x in
                             (payload.get("related") or [])],
                    question_id=payload.get("question_id") or None,
                    tracking_id=payload.get("tracking_id") or tid or None,
                    counterexample=bool(payload.get("counterexample")))}
            if action == "history_detail":
                return {"ok": True, "review": hr.get_review(rid)}
            if action == "history_reveal":
                return {"ok": True, "review": hr.get_review(
                    rid, reveal=True)}
            if action == "history_exclude":
                return {"ok": True, "candidate": hr.exclude_candidate(
                    rid, str(payload.get("candidate_id") or ""),
                    excluded=bool(payload.get("excluded", True)))}
            if action == "history_add":
                return {"ok": True, "candidate": hr.add_candidate(
                    rid, str(payload.get("case_type") or ""),
                    str(payload.get("case_id") or ""),
                    anchor_at=str(payload.get("anchor_at") or ""),
                    note=str(payload.get("note") or ""),
                    added_by=str(payload.get("added_by") or "user"))}
            if action == "history_search":
                return {"ok": True, "candidates": hr.search_candidates(
                    rid, keywords=payload.get("keywords") or [],
                    symbols=payload.get("symbols") or [],
                    topics=payload.get("topics") or [],
                    counterexample=bool(payload.get("counterexample")))}
            if action == "history_summary":
                return {"ok": True, "summary": hr.save_summary(
                    rid, str(payload.get("text") or ""),
                    author=str(payload.get("author") or "user"),
                    model=str(payload.get("model") or ""),
                    topic=str(payload.get("topic") or ""),
                    applicability=str(payload.get("applicability") or ""),
                    dimensions=payload.get("dimensions") or [])}
            if action == "history_export":
                return {"ok": True, **hr.export_review(
                    rid, fmt=str(payload.get("format") or "markdown"),
                    reveal=bool(payload.get("reveal")))}
            if action == "history_toggle":
                return {"ok": True, **hr.set_enabled(
                    bool(payload.get("enabled", True)))}
        raise ValueError(f"未知追踪操作：{action}")
    finally:
        store.close()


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
    p = sub.add_parser("watchlist")
    p.add_argument("action", choices=["list", "add", "remove", "move"])
    p.add_argument("symbol", nargs="?", default="")
    p.add_argument("--direction", type=int, default=0)
    p = sub.add_parser("compare")
    p.add_argument("primary")
    p.add_argument("secondary")
    p.add_argument("--interval", default="d")
    p.add_argument("--limit", type=int, default=400)
    p.add_argument("--mode", default="normalized",
                   choices=["normalized", "difference"])
    p.add_argument("--base-date", default=None)
    p = sub.add_parser("instruments")
    p.add_argument("--query", default="")
    p = sub.add_parser("dataset-sample")
    p.add_argument("dataset_id")
    p = sub.add_parser("news-refresh")
    p.add_argument("--source", default="all", choices=["all", "cls", "eia"])
    p = sub.add_parser("news-follow")
    p.add_argument("action", choices=["follow", "unfollow", "list"])
    p.add_argument("target", nargs="?", default="")
    p = sub.add_parser("news-unmerge")
    p.add_argument("material_id")
    sub.add_parser("source-op")  # payload 经 stdin JSON（0.4.7 个人来源）
    sub.add_parser("research-op")  # payload 经 stdin JSON（0.4.8 研究记录）
    sub.add_parser("tracking-op")  # payload 经 stdin JSON（0.5.0 持续追踪）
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
        elif args.cmd == "watchlist":
            out = watchlist_op(args.action, args.symbol, args.direction)
        elif args.cmd == "compare":
            out = compare_payload(args.primary, args.secondary, args.interval,
                                  args.limit, mode=args.mode,
                                  base_date=args.base_date)
        elif args.cmd == "instruments":
            out = instruments_payload(args.query)
        elif args.cmd == "dataset-sample":
            out = dataset_sample_payload(args.dataset_id)
        elif args.cmd == "news-refresh":
            out = news_refresh_op(args.source)
        elif args.cmd == "news-follow":
            out = news_follow_op(args.action, args.target)
        elif args.cmd == "news-unmerge":
            out = news_unmerge_op(args.material_id)
        elif args.cmd == "source-op":
            out = source_op(json.loads(sys.stdin.read() or "{}"))
        elif args.cmd == "research-op":
            out = research_op(json.loads(sys.stdin.read() or "{}"))
        elif args.cmd == "tracking-op":
            out = tracking_op(json.loads(sys.stdin.read() or "{}"))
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
