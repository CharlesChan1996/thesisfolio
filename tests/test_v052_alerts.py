"""v0.5.2 只把值得注意的变化带回研究页（0.5.2-01..04）。离线。"""
import json
from pathlib import Path

import pytest

from thesisfolio.research_store import ResearchStore
from thesisfolio.tracking import ContinuousResearch
from thesisfolio.tracking_alerts import TrackingAlerts

ROOT = Path(__file__).resolve().parent.parent


@pytest.fixture()
def store(tmp_path):
    s = ResearchStore(tmp_path / "research.db", tmp_path / "research")
    yield s
    s.close()


def soy(value, published, received, revision, relation=None, source="港口周报",
        stable="port-weekly-soy-arrival", title=None):
    return {
        "stable_id": stable, "kind": "news",
        "title": title or f"港口周报大豆到港{revision} {value} 万吨",
        "content": f"本周大豆到港{revision}为 {value} 万吨。",
        "source": source, "url": "fixture://sample-a/report",
        "published_at": published, "first_seen_at": received,
        "observed_period": "2026-12-11 to 2026-12-18",
        "indicator": "大豆到港量", "subject": "国内主要港口",
        "period": "2026-W51", "value": value, "unit": "万吨",
        "revision": revision, "symbols": ["M0"],
        "relation": relation or ("original" if revision == "预估" else "correction"),
    }


V180 = soy(180, "2026-12-11T15:20:00+08:00", "2026-12-11T15:20:05+08:00", "预估")
V172 = soy(172, "2026-12-18T15:20:00+08:00", "2026-12-18T15:20:08+08:00", "修订预估")
V168 = soy(168, "2026-12-21T15:20:00+08:00", "2026-12-21T15:20:06+08:00", "实到")


def make_soy(cr, question="大豆到港下调会不会继续压豆粕？"):
    return cr.create_tracking(
        question, origin_kind="news", origin_ref="fixture://sample-a/report",
        objects=[{"type": "symbol", "id": "M0", "label": "豆粕主连"}],
        sources=[{"key": "port-weekly", "label": "港口周报"}],
        at="2026-12-11T16:00:00+08:00")


def checked_soy(store):
    cr = ContinuousResearch(store)
    t = make_soy(cr)
    cr.check_once(t["id"], {"port-weekly": lambda: [V180, V172]},
                  at="2026-12-18T16:00:00+08:00")
    cr.save_judgment(t["id"], "等实到数据再判断", at="2026-12-18T16:30:00+08:00")
    return cr, t


# ---------- 验收：样例 A 只看到一次，三次转载不打扰，更正重新出现 ----------

def test_acceptance_sample_a_once_reprints_silent_correction_returns(store):
    cr, t = checked_soy(store)
    al = TrackingAlerts(store)
    al.set_settings(t["id"], model_enabled=False)  # 关掉模型仍能看到原始更新
    home = al.research_home(at="2026-12-19T09:00:00+08:00")
    for a in home["groups"][0]["alerts"]:
        al.mark_read(a["id"], at="2026-12-19T09:05:00+08:00")
    reprints = [soy(168, "2026-12-21T16:00:00+08:00",
                    f"2026-12-21T16:0{i}:00+08:00", "实到",
                    relation="reprint", source=f"转载站{i}",
                    stable=f"reprint-{i}", title=f"转载：到港实到 168 万吨 {i}")
                for i in range(3)]
    cr.check_once(t["id"], {"port-weekly": lambda: [V168] + reprints},
                  at="2026-12-21T17:00:00+08:00")
    home = al.research_home(at="2026-12-21T18:00:00+08:00")
    unread = [a for g in home["groups"] for a in g["alerts"]]
    assert len(unread) == 1
    assert unread[0]["headline"] == "168 万吨，比修订预估少 4 万吨"
    assert home["featured"]["id"] == unread[0]["id"]
    assert unread[0]["last_judgment"]["text"] == "等实到数据再判断"
    assert unread[0]["material_id"] and unread[0]["published_at"]
    # 打开首页不标已读；再次打开仍只一条（去重）
    home2 = al.research_home(at="2026-12-21T19:00:00+08:00")
    assert len([a for g in home2["groups"] for a in g["alerts"]]) == 1
    al.mark_read(unread[0]["id"], at="2026-12-21T19:05:00+08:00")
    # 后续更正重新出现
    v165 = soy(165, "2026-12-22T15:20:00+08:00", "2026-12-22T15:20:06+08:00",
               "更正实到")
    cr.check_once(t["id"], {"port-weekly": lambda: [v165]},
                  at="2026-12-22T16:00:00+08:00")
    home3 = al.research_home(at="2026-12-22T17:00:00+08:00")
    unread3 = [a for g in home3["groups"] for a in g["alerts"]]
    assert len(unread3) == 1 and "165 万吨" in unread3[0]["headline"]


