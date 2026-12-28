"""AI 工具/扩展调用的数据接口（JSON 输出）。读数据湖 + AKShare 实时行情 + 自选股管理。"""
from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from thesisfolio import datacatalog as cat  # noqa: E402
from thesisfolio import datalake, result_feedback  # noqa: E402

WATCHLIST_FILE = datalake.DATA_DIR / "watchlist.json"


# ---------------- 自选股 ----------------
def load_watchlist() -> list[dict]:
    if WATCHLIST_FILE.exists():
        try:
            d = json.loads(WATCHLIST_FILE.read_text(encoding="utf-8"))
            if isinstance(d, list):
                return [x if isinstance(x, dict) else {"code": str(x)} for x in d]
        except Exception:
            pass
    return []


def save_watchlist(items: list[dict]) -> None:
    WATCHLIST_FILE.parent.mkdir(parents=True, exist_ok=True)
    WATCHLIST_FILE.write_text(json.dumps(items, ensure_ascii=False, indent=2), encoding="utf-8")


# ---------------- 输出格式 ----------------
def _bars_table(df: pd.DataFrame, limit: int) -> str:
    if not len(df):
        return "(无数据)"
    cols = ["datetime", "open_price", "high_price", "low_price", "close_price", "volume", "open_interest"]
    d = df.tail(limit)[cols].copy()
    d["datetime"] = pd.to_datetime(d["datetime"]).dt.strftime("%Y-%m-%d %H:%M")
    return d.to_string(index=False)


def main(argv=None):
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd")

    sub.add_parser("overview")
    p_bar = sub.add_parser("bars")
    p_bar.add_argument("symbol")
    p_bar.add_argument("--interval", default="d")
    p_bar.add_argument("--start", default=None)
    p_bar.add_argument("--end", default=None)
    p_bar.add_argument("--limit", type=int, default=30)
    p_bar.add_argument("--exchange", default=None,
                       help="同号代码消歧，如 000001 --exchange SZSE；也可直接传 000001.SZSE / stock:000001")
    p_bar.add_argument("--market", default=None,
                       help="同号代码消歧，如 --market stock / index")
    p_bar.add_argument("--json", action="store_true")

    p_q = sub.add_parser("quote")
    p_q.add_argument("codes", nargs="+")

    p_w = sub.add_parser("watchlist")
    p_w.add_argument("action", choices=["list", "add", "remove", "quotes"])
    p_w.add_argument("symbols", nargs="*")

    sub.add_parser("catalog")

    a = ap.parse_args(argv)
    if a.cmd == "overview":
        rows = datalake.summary()
        print(json.dumps(dict(datasets=rows, total=len(rows),
                              total_rows=sum(r["count"] for r in rows)), ensure_ascii=False))
        return 0
    if a.cmd == "catalog":
        fut = cat.futures_main_list(refresh=False)
        print(json.dumps(dict(futures=fut, indices=[dict(symbol=c, name=n, exchange=e) for c, n, e in cat.INDEX_DEFAULTS],
                              etf=[dict(symbol=c, name=n, exchange=e) for c, n, e in cat.ETF_DEFAULTS]),
                         ensure_ascii=False))
        return 0
    if a.cmd == "bars":
        # 经统一身份选唯一数据集：同号多份未消歧报错要求选择，不混读
        selected = result_feedback.select_dataset(
            a.symbol, a.interval, exchange=a.exchange, market=a.market)
        if selected["needs_choice"]:
            feedback = result_feedback.feedback_for_dataset(
                selected["symbol"], a.exchange, a.interval)
            print(json.dumps(
                dict(ok=False, needs_choice=True,
                     candidates=selected["candidates"],
                     error=feedback.get("error")),
                ensure_ascii=False))
            return 1
        entry = selected["entry"]
        if entry is None:
            df = datalake.query_bars(symbol=selected["symbol"],
                                     interval=a.interval)
        else:
            df = datalake.query_bars(
                symbol=selected["symbol"], interval=a.interval,
                start=a.start, end=a.end,
                exchange=entry.get("exchange") or None,
                market=entry.get("market") or None)
        if a.json:
            print(df.tail(a.limit).to_json(orient="records", force_ascii=False, date_format="iso"))
        else:
            label = selected["symbol"]
            if selected["exchange"]:
                label = f"{label}.{selected['exchange']}"
            print(f"{label} {a.interval} rows={len(df)}")
            print(_bars_table(df, a.limit))
        return 0
    if a.cmd == "quote":
        print(json.dumps(cat.quotes(a.codes), ensure_ascii=False))
        return 0
    if a.cmd == "watchlist":
        items = load_watchlist()
        if a.action == "list":
            print(json.dumps(items, ensure_ascii=False))
            return 0
        if a.action == "add":
            for s in a.symbols:
                s = s.strip()
                if s and not any(x["code"] == s for x in items):
                    items.append({"code": s})
            save_watchlist(items)
            print(json.dumps(items, ensure_ascii=False))
            return 0
        if a.action == "remove":
            drop = {s.strip() for s in a.symbols}
            items = [x for x in items if x["code"] not in drop]
            save_watchlist(items)
            print(json.dumps(items, ensure_ascii=False))
            return 0
        if a.action == "quotes":
            codes = [x["code"] for x in items]
            qs = cat.quotes(codes) if codes else []
            print(json.dumps(qs, ensure_ascii=False))
            return 0
    ap.print_help()
    return 0


if __name__ == "__main__":
    sys.exit(main())
