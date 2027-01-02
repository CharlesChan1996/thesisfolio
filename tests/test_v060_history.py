"""v0.6.0 从相似事件回看当时的判断和后续演变（0.6.0-01..03）。离线。"""
import json
from pathlib import Path

import pytest

from thesisfolio.history_review import HistoryReview
from thesisfolio.research_store import ResearchStore
from thesisfolio.tracking import ContinuousResearch

ROOT = Path(__file__).resolve().parent.parent


@pytest.fixture()
def store(tmp_path):
    s = ResearchStore(tmp_path / "research.db", tmp_path / "research")
    yield s
    s.close()


def mat(stable, title, content, published, received=None, **kw):
    return {"stable_id": stable, "title": title, "content": content,
            "source": kw.pop("source", "样例来源"),
            "published_at": published,
            "first_seen_at": received or published, **kw}


def price(stable, contract, value, day, status="tradable", symbol="SC0"):
    return mat(stable, f"{contract} 收盘价 {value}", f"{contract} 日线收盘 {value}",
               f"{day}T15:05:00+08:00", kind="market", indicator="收盘价",
               value=value, unit="元/桶", symbols=[symbol], contract=contract,
               contract_status=status, session_label="日盘",
               close_at=f"{day}T15:00:00+08:00",
               tradable_at=f"{day}T09:00:00+08:00")


def make_case(cr, question, objects, then_mats, judgment, judgment_at,
              later_mats=(), later_judgment=None, started=None):
    t = cr.create_tracking(question, objects=objects,
                           sources=[{"key": "src", "label": "样例"}],
                           at=started or judgment_at)
    cr.check_once(t["id"], {"src": lambda: list(then_mats)}, at=judgment_at)
    cr.save_judgment(t["id"], judgment, at=judgment_at)
    if later_mats:
        cr.check_once(t["id"], {"src": lambda: list(later_mats)},
                      at="2027-01-01T09:00:00+08:00")
    if later_judgment:
        cr.save_judgment(t["id"], later_judgment[0], at=later_judgment[1])
    return t


def seed_ru(cr):
    return make_case(
        cr, "俄乌局势升级会不会推高能源航运成本？",
        [{"type": "symbol", "id": "SC0", "label": "原油主连"},
         {"type": "topic", "id": "能源航运"}],
        [mat("ru-news-1", "黑海航运受阻，能源航运保险费上调",
             "俄乌局势升级，黑海航运受阻，油轮绕行。",
             "2022-02-24T10:00:00+08:00", symbols=["SC0"]),
         mat("ru-counter", "航运费率短线回落",
             "反证：部分航线费率回落，绕行影响有限。",
             "2022-02-24T11:00:00+08:00", relation="counter",
             symbols=["SC0"]),
         price("ru-price-1", "SC2204", 100, "2022-02-24")],
        "航运成本上行，原油偏强，但费率反证要盯",
        "2022-02-24T16:00:00+08:00",
        later_mats=[
            mat("ru-news-1", "黑海航运受阻（更正）",
                "更正：受阻航线范围扩大。", "2022-03-01T10:00:00+08:00",
                relation="correction", symbols=["SC0"]),
            price("ru-price-2", "SC2204", 120, "2022-03-08")],
        later_judgment=("后续原油大涨，维持原判断",
                        "2022-03-08T16:00:00+08:00"),
        started="2022-02-24T09:30:00+08:00")


def seed_elnino(cr):
    return make_case(
        cr, "厄尔尼诺会不会推高农产品价格？",
        [{"type": "symbol", "id": "C0", "label": "玉米主连"},
         {"type": "topic", "id": "农产品"}],
        [mat("en-news-1", "厄尔尼诺形成，南美降雨异常",
             "厄尔尼诺影响农产品产区降雨。", "2023-06-08T10:00:00+08:00",
             symbols=["C0"]),
         price("en-price-1", "C2401", 2800, "2023-06-08", symbol="C0")],
        "农产品偏强，先看降雨兑现", "2023-06-08T16:00:00+08:00",
        later_mats=[price("en-price-2", "C2401", 2660, "2023-09-08",
                          symbol="C0")],
        started="2023-06-08T09:30:00+08:00")


# ---------- 验收：俄乌/厄尔尼诺/陌生事件，两次回放证据一致 ----------

