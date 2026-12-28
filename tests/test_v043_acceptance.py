"""v0.4.3 统一验收（实施计划 v0.4.3 验收原文，离线假取数，不联网）。

跑样例 B（M0/M2705、RB0/RB2510、EC2410、同号股票与指数、缺一天的
日线、未收盘的最后一根、夜盘和节假日），再模拟超时、单行、非法 OHLC、
复权回退和写入中断；选三项、失败一项、单独重试；核对界面、工具、CSV
与本地文件数值一致；旧版 ensure 和回测仍读相同数据目录。

每个标的用互不重叠的价格段，串合约/串市场立刻能从数值看出来。
回测引擎本体依赖 vnpy（离线 venv 无此包），这里核对回测预检核心
（config_requirements/assess/manifest）与 vnpy_duckdb 适配器的
overview+Parquet 读取契约（同目录、同 SQL 列与过滤条件）。
"""
import csv
import io
import json
import sys
from datetime import date, datetime, time
from pathlib import Path
from types import SimpleNamespace
from zoneinfo import ZoneInfo

import duckdb
import pandas as pd
import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "scripts"))

from thesisfolio import config as tf_config  # noqa: E402
from thesisfolio import coverage_calendar as cc  # noqa: E402
from thesisfolio import dataflow, datalake  # noqa: E402
from thesisfolio.config import load_backtest_config  # noqa: E402
from thesisfolio.result_feedback import export_csv, feedback_for_dataset  # noqa: E402
from thesisfolio.symbol_identity import resolve_symbol  # noqa: E402
from thesisfolio.unified_fetch import fetch_inputs, retry_failed  # noqa: E402
import data_import  # noqa: E402
import quant_api  # noqa: E402
import ui_data  # noqa: E402
import workbench_data  # noqa: E402

SH = ZoneInfo("Asia/Shanghai")
WEEK = ["2026-12-14", "2026-12-15", "2026-12-16", "2026-12-17", "2026-12-18"]
WEEK_DATES = [date(2026, 12, d) for d in (14, 15, 16, 17, 18)]
RANGE = dict(start=WEEK[0], end=WEEK[-1], today=date(2026, 12, 21))


@pytest.fixture()
def lake(tmp_path, monkeypatch):
    bars = tmp_path / "bars"
    monkeypatch.setattr(datalake, "BARS_DIR", bars)
    monkeypatch.setattr(datalake, "OVERVIEW_FILE", bars / "_overview.json")
    monkeypatch.setattr(datalake, "DATA_DIR", tmp_path)
    monkeypatch.setenv("THESISFOLIO_DATA_DIR", str(tmp_path))
    return tmp_path


def _rows(days, base, source="fake-em", adj=""):
    return pd.DataFrame([
        dict(datetime=day, open_price=base + i - 0.5, high_price=base + i + 1,
             low_price=base + i - 1, close_price=base + i, volume=100 + i)
        for i, day in enumerate(days)
    ]).assign(adj=adj, source=source)


def _fake(spec, calls, fail=()):
    """spec: symbol -> 价格段基数 | DataFrame | (基数, 来源)；fail: 超时标的。"""
    def fetch_fn(market, symbol, interval, start, end, adjust):
        calls.append((market, symbol, interval, start, end, adjust))
        if symbol in fail:
            raise TimeoutError("fake timeout")
        value = spec[symbol]
        if isinstance(value, pd.DataFrame):
            return value.assign(adj=value["adj"] if "adj" in value else adjust)
        base, source = value if isinstance(value, tuple) else (value, "fake-em")
        return _rows(WEEK, base, source=source, adj=adjust)
    return fetch_fn


def _closes(symbol, exchange, interval="d"):
    df = datalake.query_bars(symbol=symbol, exchange=exchange, interval=interval)
    return [float(x) for x in df["close_price"]]


def _entry(symbol, exchange, interval="d"):
    return next(e for e in datalake.load_overview()
                if e["symbol"] == symbol and e["exchange"] == exchange
                and e["interval"] == interval)


# ---------------- 样例 B：不错合约、不串市场、来源变更能看见 ----------------

