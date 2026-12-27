import sys
from datetime import date, datetime, time
from pathlib import Path
from zoneinfo import ZoneInfo

import pandas as pd
import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from thesisfolio import coverage_calendar as cc  # noqa: E402
from thesisfolio import dataflow, datalake  # noqa: E402

SH = ZoneInfo("Asia/Shanghai")
# 2026-12-14 周一 .. 2026-12-18 周五（离线样例 B 风格的构造日历，非真实节假日表）
WEEK = [date(2026, 12, d) for d in (14, 15, 16, 17, 18)]


def cal(**kw):
    kw.setdefault("exchange", "SSE")
    kw.setdefault("trading_days", frozenset(WEEK))
    return cc.TradingCalendar(**kw)


def test_annotate_records_trading_day_timestamp_and_available_at():
    df = pd.DataFrame([dict(datetime="2026-12-17 21:13:00")])
    out = cc.annotate_bars(df, exchange="SHFE", market="futures", interval="1m",
                           now=datetime(2026, 12, 17, 22, 0, tzinfo=SH))
    row = out.iloc[0]
    # 夜盘 21:13 属于下一交易日；时间戳、可用时间（K线结束）分别记录
    assert row["trading_day"] == "2026-12-18"
    assert row["source_timezone"] == "Asia/Shanghai"
    assert pd.Timestamp(row["available_at"]) == pd.Timestamp("2026-12-17 21:14:00")
    assert bool(row["is_complete"]) is True


def test_source_timezone_preserved_and_display_defaults_shanghai():
    ts = datetime(2026, 12, 17, 9, 30, tzinfo=ZoneInfo("America/New_York"))
    shown = cc.to_display(ts, source_timezone="America/New_York")
    assert shown.tzinfo is not None and shown.utcoffset().total_seconds() == 8 * 3600
    assert shown.hour == 22 and shown.day == 17  # 纽约 09:30 = 上海 22:30
    naive = cc.to_display(datetime(2026, 12, 17, 9, 30), source_timezone="America/New_York")
    assert naive.hour == 22


def test_daily_missing_interior_day_is_partial_not_ok():
    bars = [d.isoformat() for d in WEEK if d.day != 16]  # 缺一天
    res = cc.check_coverage(bars, interval="d", start="2026-12-14", end="2026-12-18",
                            calendar=cal(), now=datetime(2026, 12, 19, tzinfo=SH))
    assert res["status"] == "partial"
    assert res["missing"] == ["2026-12-16"]
    assert res["actual_start"].startswith("2026-12-14")


def test_endpoints_only_cannot_judge_full():
    req = dict(vt_symbol="600519.SSE", symbol="600519", exchange="SSE", interval="d",
               market="stock", adjust="qfq",
               start=datetime(2026, 12, 14), end=datetime(2026, 12, 18))
    entries = [dict(symbol="600519", exchange="SSE", interval="d", market="stock",
                    count=2, start="2026-12-14 00:00:00", end="2026-12-18 00:00:00")]
    res = dataflow.assess_requirement(req, entries)
    assert res["status"] == "unknown"
    assert res["coverage"]["label"] == "覆盖待核对"


def test_unknown_calendar_marks_coverage_unverified():
    bars = [d.isoformat() for d in WEEK if d.day != 16]
    res = cc.check_coverage(bars, interval="d", start="2026-12-14", end="2026-12-18",
                            calendar=cc.TradingCalendar(exchange="SSE"),
                            now=datetime(2026, 12, 19, tzinfo=SH))
    assert res["status"] == "unknown"
    assert res["label"] == "覆盖待核对"
    assert any("覆盖待核对" in r for r in res["reasons"])


def test_holiday_and_suspension_are_not_missing():
    c = cal(holidays=frozenset({date(2026, 12, 16)}),
            suspensions=frozenset({date(2026, 12, 17)}))
    bars = ["2026-12-14", "2026-12-15", "2026-12-18"]
    res = cc.check_coverage(bars, interval="d", start="2026-12-14", end="2026-12-18",
                            calendar=c, now=datetime(2026, 12, 19, tzinfo=SH))
    assert res["status"] == "ok" and res["missing"] == []


