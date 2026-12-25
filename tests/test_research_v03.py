import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "scripts"))

from thesisfolio.research_store import ResearchStore  # noqa: E402
import research as research_cli  # noqa: E402


@pytest.fixture()
def store(tmp_path):
    s = ResearchStore(tmp_path / "research.db", tmp_path / "research")
    yield s
    s.close()


def test_record_all_kinds_and_monitor(store):
    obs = store.record("observation", {
        "title": "蒙古口岸延长通关", "content": "焦煤供应预期增加", "kind": "news",
        "source": "src", "url": "https://example.com/a", "event_title": "蒙古口岸",
        "published_at": "2026-12-20 10:00:00"})
    assert obs["observation"]["kind"] == "news"
    th = store.record("thesis", {
        "title": "焦煤底部反转", "falsify_if": "日线跌破 3000", "symbol": "JM", "topic": "焦煤",
        "confidence": 60, "next_review_at": "2026-12-31"})
    tid = th["id"]
    ev = store.record("evidence", {
        "thesis_id": tid, "stance": "oppose", "title": "焦化厂未恢复采购", "excerpt": "需求弱"})
    assert ev["thesis_id"] == tid
    pred = store.record("prediction", {
        "thesis_id": tid, "symbol": "JM", "direction": "long", "expiry": "2026-12-31",
        "baseline_price": 3000, "target_low": 3200})
    assert pred["id"].startswith("PRED-")
    dec = store.record("decision", {"thesis_id": tid, "role": "free_role", "choice": "wait", "reason": "观察"})
    assert dec["id"].startswith("DEC-")
    run = store.record("run", {
        "name": "底背离实验", "thesis_id": tid, "spec": {"rule": "free"},
        "result": {"returns": [0.01, 0.02, -0.005]}})
    assert run["id"].startswith("RUN-") and run["spec"]["rule"] == "free"
    link = store.record("link", {
        "from_type": "event", "from_id": "EV-0001", "to_type": "thesis", "to_id": tid,
        "relation": "may_affect"})
    assert link["relation"] == "may_affect"
    mon = store.record("monitor", {
        "name": "焦煤跟踪", "symbols": ["JM"], "keywords": ["蒙古口岸"], "thresholds": {"price_below": 3000}})
    assert mon["id"].startswith("MON-")
    assert mon["kind"] == "monitor"
    assert store.list_monitors()[0]["payload"]["symbols"] == ["JM"]


def test_record_invalid_payload_and_kind(store):
    with pytest.raises(ValueError):
        store.record("thesis", {"title": "缺可证伪条件"})
    with pytest.raises(ValueError):
        store.record("thesis_revise", {"id": "TH-0001", "confidence": 10})  # 缺 reason
    with pytest.raises(ValueError):
        store.record("unknown_kind", {})
    with pytest.raises(ValueError):
        store.record("monitor", {})


def test_query_equivalent_to_search_and_context(store):
    store.record("observation", {"title": "焦煤供应消息", "content": "蒙古口岸", "kind": "news", "source": "s"})
    t = store.record("thesis", {"title": "焦煤底部反转", "falsify_if": "跌破 3000", "symbol": "JM", "topic": "焦煤"})
    store.record("evidence", {"thesis_id": t["id"], "stance": "oppose", "title": "焦煤需求弱"})
    store.record("run", {"name": "焦煤实验", "goal": "焦煤底部", "thesis_id": t["id"]})

    old = store.search("焦煤")
    q = store.query("焦煤")
    assert q["mode"] == "search"
    assert {(r["kind"], r["id"]) for r in q["results"]} == {(r["kind"], r["id"]) for r in old}
    assert any(r["kind"] == "run" for r in q["results"])

    brief = store.query("焦煤还能做多吗", brief=True)
    ctx = store.build_context("焦煤还能做多吗")
    assert brief["mode"] == "brief"
    assert {x["id"] for x in brief["theses"]} == {x["id"] for x in ctx["theses"]}
    assert brief["decisions"] == ctx["decisions"]


def test_query_filters_status_and_time(store):
    t = store.record("thesis", {"title": "焦煤底部", "falsify_if": "跌破 3000", "status": "active"})
    store.record("observation", {"title": "蒙古口岸消息", "content": "x", "kind": "news",
                                 "published_at": "2026-12-20 10:00:00"})
    store.record("observation", {"title": "蒙古口岸最新", "content": "y", "kind": "news",
                                 "published_at": "2026-12-22 10:00:00"})
    q = store.query("蒙古", start="2026-12-21")
    assert [r["title"] for r in q["results"]] == ["蒙古口岸最新"]
    assert store.query("焦煤", status="active")["count"] == 1
    assert store.query("焦煤", status="miss")["count"] == 0


def test_cli_record_and_query(tmp_path, capsys):
    db, rdir = tmp_path / "research.db", tmp_path / "research"
    base = ["--db", str(db), "--research-dir", str(rdir)]
    assert research_cli.main(base + ["record", "--kind", "thesis", "--payload",
                                     '{"title":"焦煤底部","falsify_if":"跌破3000","symbol":"JM","topic":"焦煤"}']) == 0
    assert research_cli.main(base + ["record", "--kind", "monitor", "--payload",
                                     '{"name":"焦煤跟踪","symbols":["JM"]}']) == 0
    assert research_cli.main(base + ["query", "焦煤", "--brief"]) == 0
    assert research_cli.main(base + ["query", "焦煤", "--kind", "thesis"]) == 0
    # 旧命令仍兼容
    assert research_cli.main(base + ["search", "焦煤"]) == 0
    assert research_cli.main(base + ["context", "--question", "焦煤还能做多吗"]) == 0
    out = capsys.readouterr().out
    assert "mode" in out and "焦煤底部" in out
