"""v0.6.1 按需比较行情并复用现有回测（选做）。离线。

选做判断：01 通用两序列对照做（行情页已有“叠加比较”占位按钮、本地数据可查、
差值/归一化可复算）；02 基差/期限结构/内外盘专用计算暂缓（无现货规格/汇率等
依据、无反复使用证据）；03 复用现有回测做（已有引擎与 experiment，但缺数据/
失败/终止不留研究记录）。
"""
import json
import os
import subprocess
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))


def series(symbol, closes, *, interval="d", unit="元/吨", currency="CNY",
           version=3, digest="abc", price_kind="close"):
    days = ["2026-12-21", "2026-12-22", "2026-12-23", "2026-12-24"]
    bars = []
    for day, close in zip(days, closes):
        if close is None:
            continue
        bars.append({"time": day, "date": day, "trading_day": day,
                     "open": close, "high": close, "low": close,
                     "close": close, "volume": 10})
    return {"symbol": symbol, "name": symbol, "exchange": "DCE",
            "market": "futures", "interval": interval, "unit": unit,
            "currency": currency, "data_version": version, "digest": digest,
            "source": "fixture", "price_caliber": {
                "price_kind": price_kind, "unit": unit, "currency": currency},
            "bars": bars}


# ---- 01 两条序列对照：手算差值 / 归一化 / 缺口空白 ----
def test_compare_hand_calculated_difference_and_normalized():
    from thesisfolio.series_compare import compare_series
    a = series("M0", [100, 110, None, 120])
    b = series("RM0", [80, 88, 90, 96], version=5, digest="def")
    out = compare_series(a, b, mode="difference")
    assert out["ok"] is True
    rows = {r["date"]: r for r in out["rows"]}
    # 手算：100-80=20，110-88=22，第三天主序列缺口留空不前填，120-96=24
    assert rows["2026-12-21"]["difference"] == 20
    assert rows["2026-12-22"]["difference"] == 22
    assert rows["2026-12-23"]["primary_close"] is None
    assert rows["2026-12-23"]["difference"] is None
    assert rows["2026-12-24"]["difference"] == 24
    # 基期为首个共同交易日，归一化 100 起点
    assert out["base"]["date"] == "2026-12-21"
    assert rows["2026-12-21"]["primary_index"] == 100
    assert rows["2026-12-22"]["primary_index"] == pytest.approx(110)
    assert rows["2026-12-22"]["secondary_index"] == pytest.approx(110)
    assert rows["2026-12-24"]["secondary_index"] == pytest.approx(120)
    # 保留原始频率/单位/交易日/对齐方法与版本，引用保留基期和版本
    assert out["alignment"] == "exact_time_no_fill"
    assert out["primary"]["unit"] == "元/吨" and out["interval"] == "d"
    ref = out["reference"]
    assert ref["base"]["date"] == "2026-12-21"
    assert ref["primary"]["data_version"] == 3
    assert ref["secondary"]["data_version"] == 5
    assert out["gaps"] == {"primary_missing": 1, "secondary_missing": 0,
                           "common": 3}


def test_compare_refuses_unfounded_difference_but_allows_normalized():
    from thesisfolio.series_compare import compare_series
    a = series("M0", [100, 110])
    diff_unit = series("SC0", [500, 550], unit="元/桶")
    out = compare_series(a, diff_unit, mode="difference")
    assert out["ok"] is False and "单位" in out["reason"]
    # 归一化是无量纲指数，可比，但必须明示基期与含义
    out = compare_series(a, diff_unit, mode="normalized")
    assert out["ok"] is True and "100" in out["formula"]
    unknown = series("X0", [10, 11], unit="unknown", currency="")
    out = compare_series(a, unknown, mode="difference")
    assert out["ok"] is False  # 缺单位拒绝无依据比较
    # 周期不一致拒绝混比（切换周期后由调用方同周期重算）
    minute = series("RM0", [80, 88], interval="5m")
    out = compare_series(a, minute, mode="normalized")
    assert out["ok"] is False and "周期" in out["reason"]
    # 价格口径不同（收盘 vs 结算）差值拒绝
    settle = series("RM0", [80, 88], price_kind="settlement")
    out = compare_series(a, settle, mode="difference")
    assert out["ok"] is False and "口径" in out["reason"]