def test_sample_b_contracts_and_same_code_markets_stay_separate(lake):
    calls = []
    spec = {"M0": 3000, "M2705": 3200, "RB0": 3100, "RB2510": 3300,
            "EC2410": 3400}
    res = fetch_inputs("M0\nM2705\nRB0\nRB2510\nEC2410",
                       _fake(spec, calls), **RANGE)
    assert res["ok"] == 5 and res["viewable"] is True
    by_vt = {i["identity"]["vt_symbol"]: i for i in res["items"]}
    assert by_vt["M0.DCE"]["identity"]["is_continuous"] is True
    assert by_vt["M2705.DCE"]["identity"]["contract"] == "M2705"
    assert by_vt["RB0.SHFE"]["identity"]["is_continuous"] is True
    assert by_vt["RB2510.SHFE"]["identity"]["contract"] == "RB2510"
    assert by_vt["EC2410.INE"]["identity"]["product"] == "EC"
    # 本地文件各一份，数值只含自己价格段
    for symbol, exchange, base in [("M0", "DCE", 3000), ("M2705", "DCE", 3200),
                                   ("RB0", "SHFE", 3100),
                                   ("RB2510", "SHFE", 3300),
                                   ("EC2410", "INE", 3400)]:
        assert _closes(symbol, exchange) == [base + i for i in range(5)]
        assert Path(_entry(symbol, exchange)["location"]).exists()

    # 同号股票/指数：裸代码必须补选，补选后两份数据互不串
    calls.clear()
    res = fetch_inputs("000001", _fake({"000001": 10}, calls), **RANGE)
    assert calls == [] and res["ok"] == 0
    assert {c["market"] for c in res["needs_choice"][0]["candidates"]} == {
        "stock", "index"}
    stock = fetch_inputs("000001", _fake({"000001": 10}, []),
                         selections={"000001": "stock:000001"}, **RANGE)
    index = fetch_inputs("000001", _fake({"000001": 3900}, []),
                         selections={"000001": "idx:000001"}, **RANGE)
    assert stock["items"][0]["identity"]["vt_symbol"] == "000001.SZSE"
    assert index["items"][0]["identity"]["vt_symbol"] == "000001.SSE"
    assert _closes("000001", "SZSE") == [10 + i for i in range(5)]
    assert _closes("000001", "SSE") == [3900 + i for i in range(5)]

    # 来源变更能看见：换渠道更新后反馈/口径/索引都报新来源，版本递增
    before = _entry("M0", "DCE")
    res = fetch_inputs("M0", _fake({"M0": (3000, "fake-sina")}, []),
                       update=True, **RANGE)
    fb = res["items"][0]["feedback"]
    assert fb["source"] == "fake-sina"
    assert fb["caliber"]["channel"] == "fake-sina"
    assert fb["version"] == before["version"] + 1
    assert _entry("M0", "DCE")["source"] == "fake-sina"


