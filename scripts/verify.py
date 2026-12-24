"""判断验证：到期预测按本地数据湖确定性结算（只使用预测时点之后的数据）。

用法：
  python scripts/verify.py [--now 2026-12-31] [--dry-run]
  python scripts/verify.py --symbol JM --now 2026-12-31

结算口径：
- 基准价：prediction.baseline_price；未提供时取 baseline_at（或 created_at）及之前的最后一根日线收盘
- 结果价：baseline_at < datetime <= expiry 的最后一根K线收盘（严格排除预测时点之前/当时的数据）
- direction_hit：long=end>base，short=end<base，neutral=abs(change)<=1%（默认阈值，可在 settlement_rule 注明）
- max_adverse：区间内不利偏移百分比（long 取最低价，short 取最高价）
数值全部由代码确定性计算，不让 LLM 编造；结果写入 outcome，预测状态更新为 settled。
"""
from __future__ import annotations

import argparse
import json
import sys
from datetime import timedelta, timezone
from pathlib import Path
from typing import Any

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from thesisfolio import datalake, paths  # noqa: E402
from thesisfolio.research_store import ResearchStore, TZ, normalize_dt, now_iso  # noqa: E402


def _naive_shanghai(ts: Any) -> pd.Timestamp | None:
    if ts is None or str(ts).strip() == "":
        return None
    t = pd.Timestamp(ts)
    if t.tzinfo is not None:
        t = (t.tz_convert("UTC") + pd.Timedelta(hours=8)).tz_localize(None)
    return t


def verify_predictions(store: ResearchStore, *, now: Any = None, dry_run: bool = False,
                       symbol: str | None = None) -> list[dict]:
    now_iso_val = normalize_dt(now, now_iso()) or now_iso()
    now_ts = _naive_shanghai(now_iso_val)
    results: list[dict] = []
    preds = store.list_predictions(status="open")
    for p in preds:
        pid = p["id"]
        if symbol and str(p.get("symbol") or "").upper() != str(symbol).upper():
            continue
        expiry = _naive_shanghai(p.get("expiry"))
        if expiry is None:
            results.append({"prediction_id": pid, "status": "skipped", "reason": "no expiry"})
            continue
        if expiry > now_ts:
            results.append({"prediction_id": pid, "status": "pending", "reason": "not expired yet"})
            continue
        base_at = _naive_shanghai(p.get("baseline_at") or p.get("created_at"))
        interval = p.get("interval") or "d"
        df = datalake.query_bars(symbol=p["symbol"], interval=interval)
        if df is None or df.empty:
            results.append({"prediction_id": pid, "status": "skipped",
                            "reason": f"no local data for {p['symbol']} {interval}"})
            continue
        df = df.copy()
        dts = pd.to_datetime(df["datetime"])
        if dts.dt.tz is not None:
            dts = (dts.dt.tz_convert("UTC") + pd.Timedelta(hours=8)).dt.tz_localize(None)
        df["datetime"] = dts
        base_price = p.get("baseline_price")
        if base_price is None:
            before = df[df["datetime"] <= base_at] if base_at is not None else df.iloc[0:0]
            if before.empty:
                results.append({"prediction_id": pid, "status": "skipped",
                                "reason": "no baseline price/bars at or before prediction time"})
                continue
            base_price = float(before.iloc[-1]["close_price"])
        base_price = float(base_price)
        after = df[(df["datetime"] > base_at) & (df["datetime"] <= expiry)] if base_at is not None else df[df["datetime"] <= expiry]
        if after.empty:
            results.append({"prediction_id": pid, "status": "skipped",
                            "reason": "no post-prediction bars within expiry window"})
            continue
        end_row = after.iloc[-1]
        end_price = float(end_row["close_price"])
        change_pct = (end_price - base_price) / base_price * 100 if base_price else 0.0
        direction = str(p.get("direction") or "neutral").lower()
        if direction == "long":
            hit = end_price > base_price
            adverse = (float(after["low_price"].min()) - base_price) / base_price * 100 if base_price else None
        elif direction == "short":
            hit = end_price < base_price
            adverse = (base_price - float(after["high_price"].max())) / base_price * 100 if base_price else None
        else:
            hit = abs(change_pct) <= 1.0
            adverse = None
        target_hit = None
        if p.get("target_low") is not None and p.get("target_high") is not None:
            target_hit = float(p["target_low"]) <= end_price <= float(p["target_high"])
        note_parts = [f"base={base_price:.6g}", f"end={end_price:.6g}"]
        if target_hit is not None:
            note_parts.append(f"target_hit={target_hit}")
        if p.get("settlement_rule"):
            note_parts.append(f"rule={p['settlement_rule']}")
        outcome_payload = dict(
            prediction_id=pid, settled_at=now_iso_val, price=end_price,
            change_pct=round(change_pct, 6), direction_hit=1 if hit else 0,
            max_adverse=round(adverse, 6) if adverse is not None else None,
            note="; ".join(note_parts),
        )
        if dry_run:
            results.append({"prediction_id": pid, "status": "would_settle", **outcome_payload})
        else:
            out = store.record_outcome(
                pid, settled_at=now_iso_val, price=end_price, change_pct=round(change_pct, 6),
                direction_hit=1 if hit else 0,
                max_adverse=round(adverse, 6) if adverse is not None else None,
                note="; ".join(note_parts))
            results.append({"prediction_id": pid, "status": "settled", "outcome": out})
    return results


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="到期预测确定性结算（只用预测时点之后的数据）")
    ap.add_argument("--db", default=None)
    ap.add_argument("--research-dir", default=None)
    ap.add_argument("--now", default=None, help="结算时点（默认当前时间）")
    ap.add_argument("--symbol", default=None)
    ap.add_argument("--dry-run", action="store_true")
    args = ap.parse_args(argv)
    db = Path(args.db) if args.db else paths.research_db()
    rdir = Path(args.research_dir) if args.research_dir else paths.research_root()
    store = ResearchStore(db, rdir)
    try:
        results = verify_predictions(store, now=args.now, dry_run=args.dry_run, symbol=args.symbol)
        print(json.dumps({"ok": True, "at": normalize_dt(args.now, now_iso()) or now_iso(),
                          "results": results}, ensure_ascii=False, indent=2, default=str))
        return 0
    except Exception as e:
        print(json.dumps({"ok": False, "error": f"{type(e).__name__}: {e}"}, ensure_ascii=False))
        return 1
    finally:
        store.close()


if __name__ == "__main__":
    sys.exit(main())