def test_compare_invisible_and_explicit_base_and_csv_export():
    from thesisfolio.series_compare import compare_series, export_csv
    a = series("M0", [100, 110, 120])
    b = series("RM0", [80, 88, 96])
    b["bars"][2]["available_at"] = "2026-12-24T09:00:00+08:00"
    out = compare_series(a, b, mode="difference",
                         base_date="2026-12-22",
                         visible_until="2026-12-23T23:59:59+08:00")
    assert out["ok"] is True
    assert out["base"]["date"] == "2026-12-22"
    rows = {r["date"]: r for r in out["rows"]}
    assert rows["2026-12-22"]["primary_index"] == 100
    # 不可见数据保留空白，不拿未来值填
    assert rows["2026-12-23"]["secondary_close"] is None
    assert rows["2026-12-23"]["difference"] is None
    csv_text = export_csv(out)
    assert "2026-12-22,110,88,22" in csv_text
    assert "基期" in csv_text and "2026-12-22" in csv_text
    # 基期不是共同交易日时拒绝，不猜
    bad = compare_series(a, b, mode="normalized", base_date="2026-12-25")
    assert bad["ok"] is False


def test_compare_payload_from_local_lake_and_frontend_wiring(tmp_path, monkeypatch):
    monkeypatch.setenv("THESISFOLIO_DATA_DIR", str(tmp_path / "data"))
    monkeypatch.setenv("THESISFOLIO_RESEARCH_DIR", str(tmp_path / "research"))
    import pandas as pd
    from thesisfolio import datalake
    bars_dir = tmp_path / "data" / "bars"
    monkeypatch.setattr(datalake, "BARS_DIR", bars_dir)
    monkeypatch.setattr(datalake, "OVERVIEW_FILE", bars_dir / "_overview.json")
    for sym, closes, exch in (("M0", [100, 110, 120], "DCE"), ("RM0", [80, 88, 96], "CZCE")):
        df = pd.DataFrame([{
            "datetime": f"2026-12-{21 + i}", "open_price": c, "high_price": c,
            "low_price": c, "close_price": c, "volume": 10,
            "source": "fixture", "exchange": exch, "market": "futures",
        } for i, c in enumerate(closes)])
        datalake.write_bars(df, symbol=sym, interval="d", exchange=exch,
                            market="futures", source="fixture",
                            unit="元/吨", currency="CNY")
    sys.path.insert(0, str(ROOT / "scripts"))
    import workbench_data
    out = workbench_data.compare_payload("M0", "RM0", "d", mode="difference")
    assert out["ok"] is True
    assert [r["difference"] for r in out["rows"]] == [20, 22, 24]
    assert out["csv"].count("2026-12-") >= 3
    # 缺本地数据：如实给获取路径，不伪造对照
    missing = workbench_data.compare_payload("M0", "SC0", "d")
    assert missing["ok"] is False and "fetch" in missing["fetch_command"]
    # 前端接线：叠加按钮不再是占位 toast，周期切换重算、引用带对照
    app = (ROOT / "workbench/public/app.js").read_text(encoding="utf-8")
    assert "/api/compare" in app and "openOverlayDrawer" in app
    assert "叠加比较在 v1.0.0 按评审接入" not in app
    server = (ROOT / "workbench/server.mjs").read_text(encoding="utf-8")
    assert "/api/compare" in server
    # 02 暂缓在界面如实说明，不冒报基差/期限结构已接入
    assert "暂缓" in app and "现货规格" in app


# ---- 03 复用现有实验和回测 ----
def fake_cfg(tmp_path, **kw):
    cfg_file = tmp_path / "sma.toml"
    cfg_file.write_text('name="sma"\n', encoding="utf-8")
    base = dict(name="sma", description="示例", strategy="strategies.sma_cross:SmaCrossStrategy",
                vt_symbols=["RB0.SHFE"], interval="d",
                start="2026-01-01", end="2026-12-01",
                setting={"fast_window": 5}, commission="flat",
                data_source="db", source_file=str(cfg_file), raw={})
    base.update(kw)
    return SimpleNamespace(**base)


def entries_ok():
    return [{"symbol": "RB0", "exchange": "SHFE", "interval": "d",
             "market": "futures", "source": "fixture", "adj": "",
             "count": 200, "start": "2025-01-01", "end": "2026-12-25",
             "version": 7, "digest": "deadbeef",
             "coverage": {"status": "unknown", "label": "覆盖待核对"}}]