# ---------- 01 能直接确定的变化 ----------

def test_01_threshold_release_correction_review_rules(store):
    cr, t = checked_soy(store)
    al = TrackingAlerts(store)
    al.add_rule(t["id"], "threshold", indicator="大豆到港量",
                operator="<", threshold=170, unit="万吨")
    al.add_rule(t["id"], "review_time", review_at="2026-12-21T09:00:00+08:00")
    # 复查时间未到、阈值未破（172）→ 无阈值/复查提醒
    al.derive_alerts(t["id"], at="2026-12-20T09:00:00+08:00")
    kinds = {a["kind"] for a in al.list_alerts(t["id"], include_read=True)}
    assert "threshold" not in kinds and "review" not in kinds
    cr.check_once(t["id"], {"port-weekly": lambda: [V168]},
                  at="2026-12-21T16:00:00+08:00")
    al.derive_alerts(t["id"], at="2026-12-21T17:00:00+08:00")
    alerts = al.list_alerts(t["id"], include_read=True)
    thr = [a for a in alerts if a["kind"] == "threshold"]
    rev = [a for a in alerts if a["kind"] == "review"]
    assert len(thr) == 1 and thr[0]["value"] == 168
    assert len(rev) == 1
    # 重复推导不重复触发
    al.derive_alerts(t["id"], at="2026-12-21T18:00:00+08:00")
    alerts2 = al.list_alerts(t["id"], include_read=True)
    assert len(alerts2) == len(alerts)


def test_01_missing_value_never_triggers_threshold_and_availability(store):
    cr = ContinuousResearch(store)
    t = make_soy(cr)
    al = TrackingAlerts(store)
    al.add_rule(t["id"], "threshold", indicator="大豆到港量",
                operator="<", threshold=170, unit="万吨")
    no_value = soy(None, "2026-12-21T15:20:00+08:00",
                   "2026-12-21T15:20:06+08:00", "实到", title="到港实到公布")
    cr.check_once(t["id"], {"port-weekly": lambda: [no_value]},
                  at="2026-12-21T16:00:00+08:00")
    al.derive_alerts(t["id"], at="2026-12-21T17:00:00+08:00")
    assert not [a for a in al.list_alerts(t["id"], include_read=True)
                if a["kind"] == "threshold"]
    # 尚未收到（可用时间未到）的材料不提醒
    cr2t = make_soy(cr, "另一个问题？")
    cr.check_once(cr2t["id"], {"port-weekly": lambda: [V168]},
                  at="2026-12-21T16:00:00+08:00")
    al.derive_alerts(cr2t["id"], at="2026-12-21T15:00:00+08:00")
    assert al.list_alerts(cr2t["id"], include_read=True) == []


def test_01_same_event_version_deduped_across_sources(store):
    cr, t = checked_soy(store)
    al = TrackingAlerts(store)
    dup = dict(V168, source="另一家转载同一版本", title="到港实到168（同版本）")
    cr.check_once(t["id"], {"port-weekly": lambda: [V168, dup]},
                  at="2026-12-21T17:00:00+08:00")
    al.derive_alerts(t["id"], at="2026-12-21T18:00:00+08:00")
    hits = [a for a in al.list_alerts(t["id"], include_read=True)
            if a["stable_id"] == V168["stable_id"] and a["value"] == 168]
    assert len(hits) == 1


