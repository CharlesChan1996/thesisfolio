"""v0.4.8 研究记录：冻结引用 / 按问题组织 / 保存判断 / 隔离会话（离线）。"""
from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from thesisfolio.research_record import LAYERS, ResearchRecords, render_block  # noqa: E402
from thesisfolio.research_store import ResearchStore  # noqa: E402


@pytest.fixture()
def store(tmp_path):
    s = ResearchStore(tmp_path / "research.db", tmp_path / "research")
    yield s
    s.close()


@pytest.fixture()
def rec(store):
    return ResearchRecords(store)


def _seed_news_chart(store):
    obs = store.ingest_observation(
        title="大豆到港周报", content="本周到港 180 万吨，实到数据下周公布。",
        kind="fundamental", source="机构周报", url="https://example.invalid/weekly",
        published_at="2027-01-02T16:30:00+08:00",
        metadata={"raw_path": "raw/weekly.md"})["observation"]
    return obs


NEWS_CIT = lambda obs: {  # noqa: E731
    "kind": "story", "id": obs["id"], "title": "大豆到港周报", "source": "机构周报",
    "published_at": "2027-01-02T16:30:00+08:00", "first_seen_at": "2027-01-02T16:31:00+08:00",
    "url": "https://example.invalid/weekly", "content": "本周到港 180 万吨，实到数据下周公布。",
    "source_version": "v1"}
CHART_CIT = {
    "kind": "chart", "id": "chart:M:d", "symbol": "M", "interval": "d",
    "title": "豆粕主连 · 日线", "source": "本地数据湖",
    "visible_range": "2026-12-28 ~ 2027-01-02", "data_version": 7,
    "published_at": "2027-01-02 收盘", "unit": "元/吨", "adjust": "",
    "content": "最新：2027-01-02 收盘 3120；区间高/低：3150 / 3050",
    "snapshot": {"close": 3120, "date": "2027-01-02"}}


# ---- 0.4.8-02 冻结引用 ----
def test_freeze_question_snapshots_citations(store, rec):
    obs = _seed_news_chart(store)
    q = rec.freeze_question("这份周报能否解释收盘前的上涨",
                            citations=[NEWS_CIT(obs), dict(CHART_CIT)],
                            session_ref="sess-1", symbol="M", topic="豆粕")
    assert q["id"].startswith("Q-") and q["status"] == "pending"
    assert len(q["citations"]) == 2
    news, chart = q["citations"]
    assert news["source_id"] == obs["id"] and news["source_version"] == "v1"
    assert news["visible_at"].startswith("2027-01-02T16:30")
    assert news["snapshot_text"] and "180 万吨" in news["snapshot_text"]
    assert news["content_hash"] and news["evidence_status"] == "ok"
    assert chart["symbol"] == "M" and chart["data_range"]["visible_range"].endswith("2027-01-02")
    assert chart["source_version"] == "7"
    # 快照落盘，可在原件失效后展示
    assert news["snapshot_path"] and (store.research_dir / news["snapshot_path"]).exists()


def test_timing_check_report_after_close(store, rec):
    obs = _seed_news_chart(store)
    q = rec.freeze_question("这份周报能否解释收盘前的上涨",
                            citations=[NEWS_CIT(obs), dict(CHART_CIT)], symbol="M")
    t = rec.timing_check(q["id"])
    # 周报 16:30 发布、行情 01-02 收盘：发布在收盘后，不能解释收盘前上涨
    assert t["checks"] and t["checks"][0]["published_after_close"] is True
    assert "收盘后" in t["summary"]


def test_same_name_versions_and_missing_evidence(rec):
    q = rec.freeze_question("换附件后不能沿用旧结论", citations=[
        {"kind": "attachment", "id": "attachment:周报.csv", "title": "周报.csv",
         "content": "到港,180", "source_version": "a"},
        {"kind": "attachment", "id": "attachment:周报.csv", "title": "周报.csv",
         "content": "到港,200", "source_version": "b"},
        {"kind": "url", "id": "url:https://x.invalid", "title": "网址 x",
         "url": "https://x.invalid", "content": ""},
    ])
    cits = q["citations"]
    assert len({c["id"] for c in cits}) == 3
    assert [c["source_version"] for c in cits[:2]] == ["a", "b"]
    assert cits[0]["content_hash"] != cits[1]["content_hash"]
    assert cits[2]["evidence_status"] == "missing" and "缺少证据" in cits[2]["evidence_label"]


