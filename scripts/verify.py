"""判断验证：到期预测按本地数据湖确定性结算（只使用预测时点之后的数据）。

用法：
  python scripts/verify.py [--now 2026-12-31] [--dry-run]
  python scripts/verify.py --symbol JM0 --now 2026-12-31

守卫（0.4.3-06，thesisfolio/verification_guard.py；v0.7.0 增冻结口径/
同日盘中/输入指纹）：
- 合约身份、基准时间、完整到期区间、价格口径全部可确认才结算并标 verified；
  任一无法确认返回 pending_review + 待核对原因，不写 outcome、不关预测。
- 缺行情、部分到期数据（末根陈旧/中间缺行/覆盖待核对）不拿旧价结算。
- 手填/旧 outcome 不进可信统计；预测未被 verified 关闭时，守卫全过可
  supersede 补一条 verified，旧记录保留。
- 同一结算输入重跑指纹一致、不重复计数；数据修订后指纹变化，写入新
  verified 并保留旧结果可回查，统计只数最新一条。已验证但数据后来
  缺失时保留旧结果并报告待核对，不删除。
结算口径：
- 基准价：基准时点前最后一根已可用 K 线收盘；手填 baseline_price 须与之
  一致（同口径对照），否则待核对
- 结果价：基准后、到期时刻前已可用的最后一根 K 线收盘；日期型到期为
  到期日收盘，收盘前不结算；时刻型到期不用到期后才可用的根
- direction_hit：long=end>base，short=end<base，neutral=abs(change)<=1%
- max_adverse：区间内不利偏移百分比（long 取最低价，short 取最高价）
数值全部由代码确定性计算，不让 LLM 编造。
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from thesisfolio import datalake, paths  # noqa: E402
from thesisfolio.coverage_calendar import TradingCalendar  # noqa: E402
from thesisfolio.research_store import ResearchStore, normalize_dt, now_iso  # noqa: E402
from thesisfolio.symbol_identity import resolve_symbol  # noqa: E402
from thesisfolio.verification_guard import assess_prediction  # noqa: E402


def _naive_shanghai(ts: Any) -> pd.Timestamp | None:
    if ts is None or str(ts).strip() == "":
        return None
    t = pd.Timestamp(ts)
    if t.tzinfo is not None:
        t = (t.tz_convert("UTC") + pd.Timedelta(hours=8)).tz_localize(None)
    return t


def _dataset_for(identity, interval: str) -> dict | None:
    """只认身份完全对上的数据集（symbol+exchange+market+interval）。"""
    for entry in datalake.load_overview():
        if (str(entry.get("symbol") or "").upper() == identity.symbol.upper()
                and str(entry.get("exchange") or "").upper() == identity.exchange
                and str(entry.get("market") or "") == identity.market
                and str(entry.get("interval") or "") == interval):
            return entry
    return None


def _candidates(store: ResearchStore, symbol: str | None) -> list[dict]:
    """open 预测 + settled 预测（含已验证：复核数据修订，指纹不变不重写）。"""
    preds = store.list_predictions(limit=10000)
    out = []
    for p in preds:
        if symbol and str(p.get("symbol") or "").upper() != str(symbol).upper():
            continue
        if p.get("status") in ("open", "settled"):
            out.append(p)
    return out


def verify_predictions(store: ResearchStore, *, now: Any = None, dry_run: bool = False,
                       symbol: str | None = None,
                       calendar: TradingCalendar | None = None) -> list[dict]:
    now_iso_val = normalize_dt(now, now_iso()) or now_iso()
    now_ts = _naive_shanghai(now_iso_val).to_pydatetime()
    results: list[dict] = []
    for p in _candidates(store, symbol):
        pid = p["id"]
        interval = str(p.get("interval") or "d")
        # 身份先行：解析不了就不查湖，避免同名数据串市场
        dataset, bars = None, None
        try:
            ident = resolve_symbol(str(p.get("symbol") or ""))
        except Exception:
            ident = None  # 身份原因由 assess_prediction 统一给出
        if ident is not None:
            dataset = _dataset_for(ident, interval)
            if dataset is not None:
                try:
                    bars = datalake.query_bars(symbol=ident.symbol, interval=interval,
                                               exchange=ident.exchange, market=ident.market)
                except Exception as exc:
                    results.append({"prediction_id": pid, "status": "pending_review",
                                    "verification_status": "pending_review",
                                    "reasons": [f"行情读取失败，无法确认到期区间：{exc}"],
                                    "reason": f"行情读取失败，无法确认到期区间：{exc}"})
                    continue
        verdict = assess_prediction(p, bars=bars, dataset=dataset,
                                    now=now_ts, calendar=calendar)
        existing = p.get("outcome")
        existing_verified = (existing if existing and
                             existing.get("verification_status") == "verified"
                             else None)
        if verdict["status"] != "ready":
            status = "pending" if verdict["status"] == "pending" else "pending_review"
            entry = {"prediction_id": pid, "status": status,
                     "verification_status": status,
                     "reasons": verdict["reasons"],
                     "reason": "；".join(verdict["reasons"])}
            if existing_verified:
                # 已有可信结果保留不删；本次无法复核如实报告
                entry["existing_verified_outcome_id"] = existing_verified["id"]
            results.append(entry)
            continue
        base_price = verdict["baseline_price"]
        window = verdict["window"]
        end_price = float(verdict["end_row"]["close_price"])
        change_pct = (end_price - base_price) / base_price * 100
        direction = str(p.get("direction") or "neutral").lower()
        if direction == "long":
            hit = end_price > base_price
            adverse = (float(window["low_price"].min()) - base_price) / base_price * 100
        elif direction == "short":
            hit = end_price < base_price
            adverse = (base_price - float(window["high_price"].max())) / base_price * 100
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
        from thesisfolio.prediction_review import input_fingerprint
        provenance = dict(verdict["provenance"])
        provenance["input_fingerprint"] = input_fingerprint(
            p, provenance, window.to_dict("records"))
        if existing_verified and (existing_verified.get("provenance") or {}).get(
                "input_fingerprint") == provenance["input_fingerprint"]:
            results.append({"prediction_id": pid, "status": "already_verified",
                            "verification_status": "verified",
                            "outcome": existing_verified,
                            "input_fingerprint": provenance["input_fingerprint"]})
            continue
        payload = dict(
            prediction_id=pid, settled_at=now_iso_val, price=end_price,
            change_pct=round(change_pct, 6), direction_hit=1 if hit else 0,
            max_adverse=round(adverse, 6) if adverse is not None else None,
            note="; ".join(note_parts), provenance=provenance)
        if dry_run:
            results.append({"prediction_id": pid, "status": "would_settle",
                            "verification_status": "verified", **payload})
        else:
            out = store.record_outcome(
                pid, settled_at=now_iso_val, price=end_price,
                change_pct=round(change_pct, 6), direction_hit=1 if hit else 0,
                max_adverse=round(adverse, 6) if adverse is not None else None,
                note="; ".join(note_parts), verification_status="verified",
                provenance=provenance)
            results.append({"prediction_id": pid, "status": "settled",
                            "verification_status": "verified", "outcome": out})
    return results


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="到期预测确定性结算（守卫全过才标已验证）")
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
