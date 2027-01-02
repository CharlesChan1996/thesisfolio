"""v0.5.0 持续研究第一步：手动检查同一个问题（0.5.0-01..05）。离线。"""
import json

import pytest

from thesisfolio.research_store import ResearchStore
from thesisfolio.tracking import ContinuousResearch, material_state


@pytest.fixture()
def store(tmp_path):
    s = ResearchStore(tmp_path / "research.db", tmp_path / "research")
    yield s
    s.close()


def soy_item(value, published, received, revision):
    return {
        "stable_id": "port-weekly-soy-arrival", "kind": "news",
        "title": f"港口周报大豆到港{revision} {value} 万吨",
        "content": f"本周大豆到港{revision}为 {value} 万吨。",
        "source": "国家粮油信息中心 / 港口周报", "publisher": "国家粮油信息中心",
        "url": "fixture://sample-a/report",
        "published_at": published, "first_seen_at": received,
        "tradable_at": "2026-12-21T09:00:00+08:00",
        "observed_period": "2026-12-11 to 2026-12-18",
        "indicator": "大豆到港量", "subject": "国内主要港口",
        "period": "2026-W51", "value": value, "unit": "万吨",
        "revision": revision, "symbols": ["M0"],
        "relation": "original" if revision == "预估" else "correction",
    }


V180 = soy_item(180, "2026-12-11T15:20:00+08:00", "2026-12-11T15:20:05+08:00", "预估")
V172 = soy_item(172, "2026-12-18T15:20:00+08:00", "2026-12-18T15:20:08+08:00", "修订预估")
V168 = soy_item(168, "2026-12-21T15:20:00+08:00", "2026-12-21T15:20:06+08:00", "实到")


def make_soy(cr):
    return cr.create_tracking(
        "大豆到港下调会不会继续压豆粕？", origin_kind="news",
        origin_ref="fixture://sample-a/report",
        objects=[{"type": "symbol", "id": "M0", "label": "豆粕主连"}],
        sources=[{"key": "port-weekly", "label": "港口周报"}],
        at="2026-12-11T16:00:00+08:00")


# ---------- 01 把关注落在问题上 ----------

def test_01_open_question_only_and_later_objects_sources(store):
    cr = ContinuousResearch(store)
    t = cr.create_tracking("厄尔尼诺会不会推高农产品？", at="2026-12-01T09:00:00+08:00")
    assert t["status"] == "active" and t["objects"] == [] and t["sources"] == []
    assert t["question"] == "厄尔尼诺会不会推高农产品？"
    assert t["started_at"].startswith("2026-12-01T09:00")
    t = cr.add_object(t["id"], {"type": "symbol", "id": "C0", "label": "玉米主连"})
    t = cr.add_source(t["id"], {"key": "noaa", "label": "NOAA"})
    assert [o["id"] for o in t["objects"]] == ["C0"]
    assert [s["key"] for s in t["sources"]] == ["noaa"]
    t = cr.remove_object(t["id"], "C0")
    t = cr.remove_source(t["id"], "noaa")
    assert t["objects"] == [] and t["sources"] == []
    # 移除保留历史（object_history/source_history 可见）
    assert any(o["id"] == "C0" and o["removed_at"] for o in t["object_history"])
    assert any(s["key"] == "noaa" and s["removed_at"] for s in t["source_history"])


