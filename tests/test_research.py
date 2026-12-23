import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "scripts"))

from thesisfolio.research_store import ResearchStore, normalize_dt  # noqa: E402
import research as research_cli  # noqa: E402


@pytest.fixture()
def store(tmp_path):
    s = ResearchStore(tmp_path / "research.db", tmp_path / "research")
    yield s
    s.close()


def test_schema_version_and_time_normalization(store):
    assert store.schema_version() == 1
    assert normalize_dt("2026-12-22") == "2026-12-22T00:00:00+08:00"
    assert normalize_dt("2026-12-22T15:00:00") == "2026-12-22T15:00:00+08:00"


def test_observation_classification_and_search(store):
    r = store.ingest_observation(
        title="厄尔尼诺导致东南亚干旱",
        content="NOAA ONI 指数上升，棕榈油和白糖可能减产",
        kind="auto", source="news-a", url="https://example.com/1",
        published_at="2026-12-20 08:00:00")
    assert r["deduped"] is False
    obs = r["observation"]
    assert obs["kind"] == "weather"
    assert obs["published_at"] == "2026-12-20T08:00:00+08:00"
    # 2 字中文检索（FTS 兜底 LIKE）与 4 字检索
    hit2 = store.search("焦煤")
    assert hit2 == []
    hit_short = store.search("白糖")
    assert any(x["id"] == obs["id"] and x["kind"] == "observation" for x in hit_short)
    hit_long = store.search("厄尔尼诺")
    assert any(x["id"] == obs["id"] for x in hit_long)
    # 同来源同链接同内容去重
    r2 = store.ingest_observation(
        title="厄尔尼诺导致东南亚干旱",
        content="NOAA ONI 指数上升，棕榈油和白糖可能减产",
        kind="auto", source="news-a", url="https://example.com/1")
    assert r2["deduped"] is True
    assert len(store._rows("SELECT * FROM observation")) == 1


def test_event_merges_reprints_and_status_history(store):
    titles = ["蒙古煤矿事故", "蒙古煤矿事故：财联社转载", "蒙古煤矿事故：金十转载",
              "Mysteel 补充蒙古煤矿事故产能", "矿方公告蒙古煤矿事故", "监管确认蒙古煤矿事故停产",
              "矿方宣布蒙古煤矿事故提前复产"]
    obs_ids = []
    for i, t in enumerate(titles):
        r = store.ingest_observation(
            title=t, content=f"转载内容 {i}", kind="news", source=f"source-{i}",
            url=f"https://example.com/{i}", event_title="蒙古煤矿事故")
        obs_ids.append(r["observation"]["id"])
    events = store.list_events()
    assert len(events) == 1
    eid = events[0]["id"]
    assert len(store._rows("SELECT * FROM event_observation WHERE event_id=?", (eid,))) == 7
    store.update_event(eid, "confirmed", summary="官方确认停产", reason="矿方公告", source_observation_id=obs_ids[4])
    store.update_event(eid, "implementing", summary="下月试点", reason="监管公告", source_observation_id=obs_ids[5])
    ev = store.get_event(eid)
    assert ev["status"] == "implementing"
    assert [h["status"] for h in ev["history"]] == ["reported", "confirmed", "implementing"]
    assert len(ev["observations"]) == 7


def test_thesis_versioning_evidence_prediction_and_context(store):
    t = store.create_thesis(
        "焦煤底部反转假说", falsify_if="日线收盘跌破 3000", symbol="JM", topic="焦煤",
        direction="long", confidence=60, next_review_at="2026-12-31")
    tid = t["id"]
    assert tid == "TH-0001"
    # 证据快照 + 反证
    e1 = store.add_evidence(tid, "support", "轻量组多头减少", url="https://example.com/s1",
                            excerpt="多头人数下降 25%", content="完整原文：轻量组多头人数从 1200 降至 900。",
                            published_at="2026-12-22 10:00:00")
    assert e1["raw_path"].startswith("raw/")
    assert (store.research_dir / e1["raw_path"]).exists()
    store.add_evidence(tid, "oppose", "焦化厂尚未恢复采购", url="https://example.com/o1",
                       excerpt="需求端仍弱")
    store.add_prediction(tid, symbol="JM", direction="long", expiry="2026-12-31",
                         target_low=3200, target_high=3300, baseline_price=3000,
                         settlement_rule="到期日收盘价")
    # 修订：追加版本
    t2 = store.revise_thesis(tid, reason="新证据出现，降低置信度", confidence=55)
    assert t2["current_version"] == 2
    full = store.get_thesis(tid)
    assert [v["version"] for v in full["versions"]] == [1, 2]
    assert full["versions"][0]["confidence"] == 60
    assert full["versions"][1]["confidence"] == 55
    # Context Builder v1：第二次相关提问能召回旧观点/证据/冲突
    ctx = store.build_context("焦煤现在还能做多吗")
    assert any(x["id"] == tid for x in ctx["theses"])
    assert any(x["id"] == e1["id"] for x in ctx["evidence"])
    assert any(x["stance"] == "oppose" for x in ctx["conflicts"])
    # 到期
    due = store.due("2026-12-31")
    assert any(x["id"] == tid for x in due["theses"])
    assert len(due["predictions"]) == 1
    # Markdown 单向导出
    paths = store.export_markdown(tid)
    assert Path(paths[0]).exists()
    assert "焦煤底部反转假说" in Path(paths[0]).read_text(encoding="utf-8")


