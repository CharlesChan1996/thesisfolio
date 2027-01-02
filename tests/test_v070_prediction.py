"""v0.7.0 自愿记录预测的验证与校准（独立选做）。离线。

验收五案例：改判、缺失到期价、同日盘中、手填结果、零预测。
可信结果可重复计算（同输入不重复计数、数据修订后两次结果可回查），
旧观点不串组，不足以评估时不生成肯定结论。
"""
import json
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

DAYS = ["2026-11-30", "2026-12-01", "2026-12-02", "2026-12-03", "2026-12-04",
        "2026-12-07", "2026-12-08", "2026-12-09", "2026-12-10"]
CLOSES = [100, 102, 103, 104, 105, 106, 107, 108, 110]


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
    return bars


def write_jm0(days=DAYS, closes=CLOSES, replace=False):
    rows = [dict(datetime=d, open_price=c, high_price=c + 2, low_price=c - 2,
                 close_price=c, volume=100) for d, c in zip(days, closes)]
    return datalake.write_bars(pd.DataFrame(rows), symbol="JM0", exchange="DCE",
                               interval="d", market="futures", source="file",
                               replace=replace)


def add_pred(store, thesis_id=None, **kw):
    kw.setdefault("symbol", "JM0")
    kw.setdefault("direction", "long")
    kw.setdefault("expiry", "2026-12-10")
    kw.setdefault("baseline_at", "2026-12-01")
    kw.setdefault("interval", "d")
    return store.add_prediction(thesis_id, **kw)


def by_id(results):
    return {r["prediction_id"]: r for r in results}


# ---------------- 01 冻结预测当时的内容 ----------------

def test_user_prediction_frozen_with_probability_statement_caliber(store, lake):
    write_jm0()
    t = store.create_thesis("焦煤偏强", falsify_if="跌破 95", symbol="JM0",
                            topic="黑色", confidence=80)
    p = add_pred(store, t["id"], statement="焦煤到 12-10 仍在 100 上方",
                 probability=0.8, caliber={"price_kind": "close", "adjust": "",
                                           "channel": "file"})
    assert p["origin"] == "user" and p["probability"] == 0.8
    assert p["statement"] == "焦煤到 12-10 仍在 100 上方"
    assert p["frozen_topic"] == "黑色" and p["frozen_confidence"] == 80
    assert p["caliber"]["adjust"] == "" and p["supersedes_id"] is None
    listed = store.list_predictions()[0]
    assert listed["probability"] == 0.8 and listed["caliber"]["channel"] == "file"
    with pytest.raises(ValueError):
        add_pred(store, probability=1.5)  # 概率须在 0-1
    with pytest.raises(ValueError):
        add_pred(store, origin="guess")  # 提交者只能 user/model


def test_revision_creates_new_record_old_group_unchanged(store, lake):
    """改判案例：修订新建记录，原判断分组/评价条件不跟随新版本。"""
    write_jm0()
    t = store.create_thesis("焦煤偏强", falsify_if="跌破 95", symbol="JM0",
                            topic="黑色", confidence=80)
    old = add_pred(store, t["id"], statement="看多", probability=0.8)
    # 观点改判：主题/信心都变，再修订预测为看空
    store.revise_thesis(t["id"], reason="改判", topic="化工", confidence=40)
    new = store.revise_prediction(old["id"], direction="short", probability=0.6,
                                  statement="改看空")
    assert new["id"] != old["id"] and new["supersedes_id"] == old["id"]
    assert new["frozen_topic"] == "化工" and new["frozen_confidence"] == 40
    kept = {p["id"]: p for p in store.list_predictions()}[old["id"]]
    assert kept["direction"] == "long" and kept["probability"] == 0.8
    assert kept["statement"] == "看多" and kept["frozen_topic"] == "黑色"
    res = by_id(verify_cli.verify_predictions(store, now="2026-12-11"))
    assert res[old["id"]]["status"] == "settled"
    assert res[new["id"]]["status"] == "settled"
    stats = store.stats()
    # 旧观点不串组：仍在黑色/>=85? 80 属 70-84；新判断在化工/<50
    assert stats["by_topic"]["黑色"]["prediction_ids"] == [old["id"]]
    assert stats["by_topic"]["化工"]["prediction_ids"] == [new["id"]]
    assert stats["by_confidence"]["70-84"]["prediction_ids"] == [old["id"]]
    assert stats["by_confidence"]["<50"]["prediction_ids"] == [new["id"]]
    assert stats["by_direction"]["long"]["hits"] == 1
    assert stats["by_direction"]["short"]["hits"] == 0


