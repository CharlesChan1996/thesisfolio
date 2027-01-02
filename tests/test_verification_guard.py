"""0.4.3-06：保护依赖价格的旧验证功能。

无法确认合约/基准时间/完整到期区间/价格口径 -> 待核对原因，不写 outcome；
通用 record 与人工补录不能标已验证；旧记录保留、状态无法判明时单列；
缺行情/部分到期/手填结果不进可信统计。
"""
import sqlite3
import sys
from datetime import date
from pathlib import Path

import pandas as pd
import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "scripts"))

from thesisfolio import datalake  # noqa: E402
from thesisfolio.coverage_calendar import TradingCalendar  # noqa: E402
from thesisfolio.research_store import ResearchStore  # noqa: E402
import verify as verify_cli  # noqa: E402

# 2026-11-30 周一 .. 12-10 周四，工作日齐全；基准根 11-30 close=100，
# 到期根 12-10 close=110，区间最低 85（12-04）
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


def write_jm0(days=DAYS, closes=CLOSES, exchange="DCE"):
    rows = []
    for d, c in zip(days, closes):
        low = 85 if d == "2026-12-04" else c - 2
        rows.append(dict(datetime=d, open_price=c, high_price=c + 2,
                         low_price=low, close_price=c, volume=100))
    return datalake.write_bars(pd.DataFrame(rows), symbol="JM0", exchange=exchange,
                               interval="d", market="futures", source="file")


def add_pred(store, **kw):
    kw.setdefault("symbol", "JM0")
    kw.setdefault("direction", "long")
    kw.setdefault("expiry", "2026-12-10")
    kw.setdefault("baseline_at", "2026-12-01")
    kw.setdefault("interval", "d")
    return store.add_prediction(**kw)


def by_id(results):
    return {r["prediction_id"]: r for r in results}


def test_verified_settlement_with_provenance_enters_trusted_stats(store, lake):
    write_jm0()
    p = add_pred(store, baseline_price=100, target_low=105, target_high=115)
    res = by_id(verify_cli.verify_predictions(store, now="2026-12-10T15:00:00"))
    assert res[p["id"]]["status"] == "settled"
    out = store.get_outcome(p["id"])
    assert out["verification_status"] == "verified"
    assert out["price"] == 110.0 and out["direction_hit"] == 1
    assert out["change_pct"] == pytest.approx(10.0)
    assert out["max_adverse"] == pytest.approx(-15.0)
    prov = out["provenance"]
    assert prov["identity"]["symbol"] == "JM0" and prov["identity"]["exchange"] == "DCE"
    assert prov["caliber"]["price_kind"] == "close" and prov["caliber"]["adjust"] == ""
    assert prov["coverage"]["status"] == "ok"
    assert prov["baseline_price"] == 100.0 and prov["end_price"] == 110.0
    assert store.list_predictions()[0]["status"] == "settled"
    stats = store.stats()
    assert stats["settled"] == 1 and stats["verified"] == 1
    assert stats["hit_rate"] == 1.0 and stats["by_symbol"]["JM0"]["n"] == 1
    assert stats["manual_outcomes"] == 0 and stats["legacy_unknown_outcomes"] == 0
    # 幂等：再跑不重复写 verified
    verify_cli.verify_predictions(store, now="2026-12-11")
    assert len(store.list_outcomes()) == 1


def test_ambiguous_and_unknown_contract_pending_review(store, lake):
    write_jm0()
    p1 = add_pred(store, symbol="000001")   # 指数/股票同号
    p2 = add_pred(store, symbol="JM")       # 裸品种，无合约
    p3 = add_pred(store, symbol="TEST")     # 注册表外
    res = by_id(verify_cli.verify_predictions(store, now="2026-12-11"))
    for p in (p1, p2, p3):
        assert res[p["id"]]["status"] == "pending_review"
        assert res[p["id"]]["reasons"] and "合约" in res[p["id"]]["reason"]
        assert store.get_outcome(p["id"]) is None
    assert "候选" in res[p1["id"]]["reason"] or "多个含义" in res[p1["id"]]["reason"]
    assert all(p["status"] == "open" for p in store.list_predictions())
    assert store.stats()["settled"] == 0