def test_original_missing_falls_back_to_snapshot(store, rec):
    obs = _seed_news_chart(store)
    q = rec.freeze_question("原件失效后看快照", citations=[NEWS_CIT(obs)])
    store.conn.execute("DELETE FROM observation WHERE id=?", (obs["id"],))
    store.conn.commit()
    opened = rec.open_record(q["id"])
    cit = opened["citations"][0]
    assert cit["original_missing"] is True and cit["display"] == "snapshot"
    assert "180 万吨" in cit["display_text"]


# ---- 0.4.8-01/03 完成状态与按问题组织 ----
def test_failed_cancelled_empty_create_no_conclusion(rec):
    for status, answer in (("failed", ""), ("cancelled", "半截回答"), ("completed", "  ")):
        q = rec.freeze_question(f"问题-{status}", citations=[dict(CHART_CIT)])
        out = rec.complete_question(q["id"], answer=answer, status=status, model="m1")
        assert out["status"] in ("failed", "cancelled", "empty")
        assert out["conclusion"] is None
        # 输入与证据保留，可重试
        assert out["question"].startswith("问题-") and len(out["citations"]) == 1


def test_completed_answer_is_model_authored(rec):
    q = rec.freeze_question("周报能否解释上涨", citations=[dict(CHART_CIT)])
    out = rec.complete_question(q["id"], answer="发布时间在收盘后，不能解释。", model="m1")
    assert out["status"] == "completed"
    assert out["conclusion"]["author"] == "model"
    assert out["conclusion"]["author_label"] == "模型推断"
    assert "不能解释" in out["conclusion"]["text"]


def test_save_judgment_without_form_and_versions(store, rec):
    obs = _seed_news_chart(store)
    q = rec.freeze_question("这份周报能否解释收盘前的上涨",
                            citations=[NEWS_CIT(obs), dict(CHART_CIT)], symbol="M", topic="豆粕")
    rec.complete_question(q["id"], answer="不能，发布在收盘后。")
    j1 = rec.save_judgment("等实到数据再判断", question_id=q["id"])
    assert j1["author"] == "user" and j1["author_label"] == "用户原话" and j1["version"] == 1
    j2 = rec.save_judgment("实到低于预期再看多", question_id=q["id"])
    assert j2["version"] == 2
    opened = rec.open_record(q["id"])
    assert [j["text"] for j in opened["judgments"]] == ["等实到数据再判断", "实到低于预期再看多"]
    # 判断走现有 decision + link，不另起真源
    assert store.list_decisions() and store.list_links(from_type="question", from_id=q["id"])
    # 原始事实署名与用户/模型分开
    assert opened["citations"][0]["author_label"] == "原始事实"


def test_save_judgment_standalone_creates_question(rec):
    j = rec.save_judgment("记下这句话：库存先看港口", symbol="M", topic="豆粕")
    assert j["question_id"].startswith("Q-")
    found = rec.search_records(keyword="港口")
    assert found and found[0]["id"] == j["question_id"]


def test_search_by_keyword_symbol_topic_date_and_last_opened(rec):
    q1 = rec.freeze_question("豆粕周报问题", citations=[dict(CHART_CIT)], symbol="M", topic="豆粕")
    rec.freeze_question("焦煤库存问题", citations=[], symbol="JM", topic="焦煤")
    rec.open_record(q1["id"])
    by_kw = rec.search_records(keyword="周报")
    assert [r["id"] for r in by_kw] == [q1["id"]] and by_kw[0]["last_opened_at"]
    assert by_kw[0]["materials"] and by_kw[0]["materials"][0]["title"]
    assert [r["symbol"] for r in rec.search_records(symbol="JM")] == ["JM"]
    assert [r["topic"] for r in rec.search_records(topic="豆粕")] == ["豆粕"]
    assert rec.search_records(start="2999-01-01") == []
    assert len(rec.search_records(start="2000-01-01", end="2999-01-01")) == 2


def test_link_existing_thesis_event_note(store, rec):
    th = store.create_thesis("豆粕偏强", falsify_if="跌破 3000", symbol="M", topic="豆粕")
    obs = _seed_news_chart(store)
    q = rec.freeze_question("关联已有材料", citations=[NEWS_CIT(obs)], symbol="M")
    rec.link_material(q["id"], "thesis", th["id"], "about")
    opened = rec.open_record(q["id"])
    assert any(l["to_type"] == "thesis" and l["to_id"] == th["id"] for l in opened["links"])
    with pytest.raises(ValueError):
        rec.link_material(q["id"], "thesis", "TH-9999", "about")