def test_model_speculation_not_counted_as_user_prediction(store, lake):
    """普通研究/模型推测不自动算预测：可结算留痕，但不进可信统计与校准。"""
    write_jm0()
    p = store.record("prediction", {
        "symbol": "JM0", "direction": "long", "expiry": "2026-12-10",
        "baseline_at": "2026-12-01", "probability": 0.9})
    assert p["origin"] == "model"
    verify_cli.verify_predictions(store, now="2026-12-11")
    assert store.get_outcome(p["id"])["verification_status"] == "verified"
    stats = store.stats()
    assert stats["verified"] == 0 and stats["hit_rate"] is None
    assert stats["calibration"]["n"] == 0
    excl = {e["prediction_id"]: e for e in stats["excluded"]}
    assert excl[p["id"]]["category"] == "not_user_submitted"
    # 用户明确提交须带原话：record 声称 user 但无 statement 被拒
    with pytest.raises(ValueError):
        store.record("prediction", {
            "symbol": "JM0", "direction": "long", "expiry": "2026-12-10",
            "baseline_at": "2026-12-01", "origin": "user"})


def test_frozen_caliber_mismatch_pending_review(store, lake):
    write_jm0()  # 湖内不复权、渠道 file
    p = add_pred(store, caliber={"price_kind": "close", "adjust": "qfq"})
    res = by_id(verify_cli.verify_predictions(store, now="2026-12-11"))
    assert res[p["id"]]["status"] == "pending_review"
    assert "口径" in res[p["id"]]["reason"]
    assert store.get_outcome(p["id"]) is None


# ---------------- 02 验证可用的结果 ----------------

def test_missing_expiry_price_listed_with_reason(store, lake):
    """缺失到期价案例：不拿陈旧价结算，统计里单列缺失原因。"""
    write_jm0(days=DAYS[:5], closes=CLOSES[:5])  # 只到 12-04
    p = add_pred(store, probability=0.7)
    res = by_id(verify_cli.verify_predictions(store, now="2026-12-11"))
    assert res[p["id"]]["status"] == "pending_review"
    assert store.get_outcome(p["id"]) is None
    stats = store.stats(now="2026-12-11")
    assert stats["verified"] == 0 and stats["calibration"]["n"] == 0
    excl = {e["prediction_id"]: e for e in stats["excluded"]}
    assert excl[p["id"]]["category"] == "expired_unverified"
    assert stats["missing_reasons"]["expired_unverified"] == 1


def test_same_day_intraday_daily_bars_cannot_settle(store, lake):
    """同日盘中案例：日线收盘在到期后才可用，不用当日收盘结算。"""
    write_jm0()
    p1 = add_pred(store, baseline_at="2026-12-10T10:00:00",
                  expiry="2026-12-10T14:00:00")
    p2 = add_pred(store, baseline_at="2026-12-10T10:00:00", expiry="2026-12-10")
    res = by_id(verify_cli.verify_predictions(store, now="2026-12-11"))
    for p in (p1, p2):
        assert res[p["id"]]["status"] == "pending_review"
        assert "盘中" in res[p["id"]]["reason"]
        assert store.get_outcome(p["id"]) is None
    assert store.stats()["verified"] == 0