def test_before_listing_and_after_expiry_clipped_not_missing():
    c = cal(exchange="INE", listed_on=date(2026, 12, 15), expires_on=date(2026, 12, 17))
    bars = ["2026-12-15", "2026-12-16", "2026-12-17"]
    res = cc.check_coverage(bars, interval="d", start="2026-12-14", end="2026-12-18",
                            calendar=c, now=datetime(2026, 12, 19, tzinfo=SH))
    assert res["status"] == "ok" and res["missing"] == []
    assert any("上市前" in r for r in res["reasons"])
    assert any("到期后" in r for r in res["reasons"])


def test_night_session_minute_gap_and_trading_day():
    sessions = (cc.Session(time(21, 0), time(21, 3), trading_day_offset=1),
                cc.Session(time(9, 0), time(9, 2)))
    c = cal(exchange="SHFE", sessions=sessions)
    # 12-17 夜盘属于 12-18 交易日，缺 21:01 一根
    bars = ["2026-12-17 21:00", "2026-12-17 21:02",
            "2026-12-18 09:00", "2026-12-18 09:01"]
    res = cc.check_coverage(bars, interval="1m", start="2026-12-18", end="2026-12-18",
                            calendar=c, now=datetime(2026, 12, 19, tzinfo=SH))
    assert res["status"] == "partial"
    assert res["missing"] == ["2026-12-17 21:01:00"]
    assert res["actual_trading_days"] == ["2026-12-18"]


def test_minute_history_insufficient_shows_actual_range():
    bars = ["2026-12-17 21:13", "2026-12-17 21:14"]
    res = cc.check_coverage(bars, interval="1m", start="2026-12-01", end="2026-12-17",
                            calendar=cc.TradingCalendar(exchange="SHFE"),
                            now=datetime(2026, 12, 19, tzinfo=SH))
    assert res["status"] == "partial"
    assert any("实际区间" in r and "2026-12-17 21:13" in r for r in res["reasons"])


def test_date_only_daily_not_known_close_before_close():
    before = datetime(2026, 12, 18, 14, 0, tzinfo=SH)
    after = datetime(2026, 12, 18, 15, 1, tzinfo=SH)
    assert cc.daily_close_known(date(2026, 12, 18), now=before, calendar=cal()) is False
    assert cc.daily_close_known(date(2026, 12, 18), now=after, calendar=cal()) is True
    bars = [d.isoformat() for d in WEEK]
    res = cc.check_coverage(bars, interval="d", start="2026-12-14", end="2026-12-18",
                            calendar=cal(), now=before)
    assert res["status"] == "partial"
    assert res["incomplete_bars"] == ["2026-12-18"]
    assert any("未完成" in r for r in res["reasons"])
    # 收盘前还没有当日日线，不算缺行
    res2 = cc.check_coverage(bars[:-1], interval="d", start="2026-12-14",
                             end="2026-12-18", calendar=cal(), now=before)
    assert res2["status"] == "ok" and res2["missing"] == []


def test_incomplete_minute_bar_flagged():
    df = pd.DataFrame([dict(datetime="2026-12-18 09:30:00")])
    out = cc.annotate_bars(df, exchange="SSE", market="stock", interval="1m",
                           now=datetime(2026, 12, 18, 9, 30, 30, tzinfo=SH))
    assert bool(out.iloc[0]["is_complete"]) is False


def test_cross_market_align_by_own_trading_calendar():
    cn = cal()
    us = cc.TradingCalendar(exchange="NYSE", timezone="America/New_York",
                            trading_days=frozenset(WEEK[:4]))  # 美股该周少一个交易日（构造）
    rows = cc.align_trading_days(
        {"CN": ["2026-12-14", "2026-12-15"], "US": ["2026-12-14"]},
        calendars={"CN": cn, "US": us}, start="2026-12-14", end="2026-12-18")
    by_day = {r["trading_day"]: r for r in rows}
    assert by_day["2026-12-15"]["CN"] == "present"
    assert by_day["2026-12-15"]["US"] == "missing"
    assert by_day["2026-12-18"]["US"] == "not_trading_day"
    assert by_day["2026-12-18"]["CN"] == "missing"


@pytest.fixture()
def lake(tmp_path, monkeypatch):
    bars = tmp_path / "bars"
    monkeypatch.setattr(datalake, "BARS_DIR", bars)
    monkeypatch.setattr(datalake, "OVERVIEW_FILE", bars / "_overview.json")
    return bars


