"""0.4.5 行情：自选、K线聚合、事件定位、区间引用（离线）。"""
import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from thesisfolio import market_chart as mc  # noqa: E402


def bar(time, o, h, l, c, v=10):
    return {"time": time, "date": time[:10], "open": o, "high": h,
            "low": l, "close": c, "volume": v, "turnover": 0}


# ---- 01 自选与搜索 ----
def test_search_by_chinese_code_and_specific_month_parallel():
    hits = mc.search_instruments("豆粕")
    codes = [h["symbol"] for h in hits]
    assert "M0" in codes
    m0 = next(h for h in hits if h["symbol"] == "M0")
    assert m0["name"] == "豆粕" and m0["is_continuous"] is True
    hits = mc.search_instruments("M2609")
    assert hits and hits[0]["symbol"] == "M2609"
    assert hits[0]["is_continuous"] is False and hits[0]["contract"] == "M2609"
    hits = mc.search_instruments("豆粕2609")
    assert hits and hits[0]["symbol"] == "M2609"
    # 主连与具体月份可并列进自选
    wl = []
    wl = mc.watchlist_add(wl, "M0")
    wl = mc.watchlist_add(wl, "M2609")
    assert [x["code"] for x in wl] == ["M0", "M2609"]
    # 重复添加不重复
    wl = mc.watchlist_add(wl, "M0")
    assert len(wl) == 2


def test_search_ambiguous_returns_both_candidates():
    hits = mc.search_instruments("000001")
    markets = {h["market"] for h in hits}
    assert markets == {"index", "stock"}


def test_watchlist_remove_and_move_do_not_touch_data(tmp_path):
    data_file = tmp_path / "M0.parquet"
    data_file.write_bytes(b"keep")
    wl = []
    for code in ("M0", "SC0", "RB0"):
        wl = mc.watchlist_add(wl, code)
    wl = mc.watchlist_move(wl, "RB0", -1)
    assert [x["code"] for x in wl] == ["M0", "RB0", "SC0"]
    wl = mc.watchlist_move(wl, "M0", -1)  # 已在首位，不动
    assert [x["code"] for x in wl] == ["M0", "RB0", "SC0"]
    wl = mc.watchlist_remove(wl, "M0")
    assert [x["code"] for x in wl] == ["RB0", "SC0"]
    assert data_file.read_bytes() == b"keep"  # 移出自选不删数据


def test_fetch_command_for_missing_data():
    cmd = mc.fetch_command("M2609", "d")
    assert "data_import.py fetch" in cmd and "M2609" in cmd
    cmd = mc.fetch_command("M0", "5m")
    assert "5m" in cmd or "5分钟" in cmd


# ---- 03 周期聚合 ----
DAILY = [
    bar("2026-12-21", 10, 12, 9, 11, 100),   # 周一
    bar("2026-12-22", 11, 13, 10, 12, 110),
    bar("2026-12-23", 12, 12, 8, 9, 90),
    bar("2026-12-24", 9, 10, 9, 10, 80),
    bar("2026-12-25", 10, 14, 10, 13, 120),  # 周五
    bar("2026-12-28", 13, 15, 12, 14, 70),   # 次周周一（未完结周）
    bar("2026-12-29", 14, 14, 13, 13, 60),
]


def test_weekly_aggregation_recomputable_and_unfinished_flagged():
    weekly = mc.aggregate_bars(DAILY, "w")
    assert len(weekly) == 2
    w1 = weekly[0]
    assert (w1["open"], w1["high"], w1["low"], w1["close"]) == (10, 14, 8, 13)
    assert w1["volume"] == 500
    assert w1["incomplete"] is False
    assert weekly[1]["incomplete"] is True  # 未完结周如实标注
    assert weekly[1]["close"] == 13


def test_monthly_aggregation():
    monthly = mc.aggregate_bars(DAILY, "m")
    assert len(monthly) == 1
    m = monthly[0]
    assert (m["open"], m["high"], m["low"], m["close"], m["volume"]) == (10, 15, 8, 13, 630)


