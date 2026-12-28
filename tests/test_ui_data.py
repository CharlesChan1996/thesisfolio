import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "scripts"))

from thesisfolio import datalake  # noqa: E402
from thesisfolio.research_store import ResearchStore  # noqa: E402
import ui_data  # noqa: E402


@pytest.fixture()
def env(tmp_path, monkeypatch):
    bars = tmp_path / "bars"
    monkeypatch.setattr(datalake, "BARS_DIR", bars)
    monkeypatch.setattr(datalake, "OVERVIEW_FILE", bars / "_overview.json")
    monkeypatch.setattr(datalake, "DATA_DIR", tmp_path)
    store = ResearchStore(tmp_path / "research.db", tmp_path / "research")
    (tmp_path / "watchlist.json").write_text(json.dumps([{"code": "RB0"}, {"code": "600519"}]), encoding="utf-8")
    fake_quotes = {
        "RB0": dict(code="RB0", name="螺纹钢", price=3188.0, change_pct=-0.8, source="lake", time="2026-12-23 15:00"),
        "600519": dict(code="600519", name="贵州茅台", price=1612.0, change_pct=1.2, source="lake", time="2026-12-23 15:00"),
        "JM": dict(code="JM", name="焦煤", price=1729.0, change_pct=6.1, source="lake", time="2026-12-23 15:00"),
    }
    monkeypatch.setattr(ui_data.cat, "quotes", lambda codes: [fake_quotes[c] for c in codes if c in fake_quotes])
    df = __import__("pandas").DataFrame([
        dict(datetime="2026-12-18", open_price=3100, high_price=3150, low_price=3080, close_price=3120, volume=100),
        dict(datetime="2026-12-22", open_price=3120, high_price=3200, low_price=3100, close_price=3188, volume=120),
    ])
    datalake.write_bars(df, symbol="RB0", exchange="SHFE", interval="d", market="futures", source="file")
    yield store, tmp_path
    store.close()


def test_today_watchlist_kline_and_detail(env):
    store, tmp_path = env
    t = store.create_thesis("焦煤底部反转", falsify_if="跌破 3000", symbol="JM", topic="焦煤",
                            confidence=60, next_review_at="2026-12-20")
    store.add_evidence(t["id"], "oppose", "需求弱", excerpt="焦化厂开工低")
    p = store.add_prediction(t["id"], symbol="JM", direction="long", expiry="2026-12-20",
                             baseline_at="2026-12-01", baseline_price=100)
    store.record_outcome(p["id"], settled_at="2026-12-20", price=110, change_pct=10.0,
                         direction_hit=1, max_adverse=-5.0, note="test")
    store.add_prediction(t["id"], symbol="JM", direction="short", expiry="2026-12-20",
                         baseline_at="2026-12-01", baseline_price=100)
    store.record("observation", {"title": "蒙古口岸", "content": "焦煤供应", "kind": "news", "source": "s",
                                 "event_title": "蒙古口岸"})

    today = ui_data.get_today(store)
    assert {r["symbol"] for r in today["market"]} >= {"RB0", "600519", "JM"}
    assert today["market"][0]["spark"] if today["market"] else True
    # 人工补录 outcome 不关预测（0.4.3-06）：两条到期预测都仍待验证
    assert len(today["due_theses"]) == 1 and len(today["due_predictions"]) == 2
    assert any(c["kind"] == "thesis" for c in today["recent_timeline"])
    assert any(c["kind"] == "review" for c in today["recent_timeline"])
    wl = ui_data.get_watchlist(store)
    assert [r["symbol"] for r in wl["watchlist"]] == ["RB0", "600519"]
    k = ui_data.get_kline("RB0", "d", 10)
    assert len(k["bars"]) == 2 and k["bars"][-1]["close"] == 3188.0
    assert ui_data.get_kline("NOPE", "d")["bars"] == []
    detail = ui_data.get_detail(store, "thesis", t["id"])
    assert detail["detail"]["id"] == t["id"] and detail["detail"]["evidence"]
    out = ui_data.get_detail(store, "outcome", p["id"])
    assert out["detail"]["outcome"]["direction_hit"] == 1


def test_research_notes_news_review_data(env):
    store, tmp_path = env
    t = store.create_thesis("焦煤底部反转", falsify_if="跌破 3000", symbol="JM", topic="焦煤")
    store.record("observation", {"title": "焦煤新闻", "content": "焦煤内容", "kind": "news", "source": "src"})
    store.record("observation", {"title": "交易笔记1", "content": "今天想法", "kind": "note"})
    store.record("decision", {"thesis_id": t["id"], "role": "note", "choice": "wait", "reason": "观察"})
    store.record("opportunity", {"title": "焦煤观察", "symbol": "JM"})

    research = ui_data.get_research(store)
    assert research["theses"][0]["id"] == t["id"]
    notes = ui_data.get_notes(store)
    kinds = {x["kind"] for x in notes["items"]}
    assert {"note", "decision", "opportunity"} <= kinds
    news = ui_data.get_news(store)
    assert any(n["title"] == "焦煤新闻" for n in news["news"])
    assert all(n["kind"] != "note" for n in news["news"])
    assert ui_data.get_news(store, query="焦煤")["news"]
    review = ui_data.get_review(store)
    assert review["stats"]["total_predictions"] == 0
    data = ui_data.get_data()
    assert len(data["datasets"]) == 1 and data["datasets"][0]["symbol"] == "RB0"