def test_sample_b_missing_day_holiday_night_session_and_unfinished_bar(lake):
    # 缺一天的日线：不虚构补齐，未知日历不声称完整
    missing_wed = _rows([WEEK[0], WEEK[1], WEEK[3], WEEK[4]], 3000)
    res = fetch_inputs("M0", _fake({"M0": missing_wed}, []), **RANGE)
    fb = res["items"][0]["feedback"]
    assert fb["count"] == 4
    assert [b["date"] for b in fb["chart"]["bars"]] == [
        WEEK[0], WEEK[1], WEEK[3], WEEK[4]]
    assert fb["gaps"]["status"] != "ok"
    assert "2026-12-16" in fb["gaps"]["missing"]
    # 有可信日历：缺口判 partial；该日是节假日则不算缺
    cal = cc.TradingCalendar(exchange="DCE", trading_days=frozenset(WEEK_DATES))
    fb_cal = feedback_for_dataset("M0", "DCE", "d", start=WEEK[0],
                                  end=WEEK[-1], calendar=cal,
                                  now=datetime(2026, 12, 19, tzinfo=SH))
    assert fb_cal["gaps"]["status"] == "partial"
    assert fb_cal["gaps"]["missing"] == ["2026-12-16"]
    holiday = cc.TradingCalendar(
        exchange="DCE", trading_days=frozenset(WEEK_DATES),
        holidays=frozenset({date(2026, 12, 16)}))
    fb_hol = feedback_for_dataset("M0", "DCE", "d", start=WEEK[0],
                                  end=WEEK[-1], calendar=holiday,
                                  now=datetime(2026, 12, 19, tzinfo=SH))
    assert fb_hol["gaps"]["status"] == "ok" and fb_hol["gaps"]["missing"] == []

    # 夜盘归下一交易日，缺一根分钟线如实报缺
    sessions = (cc.Session(time(21, 0), time(21, 3), trading_day_offset=1),
                cc.Session(time(9, 0), time(9, 1)))
    night_cal = cc.TradingCalendar(exchange="SHFE",
                                   trading_days=frozenset(WEEK_DATES),
                                   sessions=sessions)
    night = pd.DataFrame([
        dict(datetime=ts, open_price=3100, high_price=3101, low_price=3099,
             close_price=3100.5, volume=10)
        for ts in ("2026-12-17 21:00", "2026-12-17 21:02",
                   "2026-12-18 09:00")])
    datalake.write_bars(night, symbol="RB0", exchange="SHFE", interval="1m",
                        market="futures", source="fake-em", calendar=night_cal,
                        now=datetime(2026, 12, 19, tzinfo=SH))
    out = datalake.query_bars(symbol="RB0", exchange="SHFE", interval="1m")
    assert list(out["trading_day"]) == ["2026-12-18"] * 3
    cov = cc.check_coverage(out, interval="1m", start="2026-12-18",
                            end="2026-12-18", calendar=night_cal,
                            now=datetime(2026, 12, 19, tzinfo=SH))
    assert cov["status"] == "partial"
    assert cov["missing"] == ["2026-12-17 21:01:00"]

    # 未收盘的最后一根：收盘前不算已知收盘，is_complete=False
    before_close = datetime(2026, 12, 18, 14, 0, tzinfo=SH)
    datalake.write_bars(_rows(WEEK, 3200), symbol="M2705", exchange="DCE",
                        interval="d", market="futures", source="fake-em",
                        calendar=cal, now=before_close)
    out = datalake.query_bars(symbol="M2705", exchange="DCE", interval="d")
    assert [bool(x) for x in out["is_complete"]] == [True] * 4 + [False]
    assert cc.daily_close_known(date(2026, 12, 18), now=before_close,
                                calendar=cal) is False
    fb_open = feedback_for_dataset("M2705", "DCE", "d", start=WEEK[0],
                                   end=WEEK[-1], calendar=cal,
                                   now=before_close)
    assert fb_open["gaps"]["incomplete_bars"] == ["2026-12-18"]


# ---------------- 故障模拟：超时 / 单行 / 非法 OHLC / 复权回退 / 写入中断 ----------------

def test_fault_timeout_preserves_last_success(lake):
    fetch_inputs("M0", _fake({"M0": 3000}, []), **RANGE)
    before = _entry("M0", "DCE")
    res = fetch_inputs("M0", _fake({}, [], fail={"M0"}), update=True, **RANGE)
    item = res["items"][0]
    assert item["ok"] is False and "TimeoutError" in item["error"]
    last = item["feedback"]["last_success"]
    assert last["count"] == 5 and last["source"] == "fake-em"
    assert last["fetched_at"] == before["fetched_at"]
    assert last["version"] == before["version"]
    assert _closes("M0", "DCE") == [3000 + i for i in range(5)]
    assert _entry("M0", "DCE")["version"] == before["version"]