def test_intraday_aggregation_respects_lunch_and_night():
    bars = []
    # 上午 09:30 起 60 根 1m（股票时段），午后 13:00 起 60 根
    for i in range(60):
        hh, mm = divmod(9 * 60 + 30 + i, 60)
        bars.append(bar(f"2026-12-28 {hh:02d}:{mm:02d}", 10 + i, 11 + i, 9 + i, 10.5 + i, 1))
    for i in range(60):
        hh, mm = divmod(13 * 60 + i, 60)
        bars.append(bar(f"2026-12-28 {hh:02d}:{mm:02d}", 100 + i, 101 + i, 99 + i, 100.5 + i, 2))
    hourly = mc.aggregate_bars(bars, "60m")
    assert len(hourly) == 2  # 不跨午休合并
    assert hourly[0]["open"] == 10 and hourly[0]["close"] == 69.5
    assert hourly[0]["volume"] == 60 and hourly[1]["volume"] == 120
    five = mc.aggregate_bars(bars, "5m")
    assert len(five) == 24
    assert five[0]["close"] == 14.5


def test_period_availability_only_real_or_derivable():
    periods = {p["key"]: p for p in mc.available_periods(["d"])}
    assert periods["d"]["available"] and periods["w"]["available"]
    assert periods["m"]["available"]
    assert not periods["1m"]["available"]  # 分时不从日线伪造
    assert not periods["5m"]["available"]
    assert periods["1m"]["reason"]
    periods = {p["key"]: p for p in mc.available_periods(["1m", "d"])}
    assert all(periods[k]["available"] for k in ("1m", "5m", "15m", "60m", "d", "w", "m"))
    periods = {p["key"]: p for p in mc.available_periods([])}
    assert not any(p["available"] for p in periods.values())


def test_moving_average_blank_when_insufficient():
    assert mc.moving_average([1, 2, 3, 4], 3) == [None, None, 2.0, 3.0]
    assert mc.moving_average([5], 5) == [None]


# ---- 04 事件锚点 ----
def test_after_close_event_anchors_between_bars_not_on_candle():
    events = [{"id": "e1", "title": "周报", "published_at": "2026-12-25 20:30",
               "source": "机构", "version": "v2"}]
    anchored = mc.anchor_events(events, DAILY, "d")
    assert len(anchored) == 1
    a = anchored[0]
    # 12-25 盘后：锚在 12-25 与下一交易日 12-28 之间，不落在 12-25 蜡烛上
    assert a["anchor_index"] == 5 and a["anchor_offset"] == -0.5
    assert a["position"] == "after_close"
    assert a["title"] == "周报" and a["source"] == "机构" and a["version"] == "v2"


def test_weekend_and_intraday_and_pending_events():
    events = [
        {"id": "sat", "title": "周六消息", "published_at": "2026-12-26 10:00", "source": "x"},
        {"id": "in", "title": "盘中", "published_at": "2026-12-22 10:00", "source": "x"},
        {"id": "late", "title": "最新盘后", "published_at": "2026-12-29 21:00", "source": "x"},
    ]
    anchored = {a["id"]: a for a in mc.anchor_events(events, DAILY, "d")}
    assert anchored["sat"]["anchor_index"] == 5  # 下个可交易时段之前
    assert anchored["sat"]["position"] in ("after_close", "non_trading")
    assert anchored["in"]["anchor_index"] == 1 and anchored["in"]["anchor_offset"] == 0
    assert anchored["late"]["pending"] is True  # 尚无下一根，不创造成交
    assert anchored["late"]["anchor_offset"] == 0.5


# ---- 05 区间引用 ----
def test_chart_reference_carries_identity_caliber_version_snapshot():
    ref = mc.chart_reference(
        identity={"symbol": "M0", "exchange": "DCE", "market": "futures",
                  "name": "豆粕", "is_continuous": True},
        interval="w", bars=mc.aggregate_bars(DAILY, "w"),
        price_caliber={"adjust": "", "unit": "元/吨", "channel": "akshare:sina"},
        data_version=3, digest="abc")
    assert ref["interval"] == "w"
    assert ref["timezone"] == "Asia/Shanghai"
    assert ref["price_caliber"]["unit"] == "元/吨"
    assert ref["data_version"] == 3
    assert ref["snapshot"]["count"] == 2
    assert ref["snapshot"]["high"] == 15
    assert ref["visible_range"]
    # 切换周期后核对：引用周期与当前不一致必须报出，不只改标签
    problems = mc.validate_reference(ref, interval="d", data_version=3)
    assert problems
    assert mc.validate_reference(ref, interval="w", data_version=3) == []
    assert mc.validate_reference(ref, interval="w", data_version=4)


