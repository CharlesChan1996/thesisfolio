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
                    if isinstance(x, dict):
                        code = str(x.get("code") or "").strip()
                        if code:
                            entries.append({"code": code, "name": str(x.get("name") or code)})
                    elif str(x).strip():
                        entries.append({"code": str(x).strip(), "name": str(x).strip()})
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
            from thesisfolio import datalake
            df = datalake.query_bars(symbol=code.split(":", 1)[-1], interval="d")
            if df is not None and len(df):
                last = df.iloc[-1]
                row.update({"date": str(last["datetime"])[:10], "close": float(last["close_price"]),
                            "source": str(last.get("source") or ""), "unit": ""})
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


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="v0.4.1 工作台本地数据接口")
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("materials")
    p.add_argument("--limit", type=int, default=50)
    p = sub.add_parser("seed-demo")
    p.add_argument("--fixtures", default=str(ROOT / "fixtures" / "v0.4.1"))
    p.add_argument("--data-dir", default=None)
    p.add_argument("--research-dir", default=None)
    args = ap.parse_args(argv)
    try:
        if args.cmd == "materials":
            out = load_materials(limit=args.limit)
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