def test_fault_single_row_and_illegal_ohlc(lake):
    illegal_m0 = pd.concat([
        _rows(WEEK[:2], 3000),
        _rows([WEEK[2]], 9999).assign(close_price=19999.0),  # close 高于 high
    ], ignore_index=True)
    all_illegal = _rows(WEEK[:2], 3400).assign(close_price=99999.0)
    spec = {"RB0": _rows([WEEK[-1]], 3100), "M0": illegal_m0,
            "I0": all_illegal}
    res = fetch_inputs("RB0\nM0\nI0", _fake(spec, []), **RANGE)
    by_symbol = {i["identity"]["symbol"]: i for i in res["items"]}
    # 单行：能看，但不声称覆盖完整
    single = by_symbol["RB0"]
    assert single["ok"] is True and single["feedback"]["count"] == 1
    assert single["feedback"]["gaps"]["status"] != "ok"
    assert _closes("RB0", "SHFE") == [3100.0]
    # 非法 OHLC 拒收并报原因/条数，好根照常落盘
    m0 = by_symbol["M0"]
    assert m0["ok"] is True and m0["rejected_count"] == 1
    assert m0["rejected"][0]["reason"] == "invalid_ohlc"
    assert _closes("M0", "DCE") == [3000.0, 3001.0]
    # 整批非法：该项失败且不建数据集，其余项可查看
    i0 = by_symbol["I0"]
    assert i0["ok"] is False and i0["rejected_count"] == 2
    assert {r["reason"] for r in i0["rejected"]} == {"invalid_ohlc"}
    assert res["ok"] == 2 and res["viewable"] is True
    assert not datalake.dataset_file("I0", "DCE", "d").exists()


def test_fault_adjust_fallback_blocks_overwrite_and_is_visible_when_fresh(lake):
    fetch_inputs("600519", _fake({"600519": 1400}, []), **RANGE)
    before = _entry("600519", "SSE")
    assert before["adj"] == "qfq"
    # 已有 qfq 时回退不复权：拒绝覆盖，旧值/旧来源/原日期保留
    fallback = _rows(WEEK, 1500, source="fake-sina", adj="")
    res = fetch_inputs("600519", _fake({"600519": fallback}, []),
                       update=True, **RANGE)
    item = res["items"][0]
    assert item["ok"] is False and "adjust fallback" in item["error"]
    assert item["feedback"]["last_success"]["source"] == "fake-em"
    assert _closes("600519", "SSE") == [1400 + i for i in range(5)]
    assert _entry("600519", "SSE")["adj"] == "qfq"
    assert _entry("600519", "SSE")["version"] == before["version"]
    # 无已有数据时回退如实落盘：口径标不复权、来源标实际渠道，不冒充 qfq
    fresh = _rows(WEEK, 20, source="fake-sina", adj="")
    res = fetch_inputs("000002", _fake({"000002": fresh}, []), **RANGE)
    fb = res["items"][0]["feedback"]
    assert res["items"][0]["ok"] is True
    assert fb["caliber"]["adjust"] == "" and fb["source"] == "fake-sina"
    assert _entry("000002", "SZSE")["adj"] == ""


def test_fault_write_interruption_rolls_back_file_and_overview(lake, monkeypatch):
    fetch_inputs("M0", _fake({"M0": 3000}, []), **RANGE)
    path = datalake.dataset_file("M0", "DCE", "d")
    before_bytes = path.read_bytes()
    before_overview = datalake.load_overview()
    original_write = datalake._write_parquet

    def boom(df, p):
        p.with_name(p.stem + ".tmp.parquet").write_bytes(b"partial")
        raise OSError("simulated interruption")

    monkeypatch.setattr(datalake, "_write_parquet", boom)
    res = fetch_inputs("M0", _fake({"M0": 3100}, []), update=True, **RANGE)
    assert res["items"][0]["ok"] is False
    assert path.read_bytes() == before_bytes
    assert datalake.load_overview() == before_overview
    assert not list(path.parent.glob("*.tmp.parquet"))
    assert not list(path.parent.glob("*.bak.parquet"))

    # Parquet 已替换后索引写入失败，同样回滚旧文件
    monkeypatch.setattr(datalake, "_write_parquet", original_write)
    monkeypatch.setattr(
        datalake, "upsert_overview",
        lambda entry: (_ for _ in ()).throw(OSError("index fail")))
    res = fetch_inputs("M0", _fake({"M0": 3200}, []), update=True, **RANGE)
    assert res["items"][0]["ok"] is False
    assert path.read_bytes() == before_bytes
    assert datalake.load_overview() == before_overview
    assert _closes("M0", "DCE") == [3000 + i for i in range(5)]


# ---------------- 选三项、失败一项、单独重试 ----------------