def test_01_origins_and_shared_source_pause_end_keep_history(store):
    cr = ContinuousResearch(store)
    a = make_soy(cr)
    b = cr.create_tracking("到港下调对油厂压榨的影响？", origin_kind="record",
                           origin_ref=a["question_id"],
                           objects=["M0"], sources=["port-weekly"],
                           at="2026-12-12T09:00:00+08:00")
    # 同一来源供两个问题复用：只取一次事实，各自关联
    r1 = cr.check_once(a["id"], {"port-weekly": lambda: [V180]},
                       at="2026-12-18T15:00:00+08:00")
    r2 = cr.check_once(b["id"], {"port-weekly": lambda: [V180]},
                       at="2026-12-18T15:01:00+08:00")
    assert r1["new_count"] == 1 and r2["new_count"] == 0
    assert r2["newly_associated"] == 1 and r2["deduped"] == 1
    paused = cr.pause(a["id"], at="2026-12-19T09:00:00+08:00")
    assert paused["status"] == "paused" and len(paused["materials"]) == 1
    with pytest.raises(ValueError):
        cr.check_once(a["id"], {"port-weekly": lambda: [V172]})
    cr.resume(a["id"])
    ended = cr.end(b["id"], at="2026-12-20T09:00:00+08:00")
    assert ended["status"] == "ended" and len(ended["materials"]) == 1
    assert ended["ended_at"].startswith("2026-12-20")


def test_01_legacy_monitor_not_background_until_explicit_enable(store):
    mon = store.add_monitor({"title": "旧豆粕监控", "symbols": ["M0"],
                             "keywords": ["到港"], "thresholds": {"pct": 3}})
    cr = ContinuousResearch(store)
    legacy = cr.list_legacy_monitors()
    assert len(legacy) == 1
    assert legacy[0]["settings"]["keywords"] == ["到港"]
    assert legacy[0]["background_enabled"] is False
    assert legacy[0]["converted_tracking_id"] == ""
    with pytest.raises(ValueError):
        cr.enable_legacy_monitor(mon["id"])  # 未明确确认不启用
    t = cr.enable_legacy_monitor(mon["id"], confirm=True,
                                 at="2026-12-18T09:00:00+08:00")
    assert t["status"] == "active"
    assert [o["id"] for o in t["objects"]] == ["M0"]
    assert cr.list_legacy_monitors()[0]["converted_tracking_id"] == t["id"]
    # 启用只是转成手动追踪，不产生后台任务
    assert t["check_mode"] == "manual"


# ---------- 02 检查一次，只处理实际增量 ----------

def test_02_sample_a_three_checks_zero_new_on_repeat(store):
    cr = ContinuousResearch(store)
    t = make_soy(cr)
    r1 = cr.check_once(t["id"], {"port-weekly": lambda: [V180]},
                       at="2026-12-18T15:00:00+08:00")
    assert r1["new_count"] == 1 and r1["status"] == "success"
    cr.save_judgment(t["id"], "等实到数据再判断", at="2026-12-18T15:30:00+08:00")
    r2 = cr.check_once(t["id"], {"port-weekly": lambda: [V180, V172]},
                       at="2026-12-18T15:20:08+08:00")
    assert r2["new_count"] == 1 and r2["deduped"] == 1
    assert r2["numeric_diffs"][0]["delta"] == -8
    assert r2["numeric_diffs"][0]["previous_value"] == 180
    assert r2["original_judgment"]["text"] == "等实到数据再判断"
    r3 = cr.check_once(t["id"], {"port-weekly": lambda: [V180, V172]},
                       at="2026-12-18T16:00:00+08:00")
    assert r3["new_count"] == 0 and r3["new_materials"] == []
    # 进度三分离：上次成功获取 / 已处理范围 / 上次阅读
    view = cr.get_tracking(t["id"])
    assert view["last_success_fetch_at"].startswith("2026-12-18T16:00")
    assert view["processed_range"]["stable_ids"] == 1
    assert view["processed_range"]["versions"] == 2
    assert view["last_read_at"] is None
    cr.mark_read(t["id"], at="2026-12-18T17:00:00+08:00")
    view = cr.get_tracking(t["id"])
    assert view["last_read_at"].startswith("2026-12-18T17:00")
    assert view["last_success_fetch_at"].startswith("2026-12-18T16:00")