def test_missing_baseline_time_and_bad_window_pending_review(store, lake):
    write_jm0()
    p1 = add_pred(store)
    store.conn.execute("UPDATE prediction SET baseline_at=NULL WHERE id=?", (p1["id"],))
    store.conn.commit()
    p2 = add_pred(store, baseline_at="2026-12-10", expiry="2026-12-10")
    res = by_id(verify_cli.verify_predictions(store, now="2026-12-11"))
    assert res[p1["id"]]["status"] == "pending_review"
    assert "基准时间" in res[p1["id"]]["reason"]
    assert res[p2["id"]]["status"] == "pending_review"
    assert store.get_outcome(p1["id"]) is None and store.get_outcome(p2["id"]) is None


def test_hand_baseline_price_must_match_lake_caliber(store, lake):
    write_jm0()
    # 手填基准 90 与基准时点前最后一根已可用收盘 100 不符：口径无法确认
    p = add_pred(store, baseline_price=90)
    res = by_id(verify_cli.verify_predictions(store, now="2026-12-11"))
    assert res[p["id"]]["status"] == "pending_review"
    assert "基准价" in res[p["id"]]["reason"]
    assert store.get_outcome(p["id"]) is None


def test_no_baseline_bar_before_prediction_pending_review(store, lake):
    write_jm0()
    p = add_pred(store, baseline_at="2026-11-01", baseline_price=100)
    res = by_id(verify_cli.verify_predictions(store, now="2026-12-11"))
    assert res[p["id"]]["status"] == "pending_review"
    assert "基准" in res[p["id"]]["reason"]


def test_missing_market_data_pending_review(store, lake):
    p = add_pred(store, symbol="RB2510")  # 身份可确认，但本地无行情
    res = by_id(verify_cli.verify_predictions(store, now="2026-12-11"))
    assert res[p["id"]]["status"] == "pending_review"
    assert "行情" in res[p["id"]]["reason"]
    assert store.stats()["settled"] == 0


def test_wrong_exchange_dataset_not_used(store, lake):
    write_jm0(exchange="SHFE")  # JM0 属 DCE，SHFE 的同名数据不能冒用
    p = add_pred(store)
    res = by_id(verify_cli.verify_predictions(store, now="2026-12-11"))
    assert res[p["id"]]["status"] == "pending_review"
    assert store.get_outcome(p["id"]) is None


def test_partial_expiry_data_not_settled_on_stale_bar(store, lake):
    write_jm0(days=DAYS[:5], closes=CLOSES[:5])  # 只到 12-04，到期 12-10
    p = add_pred(store)
    res = by_id(verify_cli.verify_predictions(store, now="2026-12-11"))
    assert res[p["id"]]["status"] == "pending_review"
    assert "覆盖" in res[p["id"]]["reason"] or "到期" in res[p["id"]]["reason"]
    assert store.get_outcome(p["id"]) is None


def test_middle_gap_pending_unless_calendar_proves_holiday(store, lake):
    days = [d for d in DAYS if d != "2026-12-08"]
    closes = [c for d, c in zip(DAYS, CLOSES) if d != "2026-12-08"]
    write_jm0(days=days, closes=closes)
    p = add_pred(store)
    res = by_id(verify_cli.verify_predictions(store, now="2026-12-11"))
    assert res[p["id"]]["status"] == "pending_review"  # 缺行/节假日无法判明
    cal = TradingCalendar(exchange="DCE", holidays=frozenset({date(2026, 12, 8)}),
                          calendar_known=True)
    res2 = by_id(verify_cli.verify_predictions(store, now="2026-12-11", calendar=cal))
    assert res2[p["id"]]["status"] == "settled"


def test_mixed_adjust_caliber_pending_review(store, lake):
    entry = write_jm0()
    path = lake / entry["files"][0]
    # 用 duckdb 读写（与生产 datalake 同路径），不依赖 pyarrow
    import duckdb
    con = duckdb.connect()
    df = con.execute("SELECT * FROM read_parquet(?)", [path.as_posix()]).df()
    df.loc[df.index[-1], "adj"] = "qfq"  # 批次内复权口径混杂
    con.register("mixed", df)
    con.execute("COPY mixed TO ? (FORMAT PARQUET)", [path.as_posix()])
    p = add_pred(store)
    res = by_id(verify_cli.verify_predictions(store, now="2026-12-11"))
    assert res[p["id"]]["status"] == "pending_review"
    assert "口径" in res[p["id"]]["reason"]
    assert store.get_outcome(p["id"]) is None