def test_three_selected_one_fails_retry_only_failed(lake):
    calls = []
    spec = {"M0": 3000, "RB0": 3100, "I0": 800}
    res = fetch_inputs("M0\nRB0\nI0", _fake(spec, calls, fail={"RB0"}), **RANGE)
    assert res["ok"] == 2 and res["viewable"] is True
    assert [i["identity"]["symbol"] for i in res["failed"]] == ["RB0"]
    versions = {s: _entry(s, ex)["version"]
                for s, ex in (("M0", "DCE"), ("I0", "DCE"))}
    calls.clear()
    retry = retry_failed(res, _fake(spec, calls), today=RANGE["today"])
    assert [c[1] for c in calls] == ["RB0"]  # 只重试失败项
    assert retry["ok"] == 1 and retry["items"][0]["ok"] is True
    assert _closes("RB0", "SHFE") == [3100 + i for i in range(5)]
    for symbol, exchange in (("M0", "DCE"), ("I0", "DCE")):
        assert _entry(symbol, exchange)["version"] == versions[symbol]


# ---------------- 界面、工具、CSV 与本地文件数值一致 ----------------

def _parse_export(text):
    meta, body = {}, []
    for line in text.splitlines():
        if line.startswith("# "):
            key, _, value = line[2:].partition(": ")
            meta[key] = value
        elif line.strip():
            body.append(line)
    rows = list(csv.DictReader(io.StringIO("\n".join(body))))
    return meta, rows


def test_ui_tool_csv_and_local_file_values_agree(lake, tmp_path, capsys):
    fetch_inputs("M0", _fake({"M0": 3000}, []), **RANGE)
    expected = [3000.0 + i for i in range(5)]
    entry = _entry("M0", "DCE")

    # 本地文件：绕开 datalake 查询，直接读 Parquet 与 overview
    con = duckdb.connect()
    try:
        local = con.execute(
            "SELECT close_price FROM read_parquet(?) ORDER BY datetime",
            [entry["location"]]).fetchall()
    finally:
        con.close()
    assert [float(r[0]) for r in local] == expected
    assert entry["count"] == 5 and entry["source"] == "fake-em"

    # 界面（旧面板 ui_data + 四屏 workbench_data）
    ui = ui_data.get_kline("M0", "d", 120)
    assert [b["close"] for b in ui["bars"]] == expected
    assert [r["close_price"] for r in ui["feedback"]["table"]["rows"]] == expected
    wb = workbench_data.kline_payload("M0", "d", 400)
    assert [b["close"] for b in wb["bars"]] == expected
    assert [r["close_price"] for r in wb["feedback"]["table"]["rows"]] == expected
    for fb in (ui["feedback"], wb["feedback"]):
        assert fb["count"] == 5 and fb["source"] == "fake-em"
        assert fb["location"] == entry["location"]
        assert fb["digest"] == entry["digest"]
        assert fb["version"] == entry["version"]
    datasets = ui_data.get_data()["datasets"]
    assert datasets[0]["feedback"]["count"] == 5
    assert datasets[0]["feedback"]["source"] == "fake-em"

    # 工具（quant_api，pi 扩展走这条）
    assert quant_api.main(["bars", "M0", "--json"]) == 0
    tool_rows = json.loads(capsys.readouterr().out)
    assert [float(r["close_price"]) for r in tool_rows] == expected
    assert {r["exchange"] for r in tool_rows} == {"DCE"}
    assert {r["source"] for r in tool_rows} == {"fake-em"}
    assert quant_api.main(["overview"]) == 0
    overview = json.loads(capsys.readouterr().out)
    assert overview["total"] == 1 and overview["total_rows"] == 5

    # CSV（result_feedback 导出 + 旧 CLI export）
    out_csv = tmp_path / "m0.csv"
    exported = export_csv("M0", "DCE", "d", path=out_csv)
    meta, rows = _parse_export(out_csv.read_text(encoding="utf-8-sig"))
    assert [float(r["close_price"]) for r in rows] == expected
    assert meta["count"] == "5" and meta["source"] == "fake-em"
    assert meta["location"] == entry["location"]
    assert meta["dataset_digest"] == entry["digest"]
    assert meta["digest"] == exported["slice"]["digest"]
    cli_csv = tmp_path / "m0_cli.csv"
    assert data_import.main(["export", "M0", "--exchange", "DCE",
                             "--out", str(cli_csv)]) == 0
    capsys.readouterr()
    meta2, rows2 = _parse_export(cli_csv.read_text(encoding="utf-8-sig"))
    assert [float(r["close_price"]) for r in rows2] == expected
    assert meta2["dataset_digest"] == entry["digest"]