def test_02_late_arrival_and_partial_failure_retry_no_duplicates(store):
    cr = ContinuousResearch(store)
    t = cr.create_tracking("航运消息对原油的影响？", objects=["SC0"],
                           sources=["shipping", "energy"],
                           at="2026-12-01T09:00:00+08:00")
    late = {"stable_id": "ship-1", "title": "旧航运消息晚到", "content": "运价上调",
            "source": "航运公告", "published_at": "2026-11-20T09:00:00+08:00",
            "first_seen_at": "2026-12-18T10:00:00+08:00", "symbols": ["SC0"]}
    newer = {"stable_id": "energy-1", "title": "原油库存", "content": "库存下降",
             "source": "EIA", "published_at": "2026-12-17T23:30:00+08:00",
             "first_seen_at": "2026-12-18T10:00:00+08:00", "symbols": ["SC0"]}
    r1 = cr.check_once(t["id"], {"shipping": lambda: [newer]},
                       at="2026-12-18T10:00:00+08:00")
    assert r1["new_count"] == 1
    # 发布时间更早的晚到资料不因已处理范围而漏掉
    def boom():
        raise RuntimeError("断网")
    r2 = cr.check_once(t["id"], {"shipping": lambda: [late], "energy": boom},
                       at="2026-12-18T11:00:00+08:00")
    assert r2["status"] == "partial" and r2["new_count"] == 1
    src = {s["key"]: s for s in r2["sources"]}
    assert src["energy"]["status"] == "failed" and "断网" in src["energy"]["error"]
    assert src["energy"]["last_success_at"] is None  # 失败不推进进度
    # 中断重试：已写入的不重复，失败源补上
    r3 = cr.check_once(t["id"], {"shipping": lambda: [late],
                                 "energy": lambda: [newer]},
                       at="2026-12-18T12:00:00+08:00")
    assert r3["new_count"] == 0 and r3["deduped"] == 2
    assert len(cr.get_tracking(t["id"])["materials"]) == 2


def test_02_revision_and_retraction_append_versions(store):
    cr = ContinuousResearch(store)
    t = make_soy(cr)
    cr.check_once(t["id"], {"port-weekly": lambda: [V180]})
    r = cr.check_once(t["id"], {"port-weekly": lambda: [V172]})
    assert r["revised"] and r["revised"][0]["version"] == 2
    retract = dict(V172, title="港口周报撤回", content="该周报撤回。",
                   relation="retraction",
                   published_at="2026-12-19T09:00:00+08:00",
                   first_seen_at="2026-12-19T09:00:03+08:00")
    r2 = cr.check_once(t["id"], {"port-weekly": lambda: [retract]})
    assert r2["retracted"] and r2["retracted"][0]["version"] == 3
    mats = cr.get_tracking(t["id"])["materials"]
    assert [m["version"] for m in mats] == [1, 2, 3]  # 旧版本保留


# ---------- 03 统一历史截止条件 ----------

def test_03_sample_a_replay_four_cutoffs(store):
    cr = ContinuousResearch(store)
    t = make_soy(cr)
    cr.check_once(t["id"], {"port-weekly": lambda: [V180, V172, V168]},
                  at="2026-12-21T16:00:00+08:00")
    cr.save_judgment(t["id"], "等实到数据再判断", at="2026-12-18T15:30:00+08:00")

    at1500 = cr.as_of_view(t["id"], "2026-12-18T15:00:00+08:00")
    blob = json.dumps(at1500, ensure_ascii=False)
    assert "180" in blob and "172" not in blob and "168" not in blob
    assert "等实到" not in blob  # 旧判断回看不带后续判断

    at0520 = cr.as_of_view(t["id"], "2026-12-18T15:20:05+08:00")
    states = [m["state"] for m in at0520["materials"]]
    assert "received" in states and "published_not_received" in states
    blob = json.dumps(at0520, ensure_ascii=False)
    assert "172" not in blob and "168" not in blob  # 已公开未收到只给状态占位
    placeholder = [m for m in at0520["materials"]
                   if m["state"] == "published_not_received"][0]
    assert "已经公开" in placeholder["state_label"]
    assert "尚未收到" in placeholder["state_label"]

    at0820 = cr.as_of_view(t["id"], "2026-12-18T15:20:08+08:00")
    assert "172" in json.dumps(at0820, ensure_ascii=False)
    assert "168" not in json.dumps(at0820, ensure_ascii=False)

    at1221 = cr.as_of_view(t["id"], "2026-12-21T15:20:06+08:00")
    assert "168" in json.dumps(at1221, ensure_ascii=False)
    # 实到只在公布后出现：12/21 公布前一刻仍不可见
    before = cr.as_of_view(t["id"], "2026-12-21T15:20:00+08:00")
    # 15:20:00 已公开未收到（15:20:06 收到）→ 占位无数值
    assert "168" not in json.dumps(before, ensure_ascii=False)