def test_acceptance_ru_elnino_stranger_replay_same_evidence(store):
    cr = ContinuousResearch(store)
    ru, en = seed_ru(cr), seed_elnino(cr)
    hr = HistoryReview(store)
    r1 = hr.start("红海航运受阻，能源航运成本会怎样？",
                  comparison_at="2027-01-02T09:00:00+08:00",
                  keywords=["航运", "能源"], symbols=["SC0"],
                  topics=["能源航运"])
    assert [c["case_id"] for c in r1["candidates"]] == [ru["id"]]
    cand = r1["candidates"][0]
    assert cand["anchor_at"].startswith("2022-02-24T16:00")
    assert any("航运" in x for x in cand["reasons"])
    assert cand["comparability"]
    # 未展开：后续更正/大涨判断不出现
    blob = json.dumps(r1, ensure_ascii=False)
    assert "更正：受阻航线范围扩大" not in blob
    assert "后续原油大涨" not in blob
    # 两次回放所见证据一致（指纹相同），模型结论可不同
    assert hr.replay(r1["id"])["evidence_fingerprint"] == \
        hr.replay(r1["id"])["evidence_fingerprint"]
    s1 = hr.save_summary(r1["id"], "模型甲：航运成本上行主导",
                         author="model", model="model-a",
                         applicability="航线受阻且保险费上调时",
                         dimensions=["航运成本", "反证"])
    s2 = hr.save_summary(r1["id"], "模型乙：反证显示影响有限",
                         author="model", model="model-b",
                         applicability="费率回落时", dimensions=["反证"])
    assert (s1["version"], s2["version"]) == (1, 2)
    assert s1["evidence_ids"] == s2["evidence_ids"]
    # 厄尔尼诺
    r2 = hr.start("新一轮厄尔尼诺对农产品影响？",
                  comparison_at="2027-01-02T09:00:00+08:00",
                  keywords=["厄尔尼诺"], symbols=["C0"], topics=["农产品"])
    assert [c["case_id"] for c in r2["candidates"]] == [en["id"]]
    revealed = hr.get_review(r2["id"], reveal=True)
    out = revealed["candidates"][0]["subsequent"]["price_outcome"]
    assert out["return_pct"] == pytest.approx(-5.0)
    # 陌生事件：没有适合案例返回空，不硬凑
    r3 = hr.start("火星样本返回对钛合金需求影响？",
                  comparison_at="2027-01-02T09:00:00+08:00",
                  keywords=["火星样本"], symbols=["XX0"], topics=["航天"])
    assert r3["candidates"] == []


# ---------- 01 按问题找相似案例 ----------

def test_01_no_lookahead_keyword_only_in_subsequent_not_matched(store):
    cr = ContinuousResearch(store)
    make_case(cr, "港口拥堵会不会影响进口？",
              [{"type": "symbol", "id": "M0"}],
              [mat("p1", "港口拥堵加剧", "到港等待拉长。",
                   "2024-01-02T10:00:00+08:00", symbols=["M0"])],
              "先观察拥堵", "2024-01-02T16:00:00+08:00",
              later_mats=[mat("p2", "稀土出口管制公布", "稀土价格跳涨。",
                              "2024-02-01T10:00:00+08:00",
                              symbols=["M0"])],
              started="2024-01-02T09:30:00+08:00")
    hr = HistoryReview(store)
    # “稀土”只出现在后续材料，不按后来信息反向筛出相似事件
    r = hr.start("稀土管制影响？", comparison_at="2027-01-02T09:00:00+08:00",
                 keywords=["稀土"])
    assert r["candidates"] == []
    # 模型换关键词、找反例；用户排除与补充（展开前）
    seed_ru(cr)
    r2 = hr.start("航运问题", comparison_at="2027-01-02T09:00:00+08:00",
                  keywords=["不存在的词"])
    assert r2["candidates"] == []
    added = hr.search_candidates(r2["id"], keywords=["黑海"],
                                 counterexample=True)
    assert len(added) == 1 and added[0]["counterexample"] is True
    hr.exclude_candidate(r2["id"], added[0]["id"])
    assert hr.get_review(r2["id"])["candidates"][0]["excluded"] is True
    hr.exclude_candidate(r2["id"], added[0]["id"], excluded=False)
    hr.get_review(r2["id"], reveal=True)
    with pytest.raises(ValueError, match="展开后续"):
        hr.search_candidates(r2["id"], keywords=["厄尔尼诺"])


