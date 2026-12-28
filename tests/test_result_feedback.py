"""0.4.3-05 用真实结果反馈和导出：离线假取数，不联网。

反馈结构是界面接线依据：成功条数、有效首尾、缺口、真实来源、数据位置，
可直接看图（chart）、查表（table）、导出带口径 CSV；失败保留上次成功值
和原日期；写入前校验时间/重复/单位/OHLC/非交易日/时段外，拒收说明
原因与条数；写入中断保留旧文件；实际使用切片记录版本/摘要/取得时间，
被引用的旧值可复查。
"""
import csv
import io
import json
import sys
from datetime import date, datetime, time
from pathlib import Path
from zoneinfo import ZoneInfo

import pandas as pd
import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "scripts"))

from thesisfolio import coverage_calendar as cc  # noqa: E402
from thesisfolio import datalake  # noqa: E402
from thesisfolio.result_feedback import (  # noqa: E402
    export_csv,
    feedback_for_dataset,
    get_slice,
)
from thesisfolio.unified_fetch import fetch_inputs  # noqa: E402
import data_import  # noqa: E402
import ui_data  # noqa: E402
import workbench_data  # noqa: E402

SH = ZoneInfo("Asia/Shanghai")
NOW = datetime(2026, 12, 21, 16, 0, tzinfo=SH)
WEEK = [date(2026, 12, d) for d in (14, 15, 16, 17, 18)]  # 周一~周五


@pytest.fixture()
def lake(tmp_path, monkeypatch):
    bars = tmp_path / "bars"
    monkeypatch.setattr(datalake, "BARS_DIR", bars)
    monkeypatch.setattr(datalake, "OVERVIEW_FILE", bars / "_overview.json")
    monkeypatch.setattr(datalake, "DATA_DIR", tmp_path)
    return tmp_path


def _row(day, close=10.5, **kw):
    row = dict(datetime=str(day), open_price=10, high_price=11, low_price=9,
               close_price=close, volume=100)
    row.update(kw)
    return row


def _write(rows, **kw):
    kw.setdefault("symbol", "600519")
    kw.setdefault("exchange", "SSE")
    kw.setdefault("interval", "d")
    kw.setdefault("market", "stock")
    kw.setdefault("source", "akshare-em")
    kw.setdefault("now", NOW)
    return datalake.write_bars(pd.DataFrame(rows), **kw)


def test_write_reports_rejected_reasons_and_counts(lake):
    entry = _write([
        _row(WEEK[0]),
        _row(WEEK[1], close=11.0),
        _row(WEEK[1], close=10.8),                      # 重复时间，保留最后一根
        _row("not-a-date"),                             # 时间非法
        _row(WEEK[2], close=12.0),                      # high 覆盖不了 close
        _row(WEEK[3], unit="美元/股"),                   # 单位与口径不符
        _row(date(2026, 12, 19)),                       # 周六：已知交易所非交易日
    ], unit="元/股")
    assert entry["received_count"] == 7
    assert entry["accepted_count"] == 2
    assert entry["rejected_count"] == 5
    reasons = {r["reason"]: r["count"] for r in entry["rejected"]}
    assert reasons == {"duplicate_time": 1, "invalid_time": 1, "invalid_ohlc": 1,
                       "unit_mismatch": 1, "non_trading_day": 1}
    assert all(r["examples"] for r in entry["rejected"])
    # 成功条数/有效首尾/真实来源/位置/口径/版本/摘要/取得时间都在 entry 里
    assert entry["count"] == 2
    assert entry["start"][:10] == "2026-12-14" and entry["end"][:10] == "2026-12-15"
    assert entry["source"] == "akshare-em"
    assert Path(entry["location"]).exists()
    assert entry["caliber"]["unit"] == "元/股"
    assert entry["caliber"]["currency"] == "CNY"
    assert entry["caliber"]["publisher"] == "上海证券交易所"
    assert entry["caliber"]["channel"] == "akshare-em"
    assert entry["version"] == 1 and len(entry["digest"]) == 64
    assert entry["fetched_at"].startswith("2026-12-21T16:00")
    out = datalake.query_bars(symbol="600519", interval="d")
    assert list(out["close_price"]) == [10.5, 10.8]  # 重复保留最后一根，与旧行为一致