# ---- 集成：workbench_data kline / watchlist CLI ----
def _run(args, env):
    out = subprocess.run([sys.executable, str(ROOT / "scripts" / "workbench_data.py"), *args],
                         capture_output=True, text=True, env=env, cwd=ROOT)
    assert out.returncode == 0, out.stderr + out.stdout
    return json.loads(out.stdout)


@pytest.fixture()
def seeded(tmp_path):
    env = {**os.environ, "THESISFOLIO_DATA_DIR": str(tmp_path / "data"),
           "THESISFOLIO_RESEARCH_DIR": str(tmp_path / "research")}
    _run(["seed-demo"], env)
    return env, tmp_path


def test_kline_weekly_derived_and_periods_and_version(seeded):
    env, _ = seeded
    k = _run(["kline", "M0", "--interval", "w"], env)
    assert k["bars"], "周线应由本地日线聚合"
    assert k["derived_from"] == "d"
    periods = {p["key"]: p for p in k["periods"]}
    assert periods["w"]["available"] and not periods["1m"]["available"]
    assert k["timezone"] == "Asia/Shanghai"
    assert "data_version" in k and "price_caliber" in k
    assert "events" in k
    # 周线 OHLC 可由日线复算
    d = _run(["kline", "M0", "--interval", "d", "--limit", "2000"], env)
    expect = mc.aggregate_bars(d["bars"], "w")
    assert [(b["open"], b["close"], b["volume"]) for b in k["bars"]] == \
           [(b["open"], b["close"], b["volume"]) for b in expect]


def test_kline_missing_keeps_symbol_and_fetch_path(seeded):
    env, _ = seeded
    k = _run(["kline", "SC0", "--interval", "d"], env)
    assert k["symbol"] == "SC0" and k["bars"] == []
    assert "data_import.py fetch" in k["fetch_command"] and "SC0" in k["fetch_command"]


def test_watchlist_cli_add_move_remove_search(seeded):
    env, tmp_path = seeded
    out = _run(["instruments", "--query", "原油"], env)
    assert any(h["symbol"] == "SC0" for h in out["instruments"])
    _run(["watchlist", "add", "SC0"], env)
    _run(["watchlist", "add", "M2609"], env)
    ws = _run(["workspace"], env)
    codes = [r["code"] for r in ws["market"]["rows"]]
    assert "SC0" in codes and "M2609" in codes  # 未取数也保留所选标的
    sc = next(r for r in ws["market"]["rows"] if r["code"] == "SC0")
    assert sc["price"] is None and "fetch" in sc["fetch_command"]
    _run(["watchlist", "move", "M2609", "--direction", "-1"], env)
    ws = _run(["workspace"], env)
    codes = [r["code"] for r in ws["market"]["rows"]]
    assert codes.index("M2609") < codes.index("SC0")
    _run(["watchlist", "remove", "SC0"], env)
    ws = _run(["workspace"], env)
    assert "SC0" not in [r["code"] for r in ws["market"]["rows"]]
    # 移出不删数据：M0 数据仍在
    k = _run(["kline", "M0", "--interval", "d"], env)
    assert k["bars"]


def test_frontend_market_wiring():
    app = (ROOT / "workbench" / "public" / "app.js").read_text(encoding="utf-8")
    # 事件标记可点开新闻、悬停含标题/出处；不再用旧的同日锚定
    assert "data-event-id" in app
    assert "anchor_offset" in app
    # 自选增删排序与搜索添加
    assert "/api/watchlist" in app and "/api/instruments" in app
    assert "data-watch-remove" in app and "data-watch-move" in app
    # 缺数据直接获取路径
    assert "fetch_command" in app
    # 指标可开关
    assert "view.market.ma" in app
    # 引用带时区/口径/版本/快照
    assert "data_version" in app and "timezone" in app and "snapshot" in app
    # 不再把周期写死为 v0.4.5 接入
    assert "在 v0.4.5 接入" not in app
    server = (ROOT / "workbench" / "server.mjs").read_text(encoding="utf-8")
    assert "/api/watchlist" in server and "/api/instruments" in server
    runtime = (ROOT / "workbench" / "lib" / "pi-runtime.mjs").read_text(encoding="utf-8")
    assert "w|m" in runtime or "'w'" in runtime  # 引用核对支持周/月线