def test_01_manual_add_and_relation_reason(store):
    cr = ContinuousResearch(store)
    ru = seed_ru(cr)
    # 当前问题与旧案例同挂一个事件（关系检索）
    ev = store.ingest_observation(
        "能源航运事件", "航运受阻", kind="news",
        published_at="2022-02-24T09:00:00+08:00",
        first_seen_at="2022-02-24T09:05:00+08:00",
        event_title="能源航运受阻事件")
    store.add_link("tracking", ru["id"], "event", ev["event"]["id"], "about")
    store.conn.commit()
    hr = HistoryReview(store)
    r = hr.start("这次航运又受阻", comparison_at="2027-01-02T09:00:00+08:00",
                 keywords=["航运"], related=[("event", ev["event"]["id"])])
    assert r["candidates"][0]["case_id"] == ru["id"]
    assert any("关系" in x for x in r["candidates"][0]["reasons"])
    # 手动补充一个未被检索到的案例（展开前）
    en = seed_elnino(cr)
    cand = hr.add_candidate(r["id"], "tracking", en["id"],
                            note="用户补充：同为供给冲击")
    assert cand["added_by"] == "user" and "供给冲击" in cand["comparability"]


# ---------- 02 分开两条时间线 ----------

def test_02_two_timelines_times_and_revisions(store):
    cr = ContinuousResearch(store)
    seed_ru(cr)
    hr = HistoryReview(store)
    r = hr.start("能源航运", comparison_at="2027-01-02T09:00:00+08:00",
                 keywords=["航运"])
    tl = hr.candidate_timeline(r["id"], r["candidates"][0]["id"])
    then = tl["then"]
    assert then["judgments"][0]["text"].startswith("航运成本上行")
    assert then["counterevidence"], "当时反证应在当时时间线"
    p = then["prices"][0]
    # 发布时间 / 交易时段 / 日线结束分开
    assert p["published_at"].endswith("T15:05:00+08:00")
    assert p["session_label"] == "日盘"
    assert p["close_at"].endswith("T15:00:00+08:00")
    assert p["tradable_at"].endswith("T09:00:00+08:00")
    assert "subsequent" not in tl or tl["subsequent"] is None
    tl2 = hr.candidate_timeline(r["id"], r["candidates"][0]["id"],
                                reveal=True)
    sub = tl2["subsequent"]
    assert any(m["relation"] == "correction" for m in sub["materials"])
    assert sub["judgments"][-1]["text"].startswith("后续原油大涨")
    out = sub["price_outcome"]
    assert out["comparable"] is True
    assert out["return_pct"] == pytest.approx(20.0)
    assert out["contract"] == "SC2204"


@pytest.mark.parametrize("status,label", [
    ("not_listed", "未上市"), ("halted", "交易暂停"),
    ("expired_roll", "到期换月"), ("missing", "缺失历史")])
def test_02_incomparable_contract_no_fabricated_return(store, status, label):
    cr = ContinuousResearch(store)
    make_case(cr, f"新合约{label}时怎么看？", [{"type": "symbol", "id": "SC0"}],
              [mat("n1", "航运受阻消息", "能源航运受阻。",
                   "2022-02-24T10:00:00+08:00", symbols=["SC0"]),
               price("pp1", "SC2204", 100, "2022-02-24", status=status)],
              "当时判断", "2022-02-24T16:00:00+08:00",
              later_mats=[price("pp2", "SC2205", 130, "2022-03-08")],
              started="2022-02-24T09:30:00+08:00")
    hr = HistoryReview(store)
    r = hr.start("航运", comparison_at="2027-01-02T09:00:00+08:00",
                 keywords=["航运"])
    tl = hr.candidate_timeline(r["id"], r["candidates"][0]["id"],
                               reveal=True)
    out = tl["subsequent"]["price_outcome"]
    assert out["comparable"] is False
    assert out["return_pct"] is None
    assert label in out["incomparable_reason"]
    # 不拿其他合约直接补收益
    assert "SC2205" not in json.dumps(out, ensure_ascii=False) or \
        "不" in out["incomparable_reason"]


def test_02_no_price_at_anchor_no_return(store):
    cr = ContinuousResearch(store)
    make_case(cr, "航运受阻但无行情", [{"type": "symbol", "id": "SC0"}],
              [mat("n1", "航运受阻", "能源航运受阻。",
                   "2022-02-24T10:00:00+08:00", symbols=["SC0"])],
              "当时判断", "2022-02-24T16:00:00+08:00",
              later_mats=[price("pp2", "SC2204", 130, "2022-03-08")],
              started="2022-02-24T09:30:00+08:00")
    hr = HistoryReview(store)
    r = hr.start("航运", comparison_at="2027-01-02T09:00:00+08:00",
                 keywords=["航运"])
    out = hr.candidate_timeline(
        r["id"], r["candidates"][0]["id"], reveal=True
    )["subsequent"]["price_outcome"]
    assert out["comparable"] is False and out["return_pct"] is None
    assert "缺失" in out["incomparable_reason"]