def test_ingest_session_requires_confirm_and_applies_candidates(store):
    t = store.create_thesis("焦煤底部反转假说", falsify_if="跌破 3000", symbol="JM", topic="焦煤",
                            confidence=60)
    cand = {"thesis_revise": [{"id": t["id"], "confidence": 72, "reason": "会话沉淀：确认新证据"}],
            "observation": [{"kind": "note", "title": "会话要点", "content": "记录了新的观察"}]}
    preview = store.ingest_session("S-100", "会话摘要文本", candidates=cand, confirm=False)
    assert preview["needs_confirmation"] is True
    assert store.get_thesis(t["id"])["current_version"] == 1
    applied = store.ingest_session("S-100", "会话摘要文本", candidates=cand, confirm=True)
    assert applied["ok"] is True and applied["needs_confirmation"] is False
    assert store.get_thesis(t["id"])["current_version"] == 2
    assert len(store._rows("SELECT * FROM observation")) == 1
    note = store._one("SELECT * FROM session_note WHERE session_id='S-100'")
    assert note and "会话摘要文本" in note["summary"]


def test_cli_end_to_end(tmp_path):
    db = tmp_path / "research.db"
    rdir = tmp_path / "research"
    base = ["--db", str(db), "--research-dir", str(rdir)]
    assert research_cli.main(base + [
        "thesis_create", "--title", "测试假说", "--falsify-if", "跌破 100",
        "--symbol", "RB", "--topic", "螺纹钢", "--confidence", "50"]) == 0
    assert research_cli.main(base + [
        "ingest", "--kind", "news", "--title", "螺纹钢库存下降", "--content", "库存数据下降",
        "--source", "src", "--url", "https://example.com/rb", "--event-title", "螺纹钢库存变化"]) == 0
    assert research_cli.main(base + ["search", "螺纹钢"]) == 0
    assert research_cli.main(base + ["context", "--question", "螺纹钢还能做多吗"]) == 0
    assert research_cli.main(base + ["due", "--now", "2030-01-01"]) == 0
    assert db.exists()
    snap = tmp_path / "backup.db"
    assert research_cli.main(base + ["backup", "--out", str(snap)]) == 0
    assert snap.exists()


def test_cli_import_markdown_and_csv(tmp_path):
    db = tmp_path / "research.db"
    rdir = tmp_path / "research"
    base = ["--db", str(db), "--research-dir", str(rdir)]
    notes = tmp_path / "notes"
    notes.mkdir()
    (notes / "macro_note.md").write_text("美联储降息预期升温，关注美元与黄金。", encoding="utf-8")
    csv_path = tmp_path / "news.csv"
    csv_path.write_text("title,content,kind,source,url,event_title\n"
                        "蒙古煤矿事故,当地媒体报道,news,src,https://example.com/a,蒙古煤矿事故\n", encoding="utf-8")
    assert research_cli.main(base + ["import", "--path", str(notes), "--kind", "note"]) == 0
    assert research_cli.main(base + ["import", "--path", str(csv_path)]) == 0
    s = ResearchStore(db, rdir)
    try:
        obs = s._rows("SELECT * FROM observation ORDER BY id")
        assert len(obs) == 2
        assert any(o["kind"] == "macro" or o["title"] == "macro_note" for o in obs)
        assert any(o["event_title"] if False else o["title"] == "蒙古煤矿事故" for o in obs)
        assert len(s.list_events()) == 1
    finally:
        s.close()


def test_context_matches_thesis_topic_even_when_title_differs(store):
    t = store.create_thesis("打包测试假说", falsify_if="跌破 100", symbol="RB", topic="螺纹钢", confidence=50)
    ctx = store.build_context("螺纹钢还能做多吗")
    assert any(x["id"] == t["id"] for x in ctx["theses"])