def test_03_unified_cutoff_search_detail_chart_summary_context_export(store):
    cr = ContinuousResearch(store)
    t = make_soy(cr)
    cr.check_once(t["id"], {"port-weekly": lambda: [V180, V172, V168]},
                  at="2026-12-21T16:00:00+08:00")
    cutoff = "2026-12-18T15:00:00+08:00"
    for payload in (
            cr.search_materials(t["id"], "到港", as_of=cutoff),
            cr.get_tracking(t["id"], as_of=cutoff),
            cr.chart_points(t["id"], as_of=cutoff),
            cr.summary(t["id"], as_of=cutoff),
            cr.model_context(t["id"], as_of=cutoff),
            cr.export_tracking(t["id"], as_of=cutoff)):
        blob = json.dumps(payload, ensure_ascii=False)
        assert "172" not in blob and "168" not in blob, blob
    points = cr.chart_points(t["id"], as_of="2026-12-21T16:00:00+08:00")
    assert [p["value"] for p in points] == [180, 172, 168]


def test_03_times_separate_and_unknown_published_not_inferred(store):
    cr = ContinuousResearch(store)
    t = cr.create_tracking("未知发布时间的材料？", objects=["M0"],
                           sources=["misc"], at="2026-12-01T09:00:00+08:00")
    item = {"stable_id": "misc-1", "title": "无发布时间公告", "content": "正文",
            "source": "某机构", "published_at": None,
            "occurred_at": "2026-12-10T09:00:00+08:00",
            "observed_period": "2026-12-03 to 2026-12-10",
            "first_seen_at": "2026-12-19T09:00:00+08:00",
            "tradable_at": "2026-12-22T09:00:00+08:00", "symbols": ["M0"]}
    cr.check_once(t["id"], {"misc": lambda: [item]})
    m = cr.get_tracking(t["id"])["materials"][0]
    assert m["published_at"] is None and m["published_label"] == "发布时间未知"
    assert m["received_at"].startswith("2026-12-19")
    assert m["tradable_at"].startswith("2026-12-22")
    assert m["observed_period"] == "2026-12-03 to 2026-12-10"
    assert material_state(m, "2026-12-18T09:00:00+08:00") == "not_received"
    assert material_state(m, "2026-12-19T09:00:00+08:00") == "received"


# ---------- 04 区分事实变化与观点变化 ----------