def test_expiry_day_close_not_known_before_close(store, lake):
    write_jm0()
    p = add_pred(store)
    for now in ("2026-12-10", "2026-12-10T14:00:00"):
        res = by_id(verify_cli.verify_predictions(store, now=now))
        assert res[p["id"]]["status"] == "pending"
        assert store.get_outcome(p["id"]) is None


def test_intraday_expiry_uses_last_bar_available_by_expiry(store, lake):
    write_jm0()
    # 到期 12-10 10:00：12-10 日线收盘当时未知，只能用 12-09 收盘 108
    p = add_pred(store, expiry="2026-12-10T10:00:00")
    res = by_id(verify_cli.verify_predictions(store, now="2026-12-11"))
    assert res[p["id"]]["status"] == "settled"
    out = store.get_outcome(p["id"])
    assert out["price"] == 108.0
    assert out["provenance"]["end_at"].startswith("2026-12-09")


def test_generic_record_cannot_mark_verified(store, lake):
    write_jm0()
    p = add_pred(store)
    out = store.record("outcome", {
        "prediction_id": p["id"], "settled_at": "2026-12-10", "price": 999,
        "change_pct": 899.0, "direction_hit": 1,
        "verification_status": "verified", "verified": True,
        "provenance": {"identity": {"symbol": "JM0"}}})
    assert out["verification_status"] == "manual"
    assert "通用 record" in out["verification_reason"]
    assert store.list_predictions()[0]["status"] == "open"  # 不关预测
    stats = store.stats()
    assert stats["settled"] == 0 and stats["hit_rate"] is None
    assert stats["manual_outcomes"] == 1
    assert [x["prediction_id"] for x in stats["pending_review"]] == [p["id"]]
    # 之后确定性验证可 supersede，手填记录保留
    verify_cli.verify_predictions(store, now="2026-12-11")
    assert store.get_outcome(p["id"])["verification_status"] == "verified"
    assert {o["verification_status"] for o in store.list_outcomes()} == {"manual", "verified"}
    stats = store.stats()
    assert stats["settled"] == 1 and stats["hit_rate"] == 1.0  # 只数可信的 1 条


def test_manual_record_outcome_default_and_verified_requires_provenance(store, lake):
    p = add_pred(store)
    with pytest.raises(ValueError):
        store.record_outcome(p["id"], settled_at="2026-12-10", price=110,
                             change_pct=10.0, direction_hit=1,
                             verification_status="verified")  # 无出处不能标已验证
    assert store.get_outcome(p["id"]) is None
    out = store.record_outcome(p["id"], settled_at="2026-12-10", price=110,
                               change_pct=10.0, direction_hit=1, note="人工补录")
    assert out["verification_status"] == "manual"
    assert store.stats()["settled"] == 0


def test_legacy_outcome_kept_listed_separately_then_reverified(store, lake):
    write_jm0()
    p = add_pred(store)
    # 模拟旧版写入：无验证状态列值，预测已被标 settled
    store.conn.execute(
        "INSERT INTO outcome(id,prediction_id,settled_at,price,change_pct,direction_hit,"
        "max_adverse,note,created_at) VALUES('OUT-9001',?,'2026-12-10',110,10,1,NULL,"
        "'旧结算','2026-12-10')", (p["id"],))
    store.conn.execute("UPDATE prediction SET status='settled' WHERE id=?", (p["id"],))
    store.conn.commit()
    stats = store.stats()
    assert stats["settled"] == 0 and stats["hit_rate"] is None
    assert stats["legacy_unknown_outcomes"] == 1
    assert [x["prediction_id"] for x in stats["pending_review"]] == [p["id"]]
    assert stats["pending_review"][0]["verification_status"] == "legacy_unknown"
    assert store.list_outcomes()[0]["verification_status"] == "legacy_unknown"
    # 守卫全过才补 verified，旧记录保留不删
    res = by_id(verify_cli.verify_predictions(store, now="2026-12-11"))
    assert res[p["id"]]["status"] == "settled"
    assert {o["verification_status"] for o in store.list_outcomes()} == {
        "legacy_unknown", "verified"}
    assert store.stats()["settled"] == 1