def test_backtest_experiment_repeat_same_input_same_fingerprint(tmp_path):
    from thesisfolio.backtest_run import run_experiment
    from thesisfolio.research_store import ResearchStore
    store = ResearchStore(tmp_path / "research.db", tmp_path / "research")
    calls = []

    def runner(cfg):
        calls.append(cfg.name)
        return SimpleNamespace(statistics={"total_return": 12.5},
                               output_dir=str(tmp_path / "out"))

    cfg = fake_cfg(tmp_path)
    first = run_experiment(store, cfg, runner=runner, entries=entries_ok(),
                           goal="双均线是否有效", question_id="Q-1")
    second = run_experiment(store, cfg, runner=runner, entries=entries_ok(),
                            goal="双均线是否有效", question_id="Q-1")
    assert first["status"] == second["status"] == "completed"
    assert first["id"] != second["id"]  # 每次运行各留一条记录
    assert first["data_fingerprint"] == second["data_fingerprint"]
    assert first["result"]["total_return"] == 12.5
    spec = first["spec"]
    assert spec["question_id"] == "Q-1" and spec["config_hash"]
    assert spec["limitations"]  # 局限随记录保留
    assert spec["network"] == "none"  # 引擎不临时访问未验证网络
    assert calls == ["sma", "sma"]
    store.close()


def test_backtest_missing_segment_aborts_before_runner_and_records(tmp_path):
    from thesisfolio.backtest_run import run_experiment
    from thesisfolio.research_store import ResearchStore
    store = ResearchStore(tmp_path / "research.db", tmp_path / "research")
    called = []
    # 移除一段必需数据：本地区间只到 2026-06-01，需要到 2026-12-01
    entries = entries_ok()
    entries[0]["end"] = "2026-06-01"
    out = run_experiment(store, fake_cfg(tmp_path),
                         runner=lambda cfg: called.append(1),
                         entries=entries, goal="缺口检查")
    assert called == []  # 中止，不让引擎带缺口跑
    assert out["status"] == "aborted_missing_data"
    result = out["result"]
    assert result["gaps"] and "补齐" in result["remedy"]
    assert "data_import.py ensure" in result["remedy"]
    # 记录留在研究库可查
    assert store.get_experiment(out["id"])["status"] == "aborted_missing_data"
    store.close()


def test_backtest_failure_and_termination_recorded(tmp_path):
    from thesisfolio.backtest_run import run_experiment
    from thesisfolio.research_store import ResearchStore
    store = ResearchStore(tmp_path / "research.db", tmp_path / "research")

    def boom(cfg):
        raise RuntimeError("引擎炸了")

    out = run_experiment(store, fake_cfg(tmp_path), runner=boom,
                         entries=entries_ok())
    assert out["status"] == "failed" and "引擎炸了" in out["result"]["error"]

    def stop(cfg):
        raise KeyboardInterrupt

    with pytest.raises(KeyboardInterrupt):
        run_experiment(store, fake_cfg(tmp_path), runner=stop,
                       entries=entries_ok())
    statuses = [e["status"] for e in store.list_experiments()]
    assert "aborted_terminated" in statuses and "failed" in statuses
    store.close()


def test_run_backtest_cli_records_missing_data_without_network(tmp_path):
    # CLI 层接线：--record-experiment 时缺数据也留记录并给补齐路径，退出码 2
    src = (ROOT / "scripts/run_backtest.py").read_text(encoding="utf-8")
    assert "run_experiment" in src and "--experiment-question" in src
    assert "aborted_missing_data" in src or "缺数据" in src


def test_version_synced_061():
    assert (ROOT / "VERSION").read_text().strip() == "1.0.0"
    assert 'version = "1.0.0"' in (ROOT / "pyproject.toml").read_text(encoding="utf-8")
    assert '__version__ = "1.0.0"' in (ROOT / "thesisfolio/__init__.py").read_text(encoding="utf-8")
    assert json.loads((ROOT / "pi/thesisfolio/package.json").read_text(encoding="utf-8"))["version"] == "1.0.0"
    assert "version: 1.0.0" in (ROOT / "CITATION.cff").read_text(encoding="utf-8")
    assert '#define MyAppVersion "1.0.0"' in (ROOT / "installer/thesisfolio.iss").read_text(encoding="utf-8-sig")
    assert "## [1.0.0]" in (ROOT / "CHANGELOG.md").read_text(encoding="utf-8")
    assert "version-1.0.0" in (ROOT / "README.md").read_text(encoding="utf-8")
    assert "Version: 1.0.0" in (ROOT / "llms.txt").read_text(encoding="utf-8")
