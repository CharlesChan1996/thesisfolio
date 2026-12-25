import sys
from pathlib import Path

import pandas as pd
import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "scripts"))

from thesisfolio import datalake  # noqa: E402
import data_import  # noqa: E402


@pytest.fixture()
def lake(tmp_path, monkeypatch):
    bars = tmp_path / "bars"
    monkeypatch.setattr(datalake, "BARS_DIR", bars)
    monkeypatch.setattr(datalake, "OVERVIEW_FILE", bars / "_overview.json")
    return bars


def _df(rows, adj):
    return pd.DataFrame(rows).assign(adj=adj)


def test_update_adjusted_daily_refetches_full_and_replaces(lake, monkeypatch):
    old = pd.DataFrame([
        dict(datetime="2024-01-02", open_price=10, high_price=11, low_price=9, close_price=10.5, volume=100),
        dict(datetime="2024-01-03", open_price=10.5, high_price=11.5, low_price=10, close_price=11.0, volume=120),
    ])
    datalake.write_bars(old, symbol="600519", exchange="SSE", interval="d", market="stock",
                        source="akshare", adjust="qfq")
    calls = []

    def fake_fetch(market, symbol, interval, start, end, adjust):
        calls.append((market, symbol, interval, start, adjust))
        return _df([
            dict(datetime="2024-01-02", open_price=10, high_price=11, low_price=9, close_price=10.5, volume=100),
            dict(datetime="2024-01-03", open_price=10.5, high_price=11.5, low_price=10, close_price=11.0, volume=120),
            dict(datetime="2024-01-04", open_price=11.0, high_price=12.0, low_price=10.5, close_price=11.8, volume=150),
        ], "qfq")

    monkeypatch.setattr(data_import, "fetch", fake_fetch)
    res = data_import.do_update(log=lambda *_: None)
    assert res and res[0]["ok"] is True
    assert calls[0][3] == "2024-01-02"
    assert calls[0][4] == "qfq"
    out = datalake.query_bars(symbol="600519", interval="d")
    assert len(out) == 3
    assert datalake.load_overview()[0]["adj"] == "qfq"


def test_update_adjusted_daily_refuses_unadjusted_fallback(lake, monkeypatch):
    old = pd.DataFrame([
        dict(datetime="2024-01-02", open_price=10, high_price=11, low_price=9, close_price=10.5, volume=100),
        dict(datetime="2024-01-03", open_price=10.5, high_price=11.5, low_price=10, close_price=11.0, volume=120),
    ])
    datalake.write_bars(old, symbol="600519", exchange="SSE", interval="d", market="stock",
                        source="akshare", adjust="qfq")
    monkeypatch.setattr(data_import, "fetch", lambda *a: _df([
        dict(datetime="2024-01-02", open_price=9.8, high_price=10.8, low_price=8.8, close_price=10.2, volume=90),
    ], ""))
    res = data_import.do_update(log=lambda *_: None)
    assert res and res[0]["ok"] is False
    out = datalake.query_bars(symbol="600519", interval="d")
    assert len(out) == 2
    assert list(out["close_price"]) == [10.5, 11.0]


def test_import_adjusted_replaces_instead_of_merging(lake, monkeypatch):
    old = pd.DataFrame([
        dict(datetime="2024-01-02", open_price=10, high_price=11, low_price=9, close_price=10.5, volume=100),
    ])
    datalake.write_bars(old, symbol="600519", exchange="SSE", interval="d", market="stock",
                        source="akshare", adjust="qfq")
    monkeypatch.setattr(data_import, "fetch", lambda *a: _df([
        dict(datetime="2024-01-02", open_price=9.5, high_price=10.5, low_price=8.5, close_price=10.0, volume=90),
        dict(datetime="2024-01-03", open_price=10.0, high_price=11.0, low_price=9.5, close_price=10.8, volume=110),
    ], "qfq"))
    res = data_import.do_import("stock", ["600519"], interval="d", adjust="qfq", log=lambda *_: None)
    assert res and res[0]["ok"] is True
    out = datalake.query_bars(symbol="600519", interval="d")
    assert len(out) == 2
    assert list(out["close_price"]) == [10.0, 10.8]


def test_import_records_actual_source_from_fetch(lake, monkeypatch):
    def fake_fetch(market, symbol, interval, start, end, adjust):
        return pd.DataFrame([
            dict(datetime="2024-01-02", open_price=10, high_price=11, low_price=9, close_price=10.5, volume=100),
        ]).assign(adj="", source="akshare:sina")
    monkeypatch.setattr(data_import, "fetch", fake_fetch)
    res = data_import.do_import("stock", ["600519"], interval="d", adjust="qfq", log=lambda *_: None)
    assert res and res[0]["ok"] is True
    assert datalake.load_overview()[0]["source"] == "akshare:sina"
    out = datalake.query_bars(symbol="600519", interval="d")
    assert out["source"].iloc[0] == "akshare:sina"