def test_write_bars_records_coverage_and_time_fields(lake):
    df = pd.DataFrame([
        dict(datetime=d.isoformat(), open_price=10, high_price=11, low_price=9,
             close_price=10, volume=1) for d in WEEK if d.day != 16])
    entry = datalake.write_bars(df, symbol="600519", exchange="SSE", interval="d",
                                market="stock", source="file", calendar=cal(),
                                now=datetime(2026, 12, 19, tzinfo=SH))
    assert entry["coverage"]["status"] == "partial"
    assert entry["coverage"]["missing"] == ["2026-12-16"]
    assert entry["coverage"]["source_timezone"] == "Asia/Shanghai"
    assert entry["coverage"]["display_timezone"] == "Asia/Shanghai"
    out = datalake.query_bars(symbol="600519", interval="d")
    assert list(out["trading_day"]) == ["2026-12-14", "2026-12-15",
                                        "2026-12-17", "2026-12-18"]
    assert (out["source_timezone"] == "Asia/Shanghai").all()
    assert pd.Timestamp(out["available_at"].iloc[0]) == pd.Timestamp("2026-12-14 15:00:00")


def test_old_parquet_without_time_columns_merges_and_backfills(lake):
    import duckdb
    old = pd.DataFrame([dict(symbol="600519", exchange="SSE", interval="d",
                             datetime="2026-12-14", volume=1, turnover=1,
                             open_interest=0, open_price=10, high_price=11,
                             low_price=9, close_price=10, market="stock",
                             source="file", adj="")])
    path = datalake.dataset_file("600519", "SSE", "d")
    path.parent.mkdir(parents=True, exist_ok=True)
    con = duckdb.connect()
    con.register("_df", old)
    con.execute(f"COPY _df TO '{path.as_posix()}' (FORMAT PARQUET)")
    con.close()
    datalake.upsert_overview(dict(symbol="600519", exchange="SSE", interval="d",
                                  market="stock", source="file", adj="", count=1,
                                  start="2026-12-14 00:00:00",
                                  end="2026-12-14 00:00:00",
                                  files=["d/600519_SSE.parquet"]))
    new = pd.DataFrame([dict(datetime="2026-12-15", open_price=10, high_price=11,
                             low_price=9, close_price=10, volume=1)])
    datalake.write_bars(new, symbol="600519", exchange="SSE", interval="d",
                        market="stock", source="file",
                        now=datetime(2026, 12, 19, tzinfo=SH))
    out = datalake.query_bars(symbol="600519", interval="d")
    assert list(out["trading_day"]) == ["2026-12-14", "2026-12-15"]
    assert out["available_at"].notna().all()


def test_assess_with_calendar_and_actual_bars_ok(lake):
    df = pd.DataFrame([
        dict(datetime=d.isoformat(), open_price=10, high_price=11, low_price=9,
             close_price=10, volume=1) for d in WEEK])
    datalake.write_bars(df, symbol="600519", exchange="SSE", interval="d",
                        market="stock", source="file", calendar=cal(),
                        now=datetime(2026, 12, 19, tzinfo=SH))
    req = dict(vt_symbol="600519.SSE", symbol="600519", exchange="SSE", interval="d",
               market="stock", adjust="", start=datetime(2026, 12, 14),
               end=datetime(2026, 12, 18), calendar=cal(),
               now=datetime(2026, 12, 19, tzinfo=SH))
    res = dataflow.assess_requirement(req, datalake.load_overview())
    assert res["status"] == "ok"
    assert res["coverage"]["label"] == "覆盖完整"


# --- 0.4.3-03 pstack 复查补测 ---

def test_friday_night_session_belongs_to_monday_not_saturday():
    days = frozenset(WEEK + [date(2026, 12, 21)])
    c = cc.TradingCalendar(
        exchange="SHFE", trading_days=days,
        sessions=(cc.Session(time(21, 0), time(23, 0), trading_day_offset=1),))
    assert cc.trading_day_for("2026-12-18 21:13", calendar=c,
                              market="futures") == date(2026, 12, 21)


def test_daily_bar_on_non_trading_day_is_partial():
    bars = [d.isoformat() for d in WEEK] + ["2026-12-19"]  # 周六日线
    res = cc.check_coverage(bars, interval="d", start="2026-12-14",
                            end="2026-12-19", calendar=cal(),
                            now=datetime(2026, 12, 22, tzinfo=SH))
    assert res["status"] == "partial"
    assert any("非交易日" in r and "2026-12-19" in r for r in res["reasons"])