# ---------- 03 可复核研究记录 ----------

def test_03_summary_versions_rebuild_export_and_disable(store):
    cr = ContinuousResearch(store)
    seed_ru(cr)
    hr = HistoryReview(store)
    r = hr.start("能源航运对照", comparison_at="2027-01-02T09:00:00+08:00",
                 keywords=["航运"], topics=["能源航运"])
    hr.get_review(r["id"], reveal=True)
    s1 = hr.save_summary(r["id"], "旧摘要：成本上行", author="user",
                         topic="能源航运", applicability="航线受阻时",
                         dimensions=["成本"], at="2027-01-02T10:00:00+08:00")
    s2 = hr.save_summary(r["id"], "新摘要：成本上行但反证存在",
                         author="model", model="m1", topic="能源航运",
                         applicability="航线受阻且费率未回落时",
                         dimensions=["成本", "反证"],
                         at="2027-01-02T11:00:00+08:00")
    assert s1["original_judgments"], "摘要保留原判断"
    assert s1["generated_at"].startswith("2027-01-02T10:00")
    assert s1["sources"], "摘要保留来源"
    # 旧摘要保留原版本，可从证据重建
    rebuilt = hr.rebuild_summary(r["id"], version=1)
    assert rebuilt["summary"]["text"] == "旧摘要：成本上行"
    assert rebuilt["evidence"] and not rebuilt["gaps"]
    assert hr.list_summaries(r["id"])[0]["text"] == "旧摘要：成本上行"
    # Markdown / 表格导出带出处、数据日期与缺口
    md = hr.export_review(r["id"], fmt="markdown", reveal=True)
    assert "样例来源" in md["markdown"] and "2022-02-24" in md["markdown"]
    assert "缺口" in md["markdown"] and Path(md["path"]).exists()
    table = hr.export_review(r["id"], fmt="table", reveal=True)
    assert table["markdown"].startswith("|")
    assert "SC2204" in table["markdown"]
    # 关闭对照功能：原文/普通检索仍可用
    hr.set_enabled(False)
    with pytest.raises(ValueError, match="已关闭"):
        hr.start("航运", keywords=["航运"])
    assert store.search("黑海航运")
    assert cr.get_tracking(r["candidates"][0]["case_id"])["materials"]
    hr.set_enabled(True)


# ---------- 入口与版本 ----------

def test_workbench_and_cli_actions_wired():
    wb = (ROOT / "scripts/workbench_data.py").read_text(encoding="utf-8")
    for action in ("history_start", "history_detail", "history_reveal",
                   "history_exclude", "history_add", "history_search",
                   "history_summary", "history_export"):
        assert action in wb.split("def tracking_op")[1]
    runtime = (ROOT / "workbench/lib/pi-runtime.mjs").read_text(
        encoding="utf-8")
    assert "history_start" in runtime and "history_reveal" in runtime
    app = (ROOT / "workbench/public/app.js").read_text(encoding="utf-8")
    assert "history_start" in app and "相似案例" in app
    cli = (ROOT / "scripts/research.py").read_text(encoding="utf-8")
    assert "history_start" in cli and "history_export" in cli


def test_version_synced_060(store):
    assert store.schema_version() == 9
    assert (ROOT / "VERSION").read_text().strip() == "1.0.0"
    assert 'version = "1.0.0"' in (ROOT / "pyproject.toml").read_text(
        encoding="utf-8")
    assert '__version__ = "1.0.0"' in (
        ROOT / "thesisfolio/__init__.py").read_text(encoding="utf-8")
    assert json.loads((ROOT / "pi/thesisfolio/package.json").read_text(
        encoding="utf-8"))["version"] == "1.0.0"
    assert "version: 1.0.0" in (ROOT / "CITATION.cff").read_text(
        encoding="utf-8")
    assert '#define MyAppVersion "1.0.0"' in (
        ROOT / "installer/thesisfolio.iss").read_text(encoding="utf-8-sig")
    assert "## [1.0.0]" in (ROOT / "CHANGELOG.md").read_text(encoding="utf-8")
    assert "version-1.0.0" in (ROOT / "README.md").read_text(encoding="utf-8")
    assert "Version: 1.0.0" in (ROOT / "llms.txt").read_text(encoding="utf-8")
