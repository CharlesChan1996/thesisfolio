import sys
from pathlib import Path

import pandas as pd
import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "scripts"))

from thesisfolio import datalake  # noqa: E402
from thesisfolio.research_store import ResearchStore  # noqa: E402
import verify as verify_cli  # noqa: E402


@pytest.fixture()
def store(tmp_path):
    s = ResearchStore(tmp_path / "research.db", tmp_path / "research")
    yield s
    s.close()


@pytest.fixture()
def lake(tmp_path, monkeypatch):
    bars = tmp_path / "bars"
    monkeypatch.setattr(datalake, "BARS_DIR", bars)
    monkeypatch.setattr(datalake, "OVERVIEW_FILE", bars / "_overview.json")
    # 0.4.3-06 守卫：合约须可确认（JM0/DCE）、到期区间工作日齐全才结算
    days = ["2026-11-30", "2026-12-01", "2026-12-02", "2026-12-03", "2026-12-04",
            "2026-12-07", "2026-12-08", "2026-12-09", "2026-12-10"]
    closes = [100, 102, 103, 104, 105, 106, 107, 108, 110]
    df = pd.DataFrame([
        dict(datetime=d, open_price=c, high_price=c + 2,
             low_price=85 if d == "2026-12-04" else c - 2, close_price=c, volume=100)
        for d, c in zip(days, closes)])
    datalake.write_bars(df, symbol="JM0", exchange="DCE", interval="d", market="futures", source="file")
    return bars


def test_experiment_light_structure_and_stats(store):
    parent = store.create_thesis("黑色系宏观驱动", falsify_if="跌破 1000", topic="黑色")
    child = store.create_thesis("焦煤底部反转假说", falsify_if="跌破 3000", symbol="JM", topic="焦煤")
    linked = store.link_thesis(child["id"], parent["id"], reason="拆分子问题")
    assert linked["parent_id"] == parent["id"]
    assert [t["id"] for t in store.thesis_children(parent["id"])] == [child["id"]]

    e1 = store.create_experiment(
        "底背离单因子测试", thesis_id=child["id"], goal="底背离是否单独有效",
        spec={"rule": "custom model-led spec", "sample": "2020-2026"},
        command="python scripts/run_backtest.py x", config_path="configs/x.toml",
        data_manifest={"TEST.SHFE d": {"count": 100}},
        result={"returns": [0.01, 0.02, -0.005, 0.015], "note": "model free result"},
        artifact_path="data/results/x", status="completed")
    assert e1["id"] == "RUN-0001"
    assert e1["spec"]["rule"] == "custom model-led spec"
    assert e1["data_fingerprint"]
    e2 = store.create_experiment("底背离+人数分歧", thesis_id=child["id"], spec={"rule": "combination"})
    e2u = store.update_experiment(e2["id"], status="completed", result={"returns": [0.03, -0.01, 0.04]})
    assert e2u["status"] == "completed" and e2u["result"]["returns"][0] == 0.03
    listed = store.list_experiments(thesis_id=child["id"])
    assert {x["id"] for x in listed} == {"RUN-0001", "RUN-0002"}
    comp = store.compare_experiments(["RUN-0001", "RUN-0002"])
    assert len(comp) == 2 and comp[0]["name"] == "底背离单因子测试"
    st = store.experiment_stats("RUN-0001")
    assert st["sample_size"] == 4 and st["advisory"] is True
    assert st["t_stat"] is not None and st["trial_count_reference"] == 2
    # 自由 link
    store.add_link("event", "EV-9999", "thesis", child["id"], "可能影响", note="自由关系")
    store.conn.commit()
    assert store.list_links(to_id=child["id"])[0]["relation"] == "可能影响"


def test_decision_and_opportunity_are_free_form(store):
    t = store.create_thesis("焦煤底部反转假说", falsify_if="跌破 3000", symbol="JM", topic="焦煤")
    opp = store.add_opportunity("焦煤·观察机会", symbol="JM", thesis_id=t["id"], note="观察是否企稳")
    assert opp["id"] == "OPP-0001"
    d1 = store.add_decision(thesis_id=t["id"], opportunity_id=opp["id"], role="ai_view",
                            choice="long", reason="底背离与人数分歧")
    d2 = store.add_decision(thesis_id=t["id"], opportunity_id=opp["id"], stage="human_final",
                            choice="wait", reason="等待确认")
    d3 = store.add_decision(thesis_id=t["id"], actor="review", choice="note", reason="复盘补充")
    assert len(store.list_decisions(thesis_id=t["id"])) == 3
    assert store.get_thesis(t["id"])["decisions"][0]["id"] == d3["id"]
    opp2 = store.update_opportunity(opp["id"], status="closed", note="已结束")
    assert opp2["status"] == "closed"
    assert len(store.list_opportunities(status="closed")) == 1