def test_export_record_markdown_readable_without_model(store, rec):
    obs = _seed_news_chart(store)
    q = rec.freeze_question("这份周报能否解释收盘前的上涨",
                            citations=[NEWS_CIT(obs), dict(CHART_CIT)], symbol="M")
    rec.complete_question(q["id"], answer="不能。")
    rec.save_judgment("等实到数据再判断", question_id=q["id"])
    out = rec.export_record(q["id"])
    md = out["markdown"]
    for needle in ("这份周报能否解释", "等实到数据再判断", "用户原话", "模型推断",
                   "原始事实", "大豆到港周报", "2026-12-28 ~ 2027-01-02"):
        assert needle in md
    assert Path(out["path"]).exists()


def test_unknown_block_renders_readable_with_source_and_export():
    out = render_block({"type": "hologram", "text": "三维图", "source": "周报"})
    assert out["type"] == "text" and "三维图" in out["text"]
    assert out["source"] == "周报" and out["exportable"] is True
    assert render_block({"type": "text", "text": "正文"})["text"] == "正文"


# ---- 0.4.8-05 隔离会话与长期记忆 ----
def test_layers_and_clear_conversation_keeps_saved(store, rec):
    assert set(LAYERS) == {"draft", "conversation", "saved_record", "model_summary"}
    store.ingest_session("sess-1", "模型摘要：聊过豆粕", confirm=True)
    q = rec.freeze_question("豆粕问题", citations=[dict(CHART_CIT)],
                            session_ref="sess-1", symbol="M")
    rec.save_judgment("等实到数据再判断", question_id=q["id"])
    out = rec.clear_conversation("sess-1")
    assert out["cleared_summaries"] == 1 and out["preserved_questions"] >= 1
    opened = rec.open_record(q["id"])  # 已保存证据不级联删除
    assert opened["judgments"][0]["text"] == "等实到数据再判断"
    assert opened["citations"]


def test_recall_new_session_only_saved_and_no_private_or_other_drafts(rec):
    q1 = rec.freeze_question("豆粕周报问题", citations=[
        dict(CHART_CIT),
        {"kind": "attachment", "id": "attachment:私密.csv", "title": "私密.csv",
         "content": "私密持仓 123", "private": True}], symbol="M", topic="豆粕")
    rec.save_judgment("等实到数据再判断", question_id=q1["id"])
    rec.freeze_question("焦煤草稿问题", citations=[
        {"kind": "attachment", "id": "attachment:焦煤.csv", "title": "焦煤.csv",
         "content": "焦煤私密", "private": True}], symbol="JM")
    hits = rec.recall(keyword="豆粕")
    assert [h["id"] for h in hits] == [q1["id"]]
    blob = json.dumps(hits, ensure_ascii=False)
    assert "私密持仓" not in blob and "焦煤" not in blob
    assert "等实到数据再判断" in blob
    # 明确选中私有附件才带入
    priv = [c for c in rec.open_record(q1["id"])["citations"] if c["private"]][0]
    hits2 = rec.recall(keyword="豆粕", selected_citation_ids=[priv["id"]])
    assert "私密持仓" in json.dumps(hits2, ensure_ascii=False)


def test_record_and_query_primitives_include_questions(store, rec):
    out = store.record("judgment", {"text": "等实到数据再判断", "symbol": "M", "topic": "豆粕"})
    assert out["author"] == "user"
    res = store.query("实到数据", kinds=["question"])
    assert res["results"] and res["results"][0]["kind"] == "question"
    ctx = store.build_context("豆粕实到数据", symbol="M")
    assert ctx["questions"] and "继承" not in ctx["guidance"]


def test_schema_migrates_to_v4(tmp_path):
    s = ResearchStore(tmp_path / "r.db", tmp_path / "research")
    assert s.schema_version() == 9
    s.close()