def test_rerun_same_input_no_double_count_data_revision_two_results(store, lake):
    write_jm0()
    p = add_pred(store, probability=0.8)
    verify_cli.verify_predictions(store, now="2026-12-11")
    first = store.get_outcome(p["id"])
    assert first["price"] == 110.0
    fp1 = first["provenance"]["input_fingerprint"]
    assert fp1 and first["provenance"]["dataset"]["source"] == "file"
    # 同输入重跑：不重复计数、不写新 outcome
    res = by_id(verify_cli.verify_predictions(store, now="2026-12-12"))
    assert res[p["id"]]["status"] in ("already_verified", "settled")
    assert len(store.list_outcomes()) == 1
    assert store.stats()["verified"] == 1
    # 数据修订（到期价 110 -> 90）：新结果写入，旧结果保留可回查，统计只数最新
    closes = CLOSES[:-1] + [90]
    write_jm0(closes=closes, replace=True)
    res = by_id(verify_cli.verify_predictions(store, now="2026-12-13"))
    assert res[p["id"]]["status"] == "settled"
    outs = store.list_outcomes()
    assert len(outs) == 2
    assert {o["price"] for o in outs} == {110.0, 90.0}
    assert store.get_outcome(p["id"])["price"] == 90.0
    assert store.get_outcome(p["id"])["provenance"]["input_fingerprint"] != fp1
    stats = store.stats()
    assert stats["verified"] == 1 and stats["hits"] == 0  # 只数修订后一条
    # 修订后再重跑同输入仍不重复
    verify_cli.verify_predictions(store, now="2026-12-14")
    assert len(store.list_outcomes()) == 2


def test_manual_result_excluded_from_calibration(store, lake):
    """手填结果案例：单列待核对，不进命中率与校准。"""
    write_jm0()
    p = add_pred(store, probability=0.9)
    store.record_outcome(p["id"], settled_at="2026-12-10", price=110,
                         change_pct=10.0, direction_hit=1, note="手填")
    stats = store.stats(now="2026-12-11")
    assert stats["verified"] == 0 and stats["manual_outcomes"] == 1
    assert stats["calibration"]["n"] == 0
    excl = {e["prediction_id"]: e for e in stats["excluded"]}
    assert excl[p["id"]]["category"] == "manual_outcome"


# ---------------- 03 统计可解释与校准 ----------------

def test_zero_predictions_no_affirmative_conclusion(store, lake):
    """零预测案例：无预测可正常研究，不生成肯定结论。"""
    stats = store.stats()
    assert stats["total_predictions"] == 0 and stats["verified"] == 0
    assert stats["hit_rate"] is None and stats["samples"] == []
    assert stats["calibration"]["n"] == 0
    assert stats["calibration"]["brier"] is None
    assert stats["assessment"]["sufficient"] is False
    assert stats["assessment"]["conclusion"] is None
    assert stats["assessment"]["limitations"]


def test_small_sample_shows_raw_records_and_limitations(store, lake):
    write_jm0()
    p = add_pred(store, statement="看多焦煤", probability=0.8)
    verify_cli.verify_predictions(store, now="2026-12-11")
    stats = store.stats()
    assert stats["verified"] == 1 and stats["hit_rate"] == 1.0  # 原始数照实显示
    assert stats["assessment"]["sufficient"] is False
    assert stats["assessment"]["conclusion"] is None  # 样本少不下肯定结论
    assert any("样本" in x for x in stats["assessment"]["limitations"])
    # 从分组逐条回到原证据
    assert stats["by_symbol"]["JM0"]["prediction_ids"] == [p["id"]]
    sample = stats["samples"][0]
    assert sample["prediction_id"] == p["id"] and sample["statement"] == "看多焦煤"
    assert sample["probability"] == 0.8 and sample["direction_hit"] == 1
    assert sample["provenance"]["baseline_price"] == 100.0
    assert sample["provenance"]["end_price"] == 110.0
    assert sample["provenance"]["caliber"]["channel"] == "file"
    # 明确概率才校准：单样本 Brier=(0.8-1)^2
    cal = stats["calibration"]
    assert cal["n"] == 1 and cal["brier"] == pytest.approx(0.04)
    assert cal["sufficient"] is False and cal["conclusion"] is None


def test_calibration_only_explicit_probability_decidable(store, lake):
    write_jm0()
    # 12 条明确概率（全命中）：概率 0.6 x6、0.9 x6；另 1 条无概率不进校准
    for i in range(12):
        add_pred(store, probability=0.6 if i < 6 else 0.9,
                 statement=f"判断{i}")
    add_pred(store, statement="无概率判断")
    verify_cli.verify_predictions(store, now="2026-12-11")
    stats = store.stats()
    assert stats["verified"] == 13
    cal = stats["calibration"]
    assert cal["n"] == 12
    # Brier = (6*(0.6-1)^2 + 6*(0.9-1)^2)/12 = (6*0.16+6*0.01)/12
    assert cal["brier"] == pytest.approx(0.085)
    bins = {b["label"]: b for b in cal["bins"]}
    assert bins["0.50-0.70"]["n"] == 6
    assert bins["0.50-0.70"]["mean_probability"] == pytest.approx(0.6)
    assert bins["0.50-0.70"]["observed_rate"] == 1.0
    assert len(bins["0.50-0.70"]["prediction_ids"]) == 6
    assert bins["0.85-1.00"]["n"] == 6
    assert cal["sufficient"] is True and cal["conclusion"]
    assert stats["assessment"]["sufficient"] is True
    assert stats["mean_change_pct"] == pytest.approx(10.0)