def test_legacy_outcome_with_partial_data_stays_pending_review(store, lake):
    write_jm0(days=DAYS[:5], closes=CLOSES[:5])
    p = add_pred(store)
    store.conn.execute(
        "INSERT INTO outcome(id,prediction_id,settled_at,price,change_pct,direction_hit,"
        "created_at) VALUES('OUT-9001',?,'2026-12-10',105,5,1,'2026-12-10')", (p["id"],))
    store.conn.execute("UPDATE prediction SET status='settled' WHERE id=?", (p["id"],))
    store.conn.commit()
    res = by_id(verify_cli.verify_predictions(store, now="2026-12-11"))
    assert res[p["id"]]["status"] == "pending_review"
    assert len(store.list_outcomes()) == 1  # 旧记录保留
    assert store.stats()["settled"] == 0


def test_dry_run_reports_without_writing(store, lake):
    write_jm0()
    p = add_pred(store)
    res = by_id(verify_cli.verify_predictions(store, now="2026-12-11", dry_run=True))
    assert res[p["id"]]["status"] == "would_settle"
    assert res[p["id"]]["provenance"]["identity"]["symbol"] == "JM0"
    assert store.get_outcome(p["id"]) is None


def test_minute_interval_without_session_calendar_pending_review(store, lake):
    rows = [dict(datetime=f"2026-12-10 09:{m:02d}", open_price=100 + m,
                 high_price=102 + m, low_price=99 + m, close_price=101 + m, volume=10)
            for m in (30, 31, 32)]
    datalake.write_bars(pd.DataFrame(rows), symbol="JM0", exchange="DCE",
                        interval="1m", market="futures", source="file")
    p = add_pred(store, interval="1m", baseline_at="2026-12-10T09:30:00",
                 expiry="2026-12-10T09:33:00")
    res = by_id(verify_cli.verify_predictions(store, now="2026-12-11"))
    assert res[p["id"]]["status"] == "pending_review"
    assert store.get_outcome(p["id"]) is None


def test_schema_v2_outcome_migrates_to_v3_legacy_unknown(tmp_path):
    db = tmp_path / "old.db"
    con = sqlite3.connect(db)
    con.executescript("""
    CREATE TABLE meta(key TEXT PRIMARY KEY, value TEXT);
    INSERT INTO meta VALUES('schema_version','2');
    CREATE TABLE prediction(id TEXT PRIMARY KEY, thesis_id TEXT, symbol TEXT, baseline_at TEXT,
      baseline_price REAL, direction TEXT, target_low REAL, target_high REAL, expiry TEXT,
      interval TEXT DEFAULT 'd', settlement_rule TEXT, status TEXT DEFAULT 'open', created_at TEXT);
    CREATE TABLE outcome(id TEXT PRIMARY KEY, prediction_id TEXT, settled_at TEXT, price REAL,
      change_pct REAL, direction_hit INTEGER, max_adverse REAL, note TEXT, created_at TEXT);
    INSERT INTO prediction VALUES('PRED-0001',NULL,'JM0','2026-12-01',100,'long',NULL,NULL,
      '2026-12-10','d',NULL,'settled','2026-12-01');
    INSERT INTO outcome VALUES('OUT-0001','PRED-0001','2026-12-10',110,10,1,NULL,'旧','2026-12-10');
    """)
    con.commit(); con.close()
    s = ResearchStore(db, tmp_path / "research")
    try:
        assert s.schema_version() == 9
        out = s.get_outcome("PRED-0001")
        assert out["price"] == 110  # 旧记录保留
        assert out["verification_status"] == "legacy_unknown"
        assert s.stats()["settled"] == 0
        assert s.stats()["legacy_unknown_outcomes"] == 1
    finally:
        s.close()


def test_weekend_expiry_settles_on_last_trading_day(store, lake):
    write_jm0()  # 末根周四 12-10；到期周日 12-13 应按周五... 无周五根则待核对
    p = add_pred(store, expiry="2026-12-13")
    res = by_id(verify_cli.verify_predictions(store, now="2026-12-14"))
    # 12-11 周五缺根且日历未知：不能判完整
    assert res[p["id"]]["status"] == "pending_review"
    p2 = add_pred(store, expiry="2026-12-06")  # 周日到期，末交易日周五 12-04 有根
    res2 = by_id(verify_cli.verify_predictions(store, now="2026-12-07"))
    assert res2[p2["id"]]["status"] == "settled"
    assert store.get_outcome(p2["id"])["price"] == 105.0