def test_ambiguous_same_code_never_mixes_in_ui_tool_or_export(
        lake, tmp_path, capsys):
    datalake.write_bars(_rows(WEEK, 10, adj="qfq"), symbol="000001",
                        exchange="SZSE", interval="d", market="stock",
                        source="fake-em", adjust="qfq")
    datalake.write_bars(_rows(WEEK, 3900), symbol="000001", exchange="SSE",
                        interval="d", market="index", source="fake-em",
                        adjust="")
    stock_closes = [10.0 + i for i in range(5)]
    index_closes = [3900.0 + i for i in range(5)]

    # vt_symbol 形式本身带交易所，必须能消歧
    assert resolve_symbol("000001.SZSE").market == "stock"
    assert resolve_symbol("000001.SSE").market == "index"

    # 界面：裸代码不混读、要求选择；带交易所只读一份
    for payload in (ui_data.get_kline("000001", "d", 120),
                    workbench_data.kline_payload("000001", "d", 400)):
        assert payload["bars"] == []
        assert payload["needs_choice"] is True
        assert {c["market"] for c in payload["candidates"]} == {
            "stock", "index"}
    assert [b["close"] for b in
            ui_data.get_kline("000001.SZSE", "d", 120)["bars"]] == stock_closes
    assert [b["close"] for b in
            ui_data.get_kline("000001", "d", 120,
                              exchange="SSE")["bars"]] == index_closes
    assert [b["close"] for b in
            workbench_data.kline_payload("000001.SSE", "d", 400)["bars"]
            ] == index_closes

    # 工具：裸代码报错要求选择，不输出混排数值
    assert quant_api.main(["bars", "000001", "--json"]) != 0
    tool = json.loads(capsys.readouterr().out)
    assert tool["needs_choice"] is True
    assert {c["market"] for c in tool["candidates"]} == {"stock", "index"}
    assert quant_api.main(["bars", "000001.SZSE", "--json"]) == 0
    rows = json.loads(capsys.readouterr().out)
    assert [float(r["close_price"]) for r in rows] == stock_closes

    # 导出/反馈：裸代码不静默取第一份
    fb = feedback_for_dataset("000001", None, "d")
    assert fb["ok"] is False and fb["needs_choice"] is True
    with pytest.raises(ValueError, match="选择|歧义"):
        export_csv("000001", None, "d")
    out_csv = tmp_path / "ambiguous.csv"
    assert data_import.main(["export", "000001",
                             "--out", str(out_csv)]) == 1
    capsys.readouterr()
    assert not out_csv.exists()
    meta, rows = _parse_export(
        export_csv("000001", "SZSE", "d")["csv"])
    assert [float(r["close_price"]) for r in rows] == stock_closes
    assert meta["exchange"] == "SZSE" and meta["market"] == "stock"


# ---------------- 旧版 ensure 和回测仍读相同数据目录 ----------------

