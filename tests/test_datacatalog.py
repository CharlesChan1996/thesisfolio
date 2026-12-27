import sys
import types
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from thesisfolio import datacatalog  # noqa: E402


def _fake_akshare(monkeypatch, **attrs):
    mod = types.ModuleType("akshare")
    for name, value in attrs.items():
        setattr(mod, name, value)
    monkeypatch.setitem(sys.modules, "akshare", mod)
    return mod


def _em_frame():
    return pd.DataFrame({
        "日期": ["2024-01-02"],
        "开盘": [10.0], "最高": [11.0], "最低": [9.0], "收盘": [10.5],
        "成交量": [100], "成交额": [1000.0],
    })


def _sina_stock_frame():
    return pd.DataFrame({
        "date": ["2024-01-02"],
        "open": [10.0], "high": [11.0], "low": [9.0], "close": [10.5],
        "volume": [100], "amount": [1000.0],
    })


def _sina_index_frame():
    return pd.DataFrame({
        "date": ["2024-01-02"],
        "open": [3000.0], "high": [3050.0], "low": [2980.0], "close": [3020.0],
        "volume": [100000],
    })


def test_beijing_exchange_and_prefix():
    assert datacatalog.stock_exchange("920001") == "BSE"
    assert datacatalog.stock_exchange("830001") == "BSE"
    assert datacatalog.stock_exchange("600519") == "SSE"
    assert datacatalog._sina_prefix("920001", "stock") == "bj920001"


def test_stock_daily_fallback_marks_unadjusted(monkeypatch):
    def fail_em(**kwargs):
        raise RuntimeError("rate limited")

    _fake_akshare(
        monkeypatch,
        stock_zh_a_hist_em=fail_em,
        stock_zh_a_hist_sina=lambda **kwargs: _sina_stock_frame(),
    )
    out = datacatalog.fetch_stock_daily("000001", start="2024-01-01", end="2024-01-31", adjust="qfq")
    assert len(out) == 1
    assert out["adj"].iloc[0] == ""
    assert out["source"].iloc[0] == "akshare:sina"


def test_stock_daily_primary_keeps_qfq(monkeypatch):
    _fake_akshare(monkeypatch, stock_zh_a_hist_em=lambda **kwargs: _em_frame())
    out = datacatalog.fetch_stock_daily("600519", start="2024-01-01", end="2024-01-31", adjust="qfq")
    assert out["adj"].iloc[0] == "qfq"
    assert out["source"].iloc[0] == "akshare:eastmoney"


def test_etf_daily_fallback_marks_unadjusted(monkeypatch):
    def fail_em(**kwargs):
        raise RuntimeError("rate limited")

    _fake_akshare(
        monkeypatch,
        fund_etf_hist_em=fail_em,
        fund_etf_hist_sina=lambda **kwargs: _sina_stock_frame(),
    )
    out = datacatalog.fetch_etf_daily("510300", start="2024-01-01", end="2024-01-31", adjust="qfq")
    assert out["adj"].iloc[0] == ""
    assert out["source"].iloc[0] == "akshare:sina"


def test_index_daily_uses_full_history_start(monkeypatch):
    captured = {}

    def em(**kwargs):
        captured.update(kwargs)
        return _em_frame()

    _fake_akshare(monkeypatch, index_zh_hist_em=em)
    datacatalog.fetch_index_daily("000300")
    assert captured["start_date"] == datacatalog.FULL_HISTORY_START


def test_futures_daily_default_start_is_full_history(monkeypatch):
    captured = {}

    def main_sina(**kwargs):
        captured.update(kwargs)
        return pd.DataFrame({
            "日期": ["2024-01-02"],
            "开盘价": [3500.0], "最高价": [3550.0], "最低价": [3480.0], "收盘价": [3520.0],
            "成交量": [1000], "持仓量": [2000],
        })

    _fake_akshare(monkeypatch, futures_main_sina=main_sina)
    out = datacatalog.fetch_futures_daily("RB0")
    assert captured["start_date"] == datacatalog.FULL_HISTORY_START
    assert len(out) == 1


def test_quote_code_parsing_resolves_000001_collision():
    # 0.4.3-01：裸 000001 有多市场含义，必须让用户选择，不再默认股票
    import pytest
    from thesisfolio.symbol_identity import AmbiguousSymbolError
    with pytest.raises(AmbiguousSymbolError):
        datacatalog._parse_quote_code("000001")
    assert datacatalog._parse_quote_code("idx:000001")[0] == "index"
    assert datacatalog._parse_quote_code("stock:000001")[0] == "stock"
    assert datacatalog._parse_quote_code("000300")[0] == "index"
    assert datacatalog._parse_quote_code("RB0")[0] == "futures"


def test_source_order_config_can_prefer_sina(monkeypatch, tmp_path):
    cfg = tmp_path / "data_sources.toml"
    cfg.write_text('[order]\nstock = ["sina", "eastmoney"]\n', encoding="utf-8")
    monkeypatch.setattr(datacatalog, "DATA_SOURCES_FILE", cfg)
    called = {"em": 0}

    def em(**kwargs):
        called["em"] += 1
        return _em_frame()

    _fake_akshare(
        monkeypatch,
        stock_zh_a_hist_em=em,
        stock_zh_a_hist_sina=lambda **kwargs: _sina_stock_frame(),
    )
    out = datacatalog.fetch_stock_daily("600519", start="2024-01-01", end="2024-01-31", adjust="qfq")
    assert out["source"].iloc[0] == "akshare:sina"
    assert out["adj"].iloc[0] == ""
    assert called["em"] == 0


def test_all_sources_fail_raises(monkeypatch, tmp_path):
    cfg = tmp_path / "data_sources.toml"
    cfg.write_text('[order]\nstock = ["eastmoney", "sina"]\n', encoding="utf-8")
    monkeypatch.setattr(datacatalog, "DATA_SOURCES_FILE", cfg)

    def fail(**kwargs):
        raise RuntimeError("down")

    _fake_akshare(monkeypatch, stock_zh_a_hist_em=fail, stock_zh_a_hist_sina=fail)
    import pytest
    with pytest.raises(RuntimeError):
        datacatalog.fetch_stock_daily("600519", start="2024-01-01", end="2024-01-31", adjust="qfq")