def test_verify_prediction_no_lookahead_and_stats(store, lake, tmp_path):
    t = store.create_thesis("JM0 底部反转", falsify_if="跌破 80", symbol="JM0", topic="测试")
    p1 = store.add_prediction(t["id"], symbol="JM0", direction="long", expiry="2026-12-10",
                              baseline_at="2026-12-01", baseline_price=100,
                              target_low=105, target_high=115, interval="d")
    p2 = store.add_prediction(symbol="JM0", direction="short", expiry="2026-12-20",
                              baseline_at="2026-12-01", baseline_price=100, interval="d")  # 独立预测，无 thesis
    # 未到期：不应结算
    res_early = verify_cli.verify_predictions(store, now="2026-12-09")
    assert all(r["status"] == "pending" for r in res_early)
    assert store.get_outcome(p1["id"]) is None
    # 到期结算 p1（p2 未到期）
    res = verify_cli.verify_predictions(store, now="2026-12-10T15:00:00")  # 到期日收盘后
    by_id = {r["prediction_id"]: r for r in res}
    assert by_id[p1["id"]]["status"] == "settled"
    assert by_id[p2["id"]]["status"] == "pending"
    out = store.get_outcome(p1["id"])
    assert out["direction_hit"] == 1
    assert out["price"] == 110.0
    # 只用预测时点之后的数据：区间最低 12-04 低价 85，最大不利 -15%
    assert out["max_adverse"] == pytest.approx(-15.0)
    assert out["change_pct"] == pytest.approx(10.0)
    assert "target_hit=True" in out["note"]
    # 无 baseline_price 时用基准时点前最后一根已可用收盘（11-30 close=100）
    p3 = store.add_prediction(t["id"], symbol="JM0", direction="long", expiry="2026-12-10",
                              baseline_at="2026-12-01", interval="d")
    res3 = verify_cli.verify_predictions(store, now="2026-12-10T15:00:00", symbol="JM0")
    out3 = store.get_outcome(p3["id"])
    assert out3 and out3["price"] == 110.0 and out3["direction_hit"] == 1
    # thesis_show 与 context 带 outcome / decision
    store.add_decision(thesis_id=t["id"], role="review", choice="note", reason="复盘")
    full = store.get_thesis(t["id"])
    assert full["predictions"][0]["outcome"]["price"] == 110.0
    ctx = store.build_context("JM0 底部反转还能做多吗")
    assert any(x["id"] == t["id"] for x in ctx["theses"])
    assert ctx["decisions"]
    # 原始统计
    stats = store.stats()
    assert stats["settled"] >= 2
    assert stats["hit_rate"] == 1.0
    assert stats["by_symbol"]["JM0"]["n"] >= 2
    assert stats["recent_outcomes"]


def test_cli_light_commands(tmp_path, capsys):
    import research as research_cli
    db, rdir = tmp_path / "research.db", tmp_path / "research"
    base = ["--db", str(db), "--research-dir", str(rdir)]
    assert research_cli.main(base + ["thesis_create", "--title", "测试分支", "--falsify-if", "跌破 100", "--symbol", "RB"]) == 0
    assert research_cli.main(base + ["experiment_create", "--name", "自由实验", "--thesis", "TH-0001",
                                     "--spec", '{"anything": 1}', "--result", '{"returns": [0.1, 0.2]}']) == 0
    assert research_cli.main(base + ["experiment_stats", "--id", "RUN-0001"]) == 0
    assert research_cli.main(base + ["decision_add", "--thesis", "TH-0001", "--role", "free_role",
                                     "--choice", "wait", "--reason", "自由记录"]) == 0
    assert research_cli.main(base + ["opportunity_add", "--title", "观测机会", "--symbol", "RB"]) == 0
    assert research_cli.main(base + ["stats"]) == 0
    out = capsys.readouterr().out
    assert "RUN-0001" in out or "ok" in out


def test_schema_v1_migrates_to_v3(tmp_path):
    import sqlite3
    db = tmp_path / "old.db"
    con = sqlite3.connect(db)
    con.executescript("""
    CREATE TABLE meta(key TEXT PRIMARY KEY, value TEXT);
    INSERT INTO meta VALUES('schema_version','1');
    CREATE TABLE run(id TEXT PRIMARY KEY, thesis_id TEXT, name TEXT, variant TEXT, spec_json TEXT,
      status TEXT DEFAULT 'pending', result_json TEXT, artifact_path TEXT, created_at TEXT, updated_at TEXT);
    CREATE TABLE decision(id TEXT PRIMARY KEY, thesis_id TEXT, opportunity_id TEXT, role TEXT NOT NULL,
      choice TEXT, reason TEXT, decided_at TEXT, created_at TEXT);
    CREATE TABLE prediction(id TEXT PRIMARY KEY, thesis_id TEXT, symbol TEXT, baseline_at TEXT,
      baseline_price REAL, direction TEXT, target_low REAL, target_high REAL, expiry TEXT,
      settlement_rule TEXT, status TEXT DEFAULT 'open', created_at TEXT);
    """)
    con.commit(); con.close()
    s = ResearchStore(db, tmp_path / "research")
    try:
        assert s.schema_version() == 3
        cols = {r[1] for r in s.conn.execute("PRAGMA table_info(run)")}
        assert {"goal", "command", "config_path", "data_manifest", "data_fingerprint"} <= cols
        cols_d = {r[1] for r in s.conn.execute("PRAGMA table_info(decision)")}
        assert {"stage", "actor"} <= cols_d
        cols_p = {r[1] for r in s.conn.execute("PRAGMA table_info(prediction)")}
        assert "interval" in cols_p
        assert s._one("SELECT name FROM sqlite_master WHERE type='table' AND name='opportunity'")
    finally:
        s.close()
