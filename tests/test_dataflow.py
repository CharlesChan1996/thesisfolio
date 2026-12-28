import sys
from datetime import datetime
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "scripts"))

from thesisfolio import dataflow, datalake  # noqa: E402
from thesisfolio import paths  # noqa: E402
from thesisfolio.config import load_backtest_config, load_settings  # noqa: E402
import data_import  # noqa: E402


@pytest.fixture()
def lake(tmp_path, monkeypatch):
    bars = tmp_path / "bars"
    monkeypatch.setattr(datalake, "BARS_DIR", bars)
    monkeypatch.setattr(datalake, "OVERVIEW_FILE", bars / "_overview.json")
    return bars


def _cfg(tmp_path, start="2026-12-17"):
    p = tmp_path / "test_cfg.toml"
    p.write_text(
        f'''name = "test_cfg"
description = "test"
strategy = "strategies.sma_cross:SmaCrossStrategy"

[data]
source = "db"
vt_symbols = ["RB0.SHFE"]
interval = "1m"
start = {start}
end = "latest"

[cost]
capital = 1_000_000
rate = 0.0001
''',
        encoding="utf-8",
    )
    return p


def test_config_requirements_infer_market_and_adjust(lake, tmp_path):
    p = _cfg(tmp_path, start="2026-12-17")
    cfg = load_backtest_config(p)
    reqs = dataflow.config_requirements(cfg, [])
    assert len(reqs) == 1
    assert reqs[0]["market"] == "futures"
    assert reqs[0]["adjust"] == ""
    assert reqs[0]["symbol"] == "RB0" and reqs[0]["exchange"] == "SHFE"


def test_assess_requirement_date_granularity_for_intraday(lake, tmp_path):
    p = _cfg(tmp_path, start="2026-12-17")
    cfg = load_backtest_config(p)
    req = dataflow.config_requirements(cfg, [])[0]
    entries = [dict(symbol="RB0", exchange="SHFE", interval="1m", market="futures", adj="",
                    count=2, start="2026-12-17 21:13:00", end="2026-12-22 15:00:00")]
    # 0.4.3-03：只见起止两端不能判全，标覆盖待核对
    res = dataflow.assess_requirement(req, entries)
    assert res["status"] == "unknown"
    assert res["coverage"]["label"] == "覆盖待核对"


def test_assess_requirement_missing_and_partial(lake, tmp_path):
    p = _cfg(tmp_path, start="2026-12-17")
    cfg = load_backtest_config(p)
    req = dataflow.config_requirements(cfg, [])[0]
    assert dataflow.assess_requirement(req, [])["status"] == "missing"
    entries = [dict(symbol="RB0", exchange="SHFE", interval="1m", market="futures", adj="",
                    count=2, start="2026-12-18 09:00:00", end="2026-12-22 15:00:00")]
    assert dataflow.assess_requirement(req, entries)["status"] == "partial"


def test_index_minute_unsupported(lake, tmp_path):
    p = tmp_path / "idx.toml"
    p.write_text('''name="idx"
strategy="strategies.sma_cross:SmaCrossStrategy"
[data]
source="db"
vt_symbols=["000300.SSE"]
interval="1m"
start=2026-12-17
end="latest"
''', encoding="utf-8")
    cfg = load_backtest_config(p)
    req = dataflow.config_requirements(cfg, [])[0]
    assert req["market"] == "index"
    assert dataflow.assess_requirement(req, [])["status"] == "unsupported"


def test_ensure_config_downloads_once_then_skips(lake, tmp_path, monkeypatch):
    import pandas as pd
    p = _cfg(tmp_path, start="2026-12-17")
    calls = []

    def fake_fetch(market, symbol, interval, start, end, adjust):
        calls.append((market, symbol, interval, start, end, adjust))
        return pd.DataFrame([
            # 含请求首日 12-17 的日盘根；只有 21:13 夜盘根时交易日已是 12-18，
            # 首日实际未覆盖（0.4.3-03 复查按交易日比对）
            dict(datetime="2026-12-17 09:00:00", open_price=3490, high_price=3500, low_price=3480, close_price=3495, volume=9),
            dict(datetime="2026-12-17 21:13:00", open_price=3500, high_price=3510, low_price=3490, close_price=3505, volume=10),
            dict(datetime="2026-12-17 21:14:00", open_price=3505, high_price=3515, low_price=3500, close_price=3512, volume=11),
        ]).assign(adj="")

    monkeypatch.setattr(data_import, "fetch", fake_fetch)
    res1 = data_import.ensure_config(str(p), log=lambda *_: None)
    assert res1 and res1[0]["ok"] is True
    assert res1[0]["action"] == "fetch"
    assert calls and calls[0][2] == "1m" and calls[0][3] == "2026-12-17"
    assert len(datalake.load_overview()) == 1

    res2 = data_import.ensure_config(str(p), log=lambda *_: None)
    assert res2 and res2[0]["ok"] is True
    assert res2[0]["action"] == "skip"
    assert len(calls) == 1


def test_ensure_config_reports_remaining_gap(lake, tmp_path, monkeypatch):
    import pandas as pd
    p = _cfg(tmp_path, start="2026-12-10")
    monkeypatch.setattr(data_import, "fetch", lambda *a: pd.DataFrame([
        dict(datetime="2026-12-17 21:13:00", open_price=3500, high_price=3510, low_price=3490, close_price=3505, volume=10),
    ]).assign(adj=""))
    res = data_import.ensure_config(str(p), log=lambda *_: None)
    assert res and res[0]["ok"] is False
    assert "起始不足" in res[0]["error"]


def test_data_root_env_override(tmp_path, monkeypatch):
    monkeypatch.setenv("THESISFOLIO_DATA_DIR", str(tmp_path / "qsdata"))
    assert paths.data_root() == (tmp_path / "qsdata").resolve()
    s = load_settings()
    assert s.results_dir == (tmp_path / "qsdata" / "results")
    assert s.reference_dir == ROOT / "reference"