# ---- CLI / workbench 接口 ----
def test_research_cli_question_judgment_records(tmp_path):
    env = {"THESISFOLIO_DATA_DIR": str(tmp_path / "data"),
           "THESISFOLIO_RESEARCH_DIR": str(tmp_path / "research")}
    import os
    full_env = {**os.environ, **env, "PYTHONUTF8": "1"}

    def run(*args):
        p = subprocess.run([sys.executable, "-X", "utf8", "scripts/research.py", *args],
                           cwd=ROOT, env=full_env, capture_output=True, text=True, timeout=60)
        assert p.returncode == 0, p.stdout + p.stderr
        return json.loads(p.stdout)

    q = run("question_freeze", "--question", "这份周报能否解释收盘前的上涨",
            "--symbol", "M", "--topic", "豆粕",
            "--citations-json", json.dumps([CHART_CIT], ensure_ascii=False))
    qid = q["question"]["id"]
    run("question_complete", "--id", qid, "--answer", "不能，发布在收盘后。")
    j = run("judgment_save", "--text", "等实到数据再判断", "--question-id", qid)
    assert j["judgment"]["version"] == 1
    rows = run("records_search", "--keyword", "周报", "--symbol", "M")
    assert rows["records"][0]["id"] == qid
    opened = run("record_open", "--id", qid)
    assert opened["record"]["judgments"][0]["text"] == "等实到数据再判断"
    exp = run("record_export", "--id", qid)
    assert "等实到数据再判断" in exp["markdown"]


def test_workbench_research_op_and_workspace_records(tmp_path, monkeypatch):
    monkeypatch.setenv("THESISFOLIO_DATA_DIR", str(tmp_path / "data"))
    monkeypatch.setenv("THESISFOLIO_RESEARCH_DIR", str(tmp_path / "research"))
    sys.path.insert(0, str(ROOT / "scripts"))
    import workbench_data as wd

    out = wd.research_op({"action": "freeze", "question": "这份周报能否解释收盘前的上涨",
                          "symbol": "M", "topic": "豆粕", "citations": [dict(CHART_CIT)]})
    qid = out["question"]["id"]
    wd.research_op({"action": "complete", "id": qid, "answer": "不能。"})
    wd.research_op({"action": "save_judgment", "id": qid, "text": "等实到数据再判断"})
    rows = wd.research_op({"action": "search", "keyword": "周报", "symbol": "M"})
    assert rows["records"][0]["id"] == qid
    opened = wd.research_op({"action": "open", "id": qid})
    assert opened["record"]["citations"][0]["symbol"] == "M"
    ws = wd.build_workspace()
    assert ws["overview"]["records"]["questions"][0]["id"] == qid
    with pytest.raises(ValueError):
        wd.research_op({"action": "drop_everything"})


def test_frontend_and_pi_wiring():
    app = (ROOT / "workbench/public/app.js").read_text(encoding="utf-8")
    html = (ROOT / "workbench/public/index.html").read_text(encoding="utf-8")
    server = (ROOT / "workbench/server.mjs").read_text(encoding="utf-8")
    runtime = (ROOT / "workbench/lib/pi-runtime.mjs").read_text(encoding="utf-8")
    ext = (ROOT / "pi/thesisfolio/extensions/research.ts").read_text(encoding="utf-8")
    skill = (ROOT / "pi/thesisfolio/skills/research-memory/SKILL.md").read_text(encoding="utf-8")
    # 01 同一页两状态 + 失败保留 + 无第二输入框（thread 内无 textarea）
    assert "back-to-overview-btn" in html and "返回概览" in html
    thread_html = html.split('id="research-thread"')[1].split('id="research-banners"')[0]
    assert "<textarea" not in thread_html and "<input" not in thread_html
    assert "lastSubmitted" in app  # 模型失败保留输入与引用
    # 02/03 冻结引用、记录抽屉筛选、保存判断、导出
    for needle in ("/api/research", "记下这句话", "record-search", "data-open-record",
                   "用户原话", "模型推断", "原始事实", "导出记录"):
        assert needle in app or needle in html, needle
    assert "/api/research" in server
    # 发送时冻结、结束时按状态完成（失败/取消/空不产生结论）
    assert "freeze" in runtime and "complete" in runtime
    assert "cancelled" in runtime and "empty" in runtime
    # 04 精简注入：无固定结论选项，保留 query/record 同一入口 + 记录工具
    assert "继承 / 修订 / 推翻 / 新增" not in ext
    assert "继承 / 修订 / 推翻 / 新增" not in skill
    assert "research_judgment_save" in ext and "research_records_search" in ext
    assert "research_record" in ext and "research_query" in ext