def test_calendar_rejects_holiday_and_outside_session_but_custom_weekend_ok(lake):
    cal = cc.TradingCalendar(exchange="SSE", trading_days=frozenset(WEEK[:4]))
    entry = _write([_row(WEEK[0]), _row(WEEK[4])], calendar=cal)  # 周五不在日历内
    assert entry["accepted_count"] == 1
    assert {r["reason"]: r["count"] for r in entry["rejected"]} == {"non_trading_day": 1}

    sessions = (cc.Session(time(9, 0), time(9, 2)),)
    mcal = cc.TradingCalendar(exchange="SSE", trading_days=frozenset({WEEK[4]}),
                              sessions=sessions)
    entry = datalake.write_bars(
        pd.DataFrame([_row("2026-12-18 09:00"), _row("2026-12-18 12:00")]),
        symbol="600519", exchange="SSE", interval="1m", market="stock",
        source="fake", calendar=mcal, now=NOW)
    assert entry["accepted_count"] == 1
    assert {r["reason"]: r["count"] for r in entry["rejected"]} == {"outside_session": 1}

    # 自定义市场周末不是坏根：没有可信日历不虚构拒收
    entry = datalake.write_bars(
        pd.DataFrame([_row(date(2026, 12, 19))]), symbol="MY", exchange="CUSTOM",
        interval="d", market="custom", source="file", now=NOW)
    assert entry["accepted_count"] == 1 and entry["rejected"] == []


def test_mixed_unit_batch_without_declared_unit_is_quarantined(lake):
    # 期货单位按品种不同、未知时不猜：批次内混杂又无声明口径 -> 隔离
    with pytest.raises(ValueError, match="单位"):
        _write([_row(WEEK[0], unit="元/吨"), _row(WEEK[1], unit="元/千克")],
               symbol="M0", exchange="DCE", market="futures")
    assert datalake.load_overview() == []


def test_all_rejected_raises_with_reasons_and_keeps_old_file(lake):
    _write([_row(WEEK[0])])
    path = datalake.dataset_file("600519", "SSE", "d")
    before, overview_before = path.read_bytes(), datalake.load_overview()
    with pytest.raises(datalake.BarsRejectedError) as exc:
        _write([_row(WEEK[1], close=99.0), _row("bad")])
    assert exc.value.rejected_count == 2
    assert {r["reason"] for r in exc.value.rejected} == {"invalid_ohlc", "invalid_time"}
    assert path.read_bytes() == before
    assert datalake.load_overview() == overview_before


def test_write_interruption_keeps_old_file_and_overview(lake, monkeypatch):
    _write([_row(WEEK[0])])
    path = datalake.dataset_file("600519", "SSE", "d")
    before, overview_before = path.read_bytes(), datalake.load_overview()

    def boom(df, p):
        p.with_name(p.stem + ".tmp.parquet").write_bytes(b"partial")
        raise OSError("simulated interruption")

    monkeypatch.setattr(datalake, "_write_parquet", boom)
    with pytest.raises(OSError):
        _write([_row(WEEK[1])])
    assert path.read_bytes() == before
    assert datalake.load_overview() == overview_before
    assert not list(path.parent.glob("*.tmp.parquet"))

    # Parquet 已替换、索引写入失败时也要回滚旧文件，不能新旧不一致
    monkeypatch.undo()
    monkeypatch.setattr(datalake, "BARS_DIR", lake / "bars")
    monkeypatch.setattr(datalake, "OVERVIEW_FILE", lake / "bars" / "_overview.json")
    monkeypatch.setattr(datalake, "DATA_DIR", lake)
    monkeypatch.setattr(datalake, "upsert_overview",
                        lambda entry: (_ for _ in ()).throw(OSError("index fail")))
    with pytest.raises(OSError):
        _write([_row(WEEK[1], close=11.0)])
    assert path.read_bytes() == before
    assert datalake.load_overview() == overview_before


def test_version_increments_and_digest_tracks_values(lake):
    e1 = _write([_row(WEEK[0])])
    e2 = _write([_row(WEEK[0])])  # 同值重写：摘要不变，版本递增
    assert e2["version"] == e1["version"] + 1 and e2["digest"] == e1["digest"]
    e3 = _write([_row(WEEK[0], close=10.8)])
    assert e3["version"] == e2["version"] + 1 and e3["digest"] != e1["digest"]


def _fake_fetch(rows_by_symbol, fail=()):
    def fetch_fn(market, symbol, interval, start, end, adjust):
        if symbol in fail:
            raise TimeoutError("fake timeout")
        return pd.DataFrame(rows_by_symbol[symbol]).assign(adj=adjust, source="fake-em")
    return fetch_fn