def test_incomplete_bar_after_requested_end_does_not_downgrade():
    bars = [d.isoformat() for d in WEEK]
    res = cc.check_coverage(bars, interval="d", start="2026-12-14",
                            end="2026-12-17", calendar=cal(),
                            now=datetime(2026, 12, 18, 14, 0, tzinfo=SH))
    assert res["status"] == "ok" and res["incomplete_bars"] == []
    # actual_count 只数请求区间内的根，与 expected_count 可比
    assert res["expected_count"] == 4 and res["actual_count"] == 4
    assert res["missing_count"] == 0


def test_minute_request_before_listing_is_not_history_shortage():
    sessions = (cc.Session(time(9, 0), time(9, 2)),)
    c = cal(sessions=sessions, listed_on=date(2026, 12, 16))
    bars = [f"2026-12-{d} 09:0{m}" for d in (16, 17, 18) for m in (0, 1)]
    res = cc.check_coverage(bars, interval="1m", start="2026-12-14",
                            end="2026-12-18", calendar=c,
                            now=datetime(2026, 12, 19, tzinfo=SH))
    assert res["status"] == "ok" and res["missing"] == []


def test_minute_bar_outside_session_and_duplicate_daily_are_partial():
    sessions = (cc.Session(time(9, 0), time(9, 2)),)
    c = cc.TradingCalendar(exchange="SSE",
                           trading_days=frozenset({date(2026, 12, 18)}),
                           sessions=sessions)
    res = cc.check_coverage(
        ["2026-12-18 09:00", "2026-12-18 09:01", "2026-12-18 12:00"],
        interval="1m", start="2026-12-18", end="2026-12-18", calendar=c,
        now=datetime(2026, 12, 19, tzinfo=SH))
    assert res["status"] == "partial"
    assert any("时段外" in r for r in res["reasons"])
    dup = cc.check_coverage([d.isoformat() for d in WEEK] + ["2026-12-18"],
                            interval="d", start="2026-12-14", end="2026-12-18",
                            calendar=cal(),
                            now=datetime(2026, 12, 19, tzinfo=SH))
    assert dup["status"] == "partial"
    assert any("重复" in r for r in dup["reasons"])


def test_annotate_recomputes_stale_is_complete_both_ways():
    base = dict(datetime="2026-12-18 09:30:00", trading_day="2026-12-18",
                source_timezone="Asia/Shanghai",
                available_at="2026-12-18 09:31:00")
    stale_false = cc.annotate_bars(
        pd.DataFrame([{**base, "is_complete": False}]),
        exchange="SSE", market="stock", interval="1m",
        now=datetime(2026, 12, 19, tzinfo=SH))
    assert bool(stale_false.iloc[0]["is_complete"]) is True
    stale_true = cc.annotate_bars(
        pd.DataFrame([{**base, "is_complete": True}]),
        exchange="SSE", market="stock", interval="1m",
        now=datetime(2026, 12, 18, 9, 30, 30, tzinfo=SH))
    assert bool(stale_true.iloc[0]["is_complete"]) is False


def test_assess_minute_day_summary_fallback_is_unknown_not_partial(lake):
    req = dict(vt_symbol="RB0.SHFE", symbol="RB0", exchange="SHFE",
               interval="1m", market="futures", adjust="",
               start=datetime(2026, 12, 18), end=datetime(2026, 12, 18),
               calendar=cc.TradingCalendar(
                   exchange="SHFE",
                   trading_days=frozenset({date(2026, 12, 18)}),
                   sessions=(cc.Session(time(9, 0), time(9, 2)),)),
               now=datetime(2026, 12, 19, tzinfo=SH))
    entries = [dict(symbol="RB0", exchange="SHFE", interval="1m",
                    market="futures", count=2,
                    start="2026-12-18 09:00:00", end="2026-12-18 09:01:00",
                    coverage=dict(actual_trading_days=["2026-12-18"]))]
    res = dataflow.assess_requirement(req, entries)
    assert res["status"] == "unknown"