def test_04_stance_model_draft_compare_unlink(store):
    cr = ContinuousResearch(store)
    t = make_soy(cr)
    cr.check_once(t["id"], {"port-weekly": lambda: [V180]})
    cr.save_judgment(t["id"], "等实到数据再判断", at="2026-12-18T15:00:00+08:00")
    r = cr.check_once(t["id"], {"port-weekly": lambda: [V172]})
    assert r["new_materials"] and r["numeric_diffs"][0]["delta"] == -8
    assert r["original_judgment"]["text"] == "等实到数据再判断"
    assert r["unresolved"] is not None
    # 不表态：判断不变
    assert cr.get_tracking(t["id"])["judgments"][-1]["text"] == "等实到数据再判断"
    # 模型新解释另存草稿，不改写旧观点
    cr.save_model_draft(t["id"], "模型认为下调利多豆粕",
                        at="2026-12-18T16:00:00+08:00")
    view = cr.get_tracking(t["id"])
    assert view["judgments"][-1]["text"] == "等实到数据再判断"
    assert view["model_drafts"][-1]["text"] == "模型认为下调利多豆粕"
    # 维持 / 改判追加理由
    cr.record_stance(t["id"], "maintain", reason="仍等实到",
                     at="2026-12-18T17:00:00+08:00")
    cr.record_stance(t["id"], "change", reason="下调幅度超预期，转偏多",
                     at="2026-12-19T09:00:00+08:00")
    view = cr.get_tracking(t["id"])
    stances = [j for j in view["judgments"] if j.get("stance")]
    assert [s["stance"] for s in stances] == ["maintain", "change"]
    assert view["judgments"][0]["text"] == "等实到数据再判断"  # 旧版保留
    # 更正对照两个版本
    mats = view["materials"]
    cmp_ = cr.compare_versions(mats[1]["id"])
    assert cmp_["can_restore"] is True
    assert cmp_["previous"]["value"] == 180 and cmp_["current"]["value"] == 172
    assert cmp_["delta"] == -8
    # 缺失旧版本明确无法复原
    orphan = dict(V180, stable_id="orphan-1", relation="correction",
                  supersedes="OB-9999", title="孤立更正", content="更正正文")
    cr.check_once(t["id"], {"port-weekly": lambda: [orphan]})
    orphan_id = [m for m in cr.get_tracking(t["id"])["materials"]
                 if m["stable_id"] == "orphan-1"][0]["id"]
    cmp2 = cr.compare_versions(orphan_id)
    assert cmp2["can_restore"] is False and "无法复原" in cmp2["note"]
    # 解除误关联保留材料与历史
    cr.unlink_material(t["id"], orphan_id, reason="误关联")
    view = cr.get_tracking(t["id"])
    assert orphan_id not in [m["id"] for m in view["materials"]]
    assert any(m["id"] == orphan_id and m["association"] == "unlinked"
               for m in view["material_history"])


def test_04_ambiguous_association_left_for_user(store):
    cr = ContinuousResearch(store)
    t = cr.create_tracking("豆粕到港会不会继续下调？", objects=["M0"],
                           sources=["wire"], at="2026-12-01T09:00:00+08:00")
    vague = {"stable_id": "wire-1", "title": "豆粕市场观察", "content": "到港话题再起",
             "source": "快讯", "published_at": "2026-12-18T10:00:00+08:00",
             "first_seen_at": "2026-12-18T10:00:05+08:00"}  # 无标的信号，仅关键词
    r = cr.check_once(t["id"], {"wire": lambda: [vague]})
    assert r["ambiguous"] and r["new_count"] == 1
    assert any("歧义" in u or "待确认" in u for u in r["unresolved"])
    mid = r["ambiguous"][0]["id"]
    cr.resolve_association(t["id"], mid, linked=True)
    view = cr.get_tracking(t["id"])
    assert [m["association"] for m in view["materials"]] == ["linked"]


# ---------- 05 跨会话和跨事件复用 ----------

