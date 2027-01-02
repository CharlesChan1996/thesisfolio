#!/usr/bin/env python3
"""候选上游试取/清单（0.4.10-05）。

  python scripts/upstream_trial.py --list            # 四桶清单（离线）
  python scripts/upstream_trial.py --trial [ID ...]  # 真实试取（联网，逐条隔离）
  python scripts/upstream_trial.py --disable ID / --enable ID

试取有样本只记 sample_ok 待样本对照，不标已验证；遵守各站点条款、勿高频。
"""
from __future__ import annotations

import argparse
import json
import sys
import urllib.error
import urllib.request
from datetime import datetime, timedelta, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from thesisfolio import dataset_catalog as dc  # noqa: E402
from thesisfolio import paths, upstream_trial as ut  # noqa: E402

TZ = timezone(timedelta(hours=8))


def _opener(url: str):
    req = urllib.request.Request(
        url, headers={"User-Agent": "thesisfolio/0.4.10 (local research)"})
    try:
        with urllib.request.urlopen(req, timeout=20) as resp:
            return resp.status, resp.read()
    except urllib.error.HTTPError as e:
        return e.code, e.read() if hasattr(e, "read") else b""


def _ak_call(endpoint: str):
    import akshare as ak  # type: ignore
    fn = getattr(ak, endpoint, None)
    if fn is None:
        raise RuntimeError(f"AKShare 无入口 {endpoint}")
    df = fn()
    return df.to_dict("records") if hasattr(df, "to_dict") else list(df or [])


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--list", action="store_true", help="四桶清单（离线）")
    ap.add_argument("--trial", nargs="*", metavar="ID",
                    help="真实试取指定候选 ID（不给则全部）")
    ap.add_argument("--disable", metavar="ID")
    ap.add_argument("--enable", metavar="ID")
    ap.add_argument("--root", default="", help="数据根目录（默认 THESISFOLIO_DATA_DIR）")
    args = ap.parse_args()
    root = Path(args.root) if args.root else paths.data_root()
    candidates = dc.import_channel_candidates()
    by_id = {c.id: c for c in candidates}
    at = datetime.now(TZ).isoformat(timespec="seconds")

    if args.disable or args.enable:
        cid = args.disable or args.enable
        if cid not in by_id:
            print(json.dumps({"ok": False, "error": f"未知候选 {cid}"},
                             ensure_ascii=False))
            return 2
        saved = ut.set_candidate_enabled(root, by_id[cid],
                                         enabled=bool(args.enable))
        print(json.dumps({"ok": True, "id": cid, "status": saved.status},
                         ensure_ascii=False))
        return 0
    if args.trial is not None:
        wanted = args.trial or [c.id for c in candidates]
        unknown = [i for i in wanted if i not in by_id]
        if unknown:
            print(json.dumps({"ok": False, "error": f"未知候选 {unknown}"},
                             ensure_ascii=False))
            return 2
        out = ut.trial_candidates(
            root, [by_id[i] for i in wanted],
            opener=_opener, ak_call=_ak_call, at=at)
        print(json.dumps({"ok": True, "results": out}, ensure_ascii=False,
                         indent=1))
        return 0
    inv = ut.upstream_inventory(candidates, root=root)
    print(json.dumps(inv, ensure_ascii=False, indent=1))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