def test_legacy_ensure_and_backtest_read_same_data_dir(
        lake, tmp_path, monkeypatch):
    fetch_inputs("RB0", _fake({"RB0": 3100}, []), **RANGE)
    entry = _entry("RB0", "SHFE")
    cfg_path = tmp_path / "acceptance_cfg.toml"
    cfg_path.write_text(
        'name = "acceptance_cfg"\n'
        'description = "v0.4.3 acceptance"\n'
        'strategy = "strategies.sma_cross:SmaCrossStrategy"\n'
        "[data]\n"
        'source = "db"\n'
        'vt_symbols = ["RB0.SHFE"]\n'
        'interval = "d"\n'
        f"start = {WEEK[0]}\n"
        f"end = {WEEK[-1]}\n"
        "[cost]\ncapital = 1000000\nrate = 0.0001\n",
        encoding="utf-8")

    # 旧版 ensure：读同一数据目录，已有数据直接跳过、不再取数
    # （整周工作日齐全判覆盖完整；缺行时未知日历判待核对，见样例 B）
    def forbidden_fetch(*args):
        raise AssertionError("ensure 不应重新取数")

    monkeypatch.setattr(data_import, "fetch", forbidden_fetch)
    ensured = data_import.ensure_config(str(cfg_path), log=lambda *_: None)
    assert ensured[0]["ok"] is True and ensured[0]["action"] == "skip"
    assert ensured[0]["count"] == entry["count"] == 5
    assert ensured[0]["source"] == entry["source"]
    assert ensured[0]["coverage_status"] == "ok"
    assert ensured[0]["coverage_label"] == "已覆盖"

    # 回测预检核心与 run_meta manifest：同一 overview、同一数值
    cfg = load_backtest_config(cfg_path)
    entries = datalake.load_overview()
    reqs = dataflow.config_requirements(cfg, entries)
    assessed = dataflow.assess_requirement(reqs[0], entries)
    assert assessed["status"] == "ok"
    manifest = dataflow.dataset_manifest(cfg, entries)
    assert manifest["RB0.SHFE"]["count"] == 5
    assert manifest["RB0.SHFE"]["source"] == "fake-em"
    assert manifest["RB0.SHFE"]["start"] == entry["start"]
    assert manifest["RB0.SHFE"]["end"] == entry["end"]
    assert manifest["RB0.SHFE"]["coverage"]["label"] == "覆盖完整"

    # vnpy_duckdb 适配器契约：root=_overview.json 所在目录，
    # files 相对 root，按 symbol/exchange/interval 过滤读同一 Parquet
    assert datalake.OVERVIEW_FILE.parent == lake / "bars"
    assert entry["files"] == ["d/RB0_SHFE.parquet"]
    files = [(lake / "bars" / rel).as_posix() for rel in entry["files"]]
    con = duckdb.connect()
    try:
        bars = con.execute(
            "SELECT datetime, volume, turnover, open_interest, open_price, "
            "high_price, low_price, close_price FROM read_parquet(?) "
            "WHERE symbol = ? AND exchange = ? AND interval = ? "
            "AND datetime >= ? AND datetime <= ? ORDER BY datetime",
            [files, "RB0", "SHFE", "d",
             datetime(2026, 12, 14), datetime(2026, 12, 18, 23, 59)],
        ).fetchall()
    finally:
        con.close()
    assert [float(r[7]) for r in bars] == [3100.0 + i for i in range(5)]


def test_custom_data_dir_reaches_backtest_vt_setting(tmp_path, monkeypatch):
    # THESISFOLIO_DATA_DIR 覆盖时，回测的 vnpy 数据库路径跟随同一数据根，
    # 不能还指回默认 data/bars（ensure 写一处、回测读另一处）
    custom = tmp_path / "custom-data"
    vt_file = tmp_path / ".vntrader" / "vt_setting.json"
    monkeypatch.setattr(tf_config, "load_settings",
                        lambda: SimpleNamespace(vt_setting_file=vt_file))
    monkeypatch.setattr(tf_config, "data_root", lambda: custom)
    tf_config.ensure_vt_setting()
    written = json.loads(vt_file.read_text(encoding="utf-8"))
    assert written["database.name"] == "duckdb"
    assert written["database.database"] == str(custom / "bars")
    assert written["database.timezone"] == "Asia/Shanghai"

    # 模板默认值随数据根更新；用户显式改过的路径不被覆盖
    vt_file.write_text(json.dumps(
        {"database.name": "duckdb", "database.database": "data/bars",
         "database.timezone": "Asia/Shanghai"}), encoding="utf-8")
    tf_config.ensure_vt_setting()
    assert json.loads(vt_file.read_text(
        encoding="utf-8"))["database.database"] == str(custom / "bars")
    vt_file.write_text(json.dumps(
        {"database.name": "duckdb",
         "database.database": "/elsewhere/bars",
         "database.timezone": "Asia/Shanghai"}), encoding="utf-8")
    tf_config.ensure_vt_setting()
    assert json.loads(vt_file.read_text(
        encoding="utf-8"))["database.database"] == "/elsewhere/bars"