SCENARIOS = [
    ("厄尔尼诺会不会推高农产品价格？", ["C0", "A0"], "weather",
     {"stable_id": "oni-1", "title": "厄尔尼诺指数上升", "content": "ONI +1.2",
      "source": "农业气象公告", "kind": "weather",
      "published_at": "2026-12-15T09:00:00+08:00",
      "first_seen_at": "2026-12-15T09:01:00+08:00", "symbols": ["C0"]},
     {"stable_id": "c0-daily", "title": "玉米主连日线", "content": "收盘 2380",
      "source": "行情日线", "kind": "market", "value": 2380, "unit": "元/吨",
      "published_at": "2026-12-15T15:00:00+08:00",
      "first_seen_at": "2026-12-15T15:00:30+08:00", "symbols": ["C0"]}),
    ("俄乌冲突航运受阻对原油甲醇欧线的影响？", ["SC0", "MA0", "EC0"], "shipping",
     {"stable_id": "ship-ru-1", "title": "黑海航运消息", "content": "航线受阻",
      "source": "航运消息", "published_at": "2026-12-15T10:00:00+08:00",
      "first_seen_at": "2026-12-15T10:02:00+08:00", "symbols": ["SC0", "EC0"]},
     {"stable_id": "ma0-daily", "title": "甲醇主连日线", "content": "收盘 2510",
      "source": "行情日线", "kind": "market", "value": 2510, "unit": "元/吨",
      "published_at": "2026-12-15T15:00:00+08:00",
      "first_seen_at": "2026-12-15T15:00:30+08:00", "symbols": ["MA0"]}),
    ("智利铜矿罢工会不会推高沪铜？", ["CU0"], "mine-wire",  # 从未预设的事件
     {"stable_id": "cu-strike-1", "title": "铜矿罢工谈判破裂", "content": "供应中断",
      "source": "矿业快讯", "published_at": "2026-12-16T08:00:00+08:00",
      "first_seen_at": "2026-12-16T08:03:00+08:00", "symbols": ["CU0"]},
     {"stable_id": "cu0-daily", "title": "沪铜日线", "content": "收盘 72000",
      "source": "行情日线", "kind": "market", "value": 72000, "unit": "元/吨",
      "published_at": "2026-12-16T15:00:00+08:00",
      "first_seen_at": "2026-12-16T15:00:30+08:00", "symbols": ["CU0"]}),
]


@pytest.mark.parametrize("question,symbols,source,item1,item2", SCENARIOS)
def test_05_cross_event_same_entry_and_cross_session(
        store, tmp_path, question, symbols, source, item1, item2):
    cr = ContinuousResearch(store)
    t = cr.create_tracking(question, objects=symbols, sources=[source],
                           at="2026-12-14T09:00:00+08:00")
    r = cr.check_once(t["id"], {source: lambda: [item1, item2]})
    assert r["new_count"] == 2
    cr.save_judgment(t["id"], "先观察一周", at="2026-12-16T16:00:00+08:00")
    # 换会话：重开库，不重贴资料、不重述判断
    store.close()
    store2 = ResearchStore(tmp_path / "research.db", tmp_path / "research")
    try:
        cr2 = ContinuousResearch(store2)
        view = cr2.get_tracking(t["id"])
        assert view["question"] == question
        assert len(view["materials"]) == 2
        assert view["judgments"][-1]["text"] == "先观察一周"
        r2 = cr2.check_once(t["id"], {source: lambda: [item1, item2]})
        assert r2["new_count"] == 0  # 同一批材料零新增
    finally:
        store2.close()


def test_05_workbench_and_cli_share_check_entry(store, tmp_path, monkeypatch):
    import scripts.workbench_data as wd
    monkeypatch.setenv("THESISFOLIO_DATA_DIR", str(tmp_path))
    out = wd.tracking_op({"action": "create", "question": "豆粕到港？",
                          "objects": ["M0"], "sources": ["port-weekly"]})
    tid = out["tracking"]["id"]
    out = wd.tracking_op({"action": "check", "id": tid,
                          "items": {"port-weekly": [V180]}})
    assert out["check"]["new_count"] == 1
    out = wd.tracking_op({"action": "check", "id": tid,
                          "items": {"port-weekly": [V180]}})
    assert out["check"]["new_count"] == 0
    out = wd.tracking_op({"action": "detail", "id": tid})
    assert out["tracking"]["question"] == "豆粕到港？"


def test_03_indicator_query_same_cutoff(store):
    from thesisfolio import dataset_view as dv
    dv.record_indicator(store, indicator="大豆到港量", subject="港口",
                        period="2026-W51", value=172, unit="万吨",
                        published_at="2026-12-18T15:20:00+08:00",
                        first_seen_at="2026-12-18T15:20:08+08:00",
                        revision="revised", source="港口周报")
    assert dv.query_indicator(store, "大豆到港量",
                              as_of="2026-12-18T15:20:05+08:00") == []
    assert len(dv.query_indicator(
        store, "大豆到港量", as_of="2026-12-18T15:20:08+08:00")) == 1