def test_fetch_feedback_shows_count_range_gaps_source_location_chart_table(lake):
    rows = [_row(WEEK[0]), _row(WEEK[1]), _row(WEEK[3])]  # 缺周三
    cal = cc.TradingCalendar(exchange="DCE", trading_days=frozenset(WEEK))
    res = fetch_inputs("M0", _fake_fetch({"M0": rows}), today=date(2026, 12, 21),
                       start="2026-12-14", end="2026-12-18")
    item = res["items"][0]
    assert item["ok"] is True
    fb = item["feedback"]
    assert fb["ok"] is True and fb["count"] == 3
    assert fb["actual_start"][:10] == "2026-12-14"
    assert fb["actual_end"][:10] == "2026-12-17"
    assert fb["source"] == "fake-em"  # 真实来源，不是默认 akshare
    assert Path(fb["location"]).exists()
    assert fb["caliber"]["channel"] == "fake-em"
    assert fb["caliber"]["continuous_rule"] == "unknown"  # 主连拼接未知如实标
    # 缺口：日历未知时待核对并列出缺失日期，不声称完整
    assert fb["gaps"]["status"] in ("unknown", "partial")
    assert "2026-12-16" in fb["gaps"]["missing"]
    # 直接看图/查表，数值与本地文件一致
    assert [b["close"] for b in fb["chart"]["bars"]] == [10.5, 10.5, 10.5]
    assert [r["close_price"] for r in fb["table"]["rows"]] == [10.5, 10.5, 10.5]
    assert fb["slice"]["version"] == 1 and len(fb["slice"]["digest"]) == 64
    assert fb["slice"]["fetched_at"]
    # 有可信日历时同一反馈判缺口为 partial（复用 coverage_calendar）
    fb2 = feedback_for_dataset("M0", "DCE", "d", start="2026-12-14",
                               end="2026-12-18", calendar=cal, now=NOW)
    assert fb2["gaps"]["status"] == "partial"
    assert fb2["gaps"]["missing"] == ["2026-12-16", "2026-12-18"]


def test_fetch_failure_preserves_last_success_value_and_date(lake):
    entry = _write([_row(WEEK[0]), _row(WEEK[1], close=11.0)],
                   symbol="M0", exchange="DCE", market="futures", source="fake-em")
    res = fetch_inputs("M0", _fake_fetch({}, fail={"M0"}),
                       today=date(2026, 12, 21), update=True)
    item = res["items"][0]
    assert item["ok"] is False and "TimeoutError" in item["error"]
    last = item["feedback"]["last_success"]
    assert item["feedback"]["ok"] is False
    assert last["count"] == 2 and last["actual_end"][:10] == "2026-12-15"
    assert last["source"] == "fake-em"
    assert last["fetched_at"] == entry["fetched_at"]  # 原日期，不刷新成失败时刻
    assert last["version"] == entry["version"] and last["digest"] == entry["digest"]
    assert item["last_success"] == last
    # 本地数据原样还在
    assert list(datalake.query_bars(symbol="M0", interval="d")["close_price"]) == [10.5, 11.0]


def test_export_csv_carries_caliber_and_matches_table(lake, tmp_path):
    _write([_row(WEEK[0]), _row(WEEK[1], close=11.0)])
    out = tmp_path / "600519.csv"
    res = export_csv("600519", "SSE", "d", path=out, now=NOW)
    text = out.read_text(encoding="utf-8-sig")
    assert res["count"] == 2 and res["path"] == str(out)
    meta = {}
    body = []
    for line in text.splitlines():
        if line.startswith("# "):
            k, _, v = line[2:].partition(": ")
            meta[k] = v
        elif line.strip():
            body.append(line)
    assert meta["symbol"] == "600519" and meta["exchange"] == "SSE"
    assert meta["source"] == "akshare-em" and meta["channel"] == "akshare-em"
    assert meta["publisher"] == "上海证券交易所"
    assert meta["currency"] == "CNY" and meta["unit"] == "元/股"
    assert meta["adjust"] == "" or meta["adjust"] == "none"
    assert meta["count"] == "2" and meta["version"] == "1"
    assert len(meta["digest"]) == 64 and meta["fetched_at"]
    rows = list(csv.DictReader(io.StringIO("\n".join(body))))
    assert [float(r["close_price"]) for r in rows] == [10.5, 11.0]
    assert rows[0]["datetime"][:10] == "2026-12-14"
    assert rows[0]["trading_day"] == "2026-12-14"