def test_review_suggestion_requires_user_adoption(store, lake):
    write_jm0()
    p = add_pred(store, probability=0.8)
    verify_cli.verify_predictions(store, now="2026-12-11")
    sug = store.add_review_suggestion("下次同类判断把概率压到 0.7",
                                      prediction_id=p["id"])
    assert sug["status"] == "proposed"
    # 建议本身不写入用户判断、不改历史结论
    assert store.list_decisions() == []
    assert store.list_predictions()[0]["probability"] == 0.8
    with pytest.raises(ValueError):
        store.adopt_review_suggestion(sug["id"], actor="model")
    adopted = store.adopt_review_suggestion(sug["id"], actor="user")
    assert adopted["status"] == "adopted" and adopted["decision_id"]
    decisions = store.list_decisions()
    assert len(decisions) == 1 and decisions[0]["actor"] == "user"
    assert "0.7" in (decisions[0]["choice"] or decisions[0]["reason"] or "")
    with pytest.raises(ValueError):
        store.adopt_review_suggestion(sug["id"], actor="user")  # 不重复采纳


def test_legacy_prediction_origin_unknown_listed_separately(tmp_path):
    """旧库预测提交者无法判明：迁移标 legacy，单列不进可信统计。"""
    import sqlite3
    db = tmp_path / "old.db"
    con = sqlite3.connect(db)
    con.executescript("""
    CREATE TABLE meta(key TEXT PRIMARY KEY, value TEXT);
    INSERT INTO meta VALUES('schema_version','8');
    CREATE TABLE prediction(id TEXT PRIMARY KEY, thesis_id TEXT, symbol TEXT,
      baseline_at TEXT, baseline_price REAL, direction TEXT, target_low REAL,
      target_high REAL, expiry TEXT, interval TEXT DEFAULT 'd',
      settlement_rule TEXT, status TEXT DEFAULT 'open', created_at TEXT);
    INSERT INTO prediction VALUES('PRED-0001',NULL,'JM0','2026-12-01',100,'long',
      NULL,NULL,'2026-12-10','d',NULL,'open','2026-12-01');
    """)
    con.commit(); con.close()
    s = ResearchStore(db, tmp_path / "research")
    try:
        assert s.schema_version() == 9
        p = s.list_predictions()[0]
        assert p["origin"] == "legacy" and p["probability"] is None
        stats = s.stats(now="2026-12-11")
        excl = {e["prediction_id"]: e for e in stats["excluded"]}
        assert excl["PRED-0001"]["category"] == "not_user_submitted"
    finally:
        s.close()


def test_version_synced_070(store):
    assert store.schema_version() == 9
    assert (ROOT / "VERSION").read_text().strip() == "1.0.0"
    assert 'version = "1.0.0"' in (ROOT / "pyproject.toml").read_text(encoding="utf-8")
    assert '__version__ = "1.0.0"' in (ROOT / "thesisfolio/__init__.py").read_text(encoding="utf-8")
    assert json.loads((ROOT / "pi/thesisfolio/package.json").read_text(encoding="utf-8"))["version"] == "1.0.0"
    assert "version: 1.0.0" in (ROOT / "CITATION.cff").read_text(encoding="utf-8")
    assert '#define MyAppVersion "1.0.0"' in (ROOT / "installer/thesisfolio.iss").read_text(encoding="utf-8-sig")
    assert "## [1.0.0]" in (ROOT / "CHANGELOG.md").read_text(encoding="utf-8")
    assert "version-1.0.0" in (ROOT / "README.md").read_text(encoding="utf-8")
    assert "Version: 1.0.0" in (ROOT / "llms.txt").read_text(encoding="utf-8")
