import sys
from pathlib import Path

import pandas as pd
import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from quantstudio import datalake  # noqa: E402


@pytest.fixture()
def lake(tmp_path, monkeypatch):
    bars = tmp_path / "bars"
    monkeypatch.setattr(datalake, "BARS_DIR", bars)
    monkeypatch.setattr(datalake, "OVERVIEW_FILE", bars / "_overview.json")
    return bars


def _frame(rows):
    return pd.DataFrame(rows)


def test_write_and_query_roundtrip(lake):
    df = _frame([
        dict(datetime="2024-01-02", open_price=10, high_price=11, low_price=9, close_price=10.5, volume=100),
        dict(datetime="2024-01-03", open_price=10.5, high_price=11.5, low_price=10, close_price=11.0, volume=120),
    ])
    entry = datalake.write_bars(df, symbol="TEST", exchange="SSE", interval="d", market="stock", source="file")
    assert entry["count"] == 2
    assert entry["symbol"] == "TEST" and entry["exchange"] == "SSE"
    assert (lake / "d" / "TEST_SSE.parquet").exists()

    out = datalake.query_bars(symbol="TEST", interval="d")
    assert len(out) == 2
    assert list(out["close_price"]) == [10.5, 11.0]
    assert len(datalake.summary()) == 1


def test_merge_dedupes_by_datetime(lake):
    df1 = _frame([dict(datetime="2024-01-02", open_price=10, high_price=11, low_price=9, close_price=10.5, volume=100)])
    df2 = _frame([
        dict(datetime="2024-01-02", open_price=10, high_price=11, low_price=9, close_price=10.6, volume=110),
        dict(datetime="2024-01-03", open_price=10.6, high_price=11.5, low_price=10, close_price=11.2, volume=120),
    ])
    datalake.write_bars(df1, symbol="X", exchange="SHFE", interval="d", market="futures", source="akshare")
    entry = datalake.write_bars(df2, symbol="X", exchange="SHFE", interval="d", market="futures", source="akshare")
    assert entry["count"] == 2
    out = datalake.query_bars(symbol="X", interval="d")
    assert list(out["close_price"]) == [10.6, 11.2]


def test_replace_mode(lake):
    df1 = _frame([dict(datetime="2024-01-02", open_price=1, high_price=1, low_price=1, close_price=1, volume=1)])
    datalake.write_bars(df1, symbol="Y", exchange="SSE", interval="d", market="custom", source="file")
    df2 = _frame([dict(datetime="2024-02-01", open_price=2, high_price=2, low_price=2, close_price=2, volume=2)])
    entry = datalake.write_bars(df2, symbol="Y", exchange="SSE", interval="d", market="custom", source="file", replace=True)
    assert entry["count"] == 1
    assert pd.Timestamp(entry["start"]).month == 2