def test_assess_does_not_borrow_bars_from_unrelated_lake_entry(lake):
    df = pd.DataFrame([
        dict(datetime=d.isoformat(), open_price=10, high_price=11, low_price=9,
             close_price=10, volume=1) for d in WEEK])
    datalake.write_bars(df, symbol="600519", exchange="SSE", interval="d",
                        market="stock", source="file", calendar=cal(),
                        now=datetime(2026, 12, 19, tzinfo=SH))
    # entries 声称只有起止两根，与数据湖实际 5 根不是同一份数据
    entries = [dict(symbol="600519", exchange="SSE", interval="d",
                    market="stock", count=2, start="2026-12-14 00:00:00",
                    end="2026-12-18 00:00:00")]
    req = dict(vt_symbol="600519.SSE", symbol="600519", exchange="SSE",
               interval="d", market="stock", adjust="",
               start=datetime(2026, 12, 14), end=datetime(2026, 12, 18),
               calendar=cal(), now=datetime(2026, 12, 19, tzinfo=SH))
    assert dataflow.assess_requirement(req, entries)["status"] == "unknown"


def test_assess_corrupt_local_file_is_partial_not_unknown(lake):
    path = datalake.dataset_file("600519", "SSE", "d")
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(b"not a parquet file")
    entry = dict(symbol="600519", exchange="SSE", interval="d", market="stock",
                 source="file", adj="", count=5,
                 start="2026-12-14 00:00:00", end="2026-12-18 00:00:00",
                 files=["d/600519_SSE.parquet"])
    datalake.upsert_overview(entry)
    req = dict(vt_symbol="600519.SSE", symbol="600519", exchange="SSE",
               interval="d", market="stock", adjust="",
               start=datetime(2026, 12, 14), end=datetime(2026, 12, 18),
               now=datetime(2026, 12, 19, tzinfo=SH))
    res = dataflow.assess_requirement(req, datalake.load_overview())
    assert res["status"] == "partial"
    assert any("读取失败" in r for r in res["reasons"])


def test_daily_missing_reason_is_capped_with_count():
    days = [date(2026, 11, 2) + pd.Timedelta(days=i) for i in range(40)]
    days = [d.date() if hasattr(d, "date") else d for d in days]
    trading = frozenset(d for d in days if d.weekday() < 5)
    c = cc.TradingCalendar(exchange="SSE", trading_days=trading)
    first, last = min(trading), max(trading)
    res = cc.check_coverage([first.isoformat()], interval="d",
                            start=first.isoformat(), end=last.isoformat(),
                            calendar=c, now=datetime(2026, 12, 19, tzinfo=SH))
    assert res["missing_count"] == len(trading) - 1
    assert any("等共" in r for r in res["reasons"])


def test_assess_weekend_request_range_uses_trading_days(lake):
    # 请求起止落在周六/周日，本地日线到周五即覆盖，不要求周末根
    df = pd.DataFrame([
        dict(datetime=d, open_price=10, high_price=11, low_price=9,
             close_price=10, volume=1)
        for d in ("2025-12-26", "2026-06-26", "2026-12-25")])
    datalake.write_bars(df, symbol="M0", exchange="DCE", interval="d",
                        market="futures", source="file",
                        now=datetime(2026, 12, 27, tzinfo=SH))
    req = dict(vt_symbol="M0.DCE", symbol="M0", exchange="DCE", interval="d",
               market="futures", adjust="",
               start=datetime(2025, 12, 27), end=datetime(2026, 12, 27),
               now=datetime(2026, 12, 27, tzinfo=SH))
    res = dataflow.assess_requirement(req, datalake.load_overview())
    assert res["status"] == "unknown"  # 日历未知待核对，但不是端点不足


def test_assess_today_before_close_does_not_require_today_daily(lake):
    df = pd.DataFrame([
        dict(datetime=d.isoformat(), open_price=10, high_price=11, low_price=9,
             close_price=10, volume=1) for d in WEEK[:-1]])
    datalake.write_bars(df, symbol="600519", exchange="SSE", interval="d",
                        market="stock", source="file", calendar=cal(),
                        now=datetime(2026, 12, 18, 14, 0, tzinfo=SH))
    req = dict(vt_symbol="600519.SSE", symbol="600519", exchange="SSE",
               interval="d", market="stock", adjust="",
               start=datetime(2026, 12, 14), end=datetime(2026, 12, 18),
               calendar=cal(), now=datetime(2026, 12, 18, 14, 0, tzinfo=SH))
    assert dataflow.assess_requirement(req, datalake.load_overview())["status"] == "ok"
