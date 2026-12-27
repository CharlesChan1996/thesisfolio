"""0.4.3-02 统一价格、单位和复权口径。"""
import math

import pandas as pd
import pytest

from thesisfolio import datalake
from thesisfolio.price_caliber import (
    CaliberError, PriceCaliber, caliber_for_identity, check_batch_caliber,
)
from thesisfolio.symbol_identity import resolve_symbol


def test_price_kinds_distinguished():
    for kind in ("latest", "close", "settlement", "delayed"):
        c = PriceCaliber(price_kind=kind, exchange="DCE", currency="CNY",
                         unit="元/吨", publisher="大连商品交易所", channel="akshare-sina")
        assert c.price_kind == kind
    with pytest.raises(CaliberError):
        PriceCaliber(price_kind="whatever", exchange="DCE", currency="CNY",
                     unit="元/吨", publisher="x", channel="y")


def test_caliber_shows_exchange_currency_unit_publisher_channel():
    c = caliber_for_identity(resolve_symbol("M0"), price_kind="close",
                             publisher="大连商品交易所", channel="akshare-sina")
    d = c.to_dict()
    assert d["exchange"] == "DCE" and d["currency"] == "CNY"
    assert d["unit"] and d["publisher"] == "大连商品交易所" and d["channel"] == "akshare-sina"
    # 主连拼接规则未知时如实注明，不虚构
    assert d["continuous_rule"] == "unknown"


def test_specific_contract_no_continuous_note_needed():
    c = caliber_for_identity(resolve_symbol("RB2510"), price_kind="settlement",
                             publisher="上海期货交易所", channel="akshare-sina")
    assert c.continuous_rule == ""


def test_adjust_values_validated():
    with pytest.raises(CaliberError):
        PriceCaliber(price_kind="close", exchange="SSE", currency="CNY", unit="元/股",
                     publisher="上海证券交易所", channel="akshare-em", adjust="qfq2")


def test_missing_volume_stays_empty_zero_volume_kept():
    df = pd.DataFrame({
        "datetime": ["2026-12-24", "2026-12-25"],
        "open_price": [10.0, 10.0], "high_price": [11.0, 11.0],
        "low_price": [9.0, 9.0], "close_price": [10.5, 10.5],
        "volume": [None, 0.0],
    })
    out = datalake.normalize(df)
    assert math.isnan(out["volume"].iloc[0])   # 未知成交量保留为空
    assert out["volume"].iloc[1] == 0.0        # 零成交量是真零


def test_unconfirmable_batch_quarantined(tmp_path, monkeypatch):
    monkeypatch.setattr(datalake, "BARS_DIR", tmp_path / "bars")
    monkeypatch.setattr(datalake, "OVERVIEW_FILE", tmp_path / "bars" / "_overview.json")
    df = pd.DataFrame({
        "datetime": ["2026-12-24"], "open_price": [10.0], "high_price": [11.0],
        "low_price": [9.0], "close_price": [10.5], "volume": [100.0],
    })
    # 口径不能确认（adjust=None 表示未知）→ 隔离，不写入正式数据集
    with pytest.raises(CaliberError):
        datalake.write_bars(df, symbol="600519", exchange="SSE", interval="d",
                            market="stock", source="akshare-em", adjust=None)
    assert not datalake.dataset_file("600519", "SSE", "d").exists()
    assert list((tmp_path / "bars" / "_quarantine").glob("*.json"))


def test_fallback_adjust_change_blocks_mixed_write(tmp_path, monkeypatch):
    monkeypatch.setattr(datalake, "BARS_DIR", tmp_path / "bars")
    monkeypatch.setattr(datalake, "OVERVIEW_FILE", tmp_path / "bars" / "_overview.json")
    df = pd.DataFrame({
        "datetime": ["2026-12-24"], "open_price": [10.0], "high_price": [11.0],
        "low_price": [9.0], "close_price": [10.5], "volume": [100.0],
    })
    datalake.write_bars(df, symbol="600519", exchange="SSE", interval="d",
                        market="stock", source="akshare-em", adjust="qfq")
    # 回退成不复权后合并写入被阻断；全量替换才允许（qfq/hfq 各自全量重取替换）
    with pytest.raises(ValueError):
        datalake.write_bars(df, symbol="600519", exchange="SSE", interval="d",
                            market="stock", source="akshare-sina", adjust="")
    entry = datalake.write_bars(df, symbol="600519", exchange="SSE", interval="d",
                                market="stock", source="akshare-sina", adjust="", replace=True)
    assert entry["adj"] == "" and entry["caliber"]["adjust"] == ""


def test_check_batch_caliber_rejects_mixed_adjust():
    df = pd.DataFrame({"adj": ["qfq", ""]})
    with pytest.raises(CaliberError):
        check_batch_caliber(df, adjust="qfq")