def test_slice_record_rechecks_referenced_old_value_after_overwrite(lake):
    _write([_row(WEEK[0], close=10.5)])
    fb = feedback_for_dataset("600519", "SSE", "d", now=NOW)
    ref = fb["slice"]["slice_id"]
    assert fb["slice"]["version"] == 1
    # 数据被新值覆盖后，被引用的旧切片仍能复查到旧值
    _write([_row(WEEK[0], close=99.0, open_price=98, high_price=100, low_price=97)],
           replace=True, now=datetime(2026, 12, 22, 16, 0, tzinfo=SH))
    old = get_slice(ref)
    assert old["version"] == 1
    assert old["rows"][0]["close_price"] == 10.5
    assert old["fetched_at"].startswith("2026-12-21")
    assert old["digest"] == fb["slice"]["digest"]
    # 按摘要也能查
    assert get_slice(fb["slice"]["digest"])["slice_id"] == ref
    assert get_slice("no-such-slice") is None


def test_ui_and_workbench_kline_carry_feedback_table_and_slice(lake):
    _write([_row(WEEK[0]), _row(WEEK[1], close=11.0)],
           symbol="RB0", exchange="SHFE", market="futures", source="fake-sina")
    payload = ui_data.get_kline("RB0", "d", 120)
    assert [b["close"] for b in payload["bars"]] == [10.5, 11.0]  # 看图
    fb = payload["feedback"]
    assert fb["count"] == 2 and fb["source"] == "fake-sina"
    assert Path(fb["location"]).exists() and fb["slice"]["digest"]
    assert [r["close_price"] for r in fb["table"]["rows"]] == [10.5, 11.0]  # 查表

    data = ui_data.get_data()
    assert data["datasets"][0]["feedback"]["count"] == 2
    assert data["datasets"][0]["feedback"]["source"] == "fake-sina"

    wb = workbench_data.kline_payload("RB0", "d", 400)
    assert wb["feedback"]["count"] == 2
    assert wb["feedback"]["source"] == "fake-sina"
    assert [r["close_price"] for r in wb["feedback"]["table"]["rows"]] == [10.5, 11.0]


def test_cli_export_and_fetch_log_show_real_feedback(lake, tmp_path, monkeypatch, capsys):
    _write([_row(WEEK[0])], symbol="M0", exchange="DCE", market="futures",
           source="fake-em")
    out = tmp_path / "m0.csv"
    assert data_import.main(["export", "M0", "--exchange", "DCE",
                             "--out", str(out)]) == 0
    assert out.exists() and "# source: fake-em" in out.read_text(encoding="utf-8-sig")
    log = capsys.readouterr().out
    assert "M0" in log and "1" in log

    rows = [_row(WEEK[0]), _row(WEEK[1], close=99.0)]  # 一根非法 OHLC 被拒收
    monkeypatch.setattr(data_import, "fetch",
                        lambda *a: pd.DataFrame(rows).assign(adj="", source="fake-em"))
    assert data_import.main(["fetch", "RB0", "--start", "2026-12-14",
                             "--end", "2026-12-18"]) == 0
    log = capsys.readouterr().out
    assert "拒收 1" in log and "invalid_ohlc" in log
    assert "fake-em" in log and ".parquet" in log  # 真实来源与数据位置


def test_slice_lookup_rejects_path_traversal_and_csv_meta_injection(lake):
    _write([_row(WEEK[0])], source="evil\n# count: 999")
    assert get_slice("../_overview") is None
    assert get_slice("../../etc/passwd") is None
    res = export_csv("600519", "SSE", "d", now=NOW)
    meta_lines = [ln for ln in res["csv"].splitlines() if ln.startswith("# count:")]
    assert meta_lines == ["# count: 1"]  # 来源里的换行不能伪造元数据行


def test_tz_aware_timestamps_normalized_to_shanghai_wall_clock(lake):
    rows = [dict(datetime="2026-12-14T01:00:00+00:00", open_price=10,
                 high_price=11, low_price=9, close_price=10.5, volume=1)]
    entry = datalake.write_bars(pd.DataFrame(rows), symbol="MY", exchange="CUSTOM",
                                interval="1m", market="custom", source="file",
                                now=NOW)
    assert entry["start"] == "2026-12-14 09:00:00"  # UTC+8 墙钟