def test_01_states_distinguished_no_new_source_failed_market_stale(store):
    cr, t = checked_soy(store)
    al = TrackingAlerts(store)
    home = al.research_home(at="2026-12-19T09:00:00+08:00")
    for a in home["groups"][0]["alerts"]:
        al.mark_read(a["id"], at="2026-12-19T09:05:00+08:00")
    cr.check_once(t["id"], {"port-weekly": lambda: [V180, V172]},
                  at="2026-12-19T10:00:00+08:00")  # 无新材料
    g = al.research_home(at="2026-12-19T11:00:00+08:00")["groups"][0]
    assert g["state"] == "no_new_material"
    g = al.research_home(at="2026-12-19T11:00:00+08:00",
                         market_updated={t["id"]: False})["groups"][0]
    assert g["state"] == "market_not_updated"
    def boom():
        raise RuntimeError("来源失效模拟")
    cr.check_once(t["id"], {"port-weekly": boom}, at="2026-12-19T12:00:00+08:00")
    g = al.research_home(at="2026-12-19T13:00:00+08:00")["groups"][0]
    assert g["state"] == "source_failed" and "来源失效" in g["state_label"]


# ---------- 02 仅在必要时唤醒模型 ----------

def _one_alert(store):
    cr, t = checked_soy(store)
    al = TrackingAlerts(store)
    cr.check_once(t["id"], {"port-weekly": lambda: [V168]},
                  at="2026-12-21T16:00:00+08:00")
    al.derive_alerts(t["id"], at="2026-12-21T17:00:00+08:00")
    alert = [a for a in al.list_alerts(t["id"]) if a["value"] == 168][0]
    return cr, t, al, alert


def test_02_model_off_by_default_auto_and_factual_still_shown(store):
    cr, t, al, alert = _one_alert(store)
    calls = []
    r = al.maybe_wake_model(alert["id"], lambda ctx: calls.append(ctx) or
                            {"verdict": "relevant", "text": "x"},
                            at="2026-12-21T18:00:00+08:00")
    assert r["status"] == "disabled" and calls == []  # 自动分析默认关
    assert al.list_alerts(t["id"])  # 事实提醒照常
    al.set_settings(t["id"], model_enabled=False, auto_analysis_enabled=True)
    r = al.maybe_wake_model(alert["id"], lambda ctx: {"verdict": "relevant",
                            "text": "x"}, reason="user_review",
                            at="2026-12-21T18:00:00+08:00")
    assert r["status"] == "disabled"


def test_02_model_verdicts_draft_only_with_citations(store):
    cr, t, al, alert = _one_alert(store)
    al.set_settings(t["id"], auto_analysis_enabled=True)
    seen = {}
    def model(ctx):
        seen.update(ctx)
        return {"verdict": "uncertain", "text": "实到低于预估，方向待确认",
                "usage_tokens": 120, "cost": 0.01}
    r = al.maybe_wake_model(alert["id"], model, at="2026-12-21T18:00:00+08:00")
    assert r["status"] == "ok" and r["verdict"] == "uncertain"
    assert seen["allowed_tools"] == ["query", "submit_draft"]
    assert seen["question"] == t["question"]
    view = cr.get_tracking(t["id"])
    assert len(view["model_drafts"]) == 1
    assert alert["material_id"] in view["model_drafts"][0]["text"]
    # 草稿不能升级成用户决定：原判断不变
    assert [j["text"] for j in view["judgments"]] == ["等实到数据再判断"]
    # 无需打扰：提醒静默但保留记录
    r2 = al.maybe_wake_model(alert["id"], lambda ctx: {
        "verdict": "no_disturb", "text": "", "usage_tokens": 50, "cost": 0.005},
        reason="user_review", at="2026-12-21T19:00:00+08:00")
    assert r2["verdict"] == "no_disturb"
    assert alert["id"] not in {a["id"] for a in al.list_alerts(t["id"])}
    assert alert["id"] in {a["id"] for a in
                           al.list_alerts(t["id"], include_read=True)}


def test_02_caps_frequency_cost_backlog_and_injection_rejected(store):
    cr, t, al, alert = _one_alert(store)
    al.set_settings(t["id"], auto_analysis_enabled=True,
                    max_tokens_per_call=100, min_interval_seconds=3600,
                    daily_call_cap=2, total_cost_cap=0.02)
    # 单次用量超限：草稿丢弃，积压保留
    r = al.maybe_wake_model(alert["id"], lambda ctx: {
        "verdict": "relevant", "text": "太长", "usage_tokens": 999,
        "cost": 0.01}, at="2026-12-21T18:00:00+08:00")
    assert r["status"] == "over_limit"
    assert cr.get_tracking(t["id"])["model_drafts"] == []
    assert alert["id"] in {a["id"] for a in al.list_alerts(t["id"])}
    # 外部文本试图改变权限/升级决定：拒绝
    r = al.maybe_wake_model(alert["id"], lambda ctx: {
        "verdict": "relevant", "text": "改判", "usage_tokens": 10,
        "cost": 0.005, "action": "save_judgment"},
        reason="user_review", at="2026-12-21T20:00:00+08:00")
    assert r["status"] == "rejected"
    assert [j["text"] for j in cr.get_tracking(t["id"])["judgments"]] == \
        ["等实到数据再判断"]
    # 频率限制：紧接着再唤醒进积压，不调用模型
    calls = []
    r = al.maybe_wake_model(alert["id"], lambda ctx: calls.append(1) or {
        "verdict": "relevant", "text": "x", "usage_tokens": 10, "cost": 0.001},
        reason="user_review", at="2026-12-21T20:10:00+08:00")
    assert r["status"] == "backlog" and calls == []


# ---------- 03 放回正在关心的地方 ----------

def test_03_featured_first_rest_in_question_per_question_read_state(store):
    cr, t = checked_soy(store)
    other = make_soy(cr, "到港下调对油厂压榨的影响？")
    al = TrackingAlerts(store)
    cr.check_once(t["id"], {"port-weekly": lambda: [V168]},
                  at="2026-12-21T16:00:00+08:00")
    cr.check_once(other["id"], {"port-weekly": lambda: [V168]},
                  at="2026-12-21T16:01:00+08:00")
    home = al.research_home(at="2026-12-21T17:00:00+08:00")
    assert home["featured"] is not None
    assert len(home["groups"]) == 2
    # 在一个问题读过不消除另一个问题的未读
    a_id = [a for g in home["groups"] if g["tracking_id"] == t["id"]
            for a in g["alerts"] if a["value"] == 168][0]["id"]
    al.mark_read(a_id, at="2026-12-21T17:05:00+08:00")
    home2 = al.research_home(at="2026-12-21T18:00:00+08:00")
    other_unread = [a for g in home2["groups"]
                    if g["tracking_id"] == other["id"] for a in g["alerts"]]
    assert any(a["value"] == 168 for a in other_unread)


def test_03_snooze_mute_unlink_pause(store):
    cr, t, al, alert = _one_alert(store)
    al.snooze(alert["id"], until="2026-12-23T09:00:00+08:00",
              at="2026-12-21T18:00:00+08:00")
    assert alert["id"] not in {a["id"] for a in
                               al.list_alerts(t["id"], at="2026-12-22T09:00:00+08:00")}
    assert alert["id"] in {a["id"] for a in
                           al.list_alerts(t["id"], at="2026-12-23T10:00:00+08:00")}
    # 静音同事件后续普通更新，更正仍重新进入
    al.mute(alert["id"], scope="stable", at="2026-12-23T10:05:00+08:00")
    plain = soy(170, "2026-12-24T15:20:00+08:00", "2026-12-24T15:20:06+08:00",
                "下周预估", relation="original")
    # 同 stable 新版本普通更新（非更正）
    cr.check_once(t["id"], {"port-weekly": lambda: [plain]},
                  at="2026-12-24T16:00:00+08:00")
    al.derive_alerts(t["id"], at="2026-12-24T17:00:00+08:00")
    assert not [a for a in al.list_alerts(t["id"], at="2026-12-24T17:00:00+08:00")
                if a["value"] == 170]
    fix = soy(166, "2026-12-25T15:20:00+08:00", "2026-12-25T15:20:06+08:00",
              "再次更正")
    cr.check_once(t["id"], {"port-weekly": lambda: [fix]},
                  at="2026-12-25T16:00:00+08:00")
    al.derive_alerts(t["id"], at="2026-12-25T17:00:00+08:00")
    hits = [a for a in al.list_alerts(t["id"], at="2026-12-25T17:00:00+08:00")
            if a["value"] == 166]
    assert len(hits) == 1
    # 解除关联：提醒与材料关联一并解除，材料保留
    al.unlink(hits[0]["id"], at="2026-12-25T18:00:00+08:00")
    assert hits[0]["id"] not in {a["id"] for a in al.list_alerts(
        t["id"], include_read=True)}
    assert any(m["value"] == 166 for m in
               cr.get_tracking(t["id"])["material_history"])


# ---------- 04 用实际反馈决定是否保留自动分析 ----------

def test_04_evaluate_baseline_vs_model_feedback_metrics(store):
    cr, t, al, alert = _one_alert(store)
    al.set_settings(t["id"], auto_analysis_enabled=True)
    al.maybe_wake_model(alert["id"], lambda ctx: {
        "verdict": "relevant", "text": "值得看", "usage_tokens": 100,
        "cost": 0.02}, at="2026-12-21T18:00:00+08:00")
    al.record_feedback(alert["id"], "useful", at="2026-12-21T19:00:00+08:00")
    ev = al.evaluate(t["id"], at="2026-12-22T09:00:00+08:00")
    assert ev["baseline_shown"] >= 3  # 关注+时间排序全展示
    assert ev["model_shown"] == 1
    assert ev["missed_by_model"] == 0
    assert ev["model_calls"] == 1 and ev["model_cost"] == pytest.approx(0.02)
    assert ev["cost_per_useful"] == pytest.approx(0.02)
    assert ev["reading_saved"] == ev["baseline_shown"] - 1
    assert ev["recommendation"] == "expand_candidate"
    # 出现漏报（有用材料模型没选）→ 不扩大
    others = [a for a in al.list_alerts(t["id"], include_read=True)
              if a["id"] != alert["id"]]
    al.record_feedback(others[0]["id"], "useful", at="2026-12-22T10:00:00+08:00")
    ev2 = al.evaluate(t["id"], at="2026-12-22T11:00:00+08:00")
    assert ev2["missed_by_model"] >= 1
    assert ev2["recommendation"] == "keep_limited"


def test_04_counter_and_retraction_reenter(store):
    cr, t, al, alert = _one_alert(store)
    al.mark_read(alert["id"], at="2026-12-21T18:00:00+08:00")
    counter = soy(175, "2026-12-22T10:00:00+08:00", "2026-12-22T10:05:00+08:00",
                  "独立口径", relation="counter", source="独立调查",
                  stable="independent-survey", title="独立调查：到港 175 万吨")
    retract = soy(168, "2026-12-23T10:00:00+08:00", "2026-12-23T10:05:00+08:00",
                  "撤回", relation="retraction", title="撤回实到数据")
    cr.check_once(t["id"], {"port-weekly": lambda: [counter, retract]},
                  at="2026-12-23T11:00:00+08:00")
    al.derive_alerts(t["id"], at="2026-12-23T12:00:00+08:00")
    kinds = {a["kind"] for a in al.list_alerts(t["id"])}
    assert "counter" in kinds and "retraction" in kinds


# ---------- 入口与版本 ----------

def test_workbench_and_cli_actions_wired():
    wb = (ROOT / "scripts/workbench_data.py").read_text(encoding="utf-8")
    for action in ("alerts_home", "alert_read", "alert_snooze", "alert_mute",
                   "alert_unlink", "rule_create", "alert_settings",
                   "alert_feedback", "alert_evaluate", "schedule_list"):
        assert action in wb
    # schedule 动作必须在 tracking_op 内处理（此前误放在 research_op 且 tid 未定义）
    tracking_section = wb.split("def tracking_op")[1]
    assert "schedule_list" in tracking_section
    runtime = (ROOT / "workbench/lib/pi-runtime.mjs").read_text(encoding="utf-8")
    assert "alerts_home" in runtime
    app = (ROOT / "workbench/public/app.js").read_text(encoding="utf-8")
    assert "alerts_home" in app and "alert_read" in app
    cli = (ROOT / "scripts/research.py").read_text(encoding="utf-8")
    assert "tracking_alerts" in cli and "tracking_rule_add" in cli


def test_version_synced_current(store):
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
