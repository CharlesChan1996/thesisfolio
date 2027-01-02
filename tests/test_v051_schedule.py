"""v0.5.1 关闭工作台也能更新，失败可以补采（0.5.1-01..04）。离线。

验收模拟：关掉窗口和模型（不加载工作台/模型，只跑采集入口），两项跟踪
复用一条源，依次正常、超时、断网恢复、任务中断、重复启动、暂停与恢复；
核对真实请求次数、落库数量、缺口和上次成功时间。
"""
import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from thesisfolio.research_store import ResearchStore
from thesisfolio.tracking import ContinuousResearch
from thesisfolio.tracking_schedule import (
    FetchCredentialExpired, FetchNotPublished, FetchOffline,
    FetchRateLimited, FetchStructureChanged, FetchTimeout,
    ScheduledTracking, WindowsSchtasksBackend, build_task_xml,
    classify_error, next_run_at, redact_secrets,
)


@pytest.fixture()
def store(tmp_path):
    s = ResearchStore(tmp_path / "research.db", tmp_path / "research")
    yield s
    s.close()


class FakeScheduler:
    """离线假系统计划任务后端：记录注册/回读/停用/删除。"""

    def __init__(self, fail_kind=""):
        self.tasks = {}
        self.fail_kind = fail_kind
        self.calls = []

    def register(self, name, command, frequency, time_of_day, weekday):
        self.calls.append(("register", name))
        if self.fail_kind:
            return {"ok": False, "error_kind": self.fail_kind,
                    "error": "Access is denied" if self.fail_kind == "permission_denied"
                    else "schtasks unavailable"}
        self.tasks[name] = {"name": name, "command": list(command),
                            "enabled": True, "frequency": frequency}
        return {"ok": True, "error_kind": "", "error": ""}

    def readback(self, name):
        self.calls.append(("readback", name))
        t = self.tasks.get(name)
        return dict(t) if t else None

    def unregister(self, name):
        self.calls.append(("unregister", name))
        self.tasks.pop(name, None)
        return {"ok": True, "error_kind": "", "error": ""}

    def set_enabled(self, name, enabled):
        self.calls.append(("set_enabled", name, enabled))
        if name not in self.tasks:
            return {"ok": False, "error_kind": "unavailable", "error": "no task"}
        self.tasks[name]["enabled"] = bool(enabled)
        return {"ok": True, "error_kind": "", "error": ""}

    def list_tasks(self):
        return sorted(self.tasks)


def item(value=168, stable="port-weekly-soy", title=None):
    return {
        "stable_id": stable, "kind": "news",
        "title": title or f"港口周报大豆到港 {value} 万吨",
        "content": f"本周大豆到港为 {value} 万吨。",
        "source": "国家粮油信息中心 / 港口周报",
        "url": "fixture://sample-a/report",
        "published_at": "2026-12-21T15:20:00+08:00",
        "indicator": "大豆到港量", "value": value, "unit": "万吨",
        "symbols": ["M0"], "relation": "original",
    }


def make_two(cr, caliber=""):
    src = {"key": "port-weekly", "label": "港口周报"}
    if caliber:
        src["caliber"] = caliber
    a = cr.create_tracking("大豆到港下调会不会继续压豆粕？", objects=["M0"],
                           sources=[src], at="2026-12-18T09:00:00+08:00")
    b = cr.create_tracking("到港下调对油厂压榨的影响？", objects=["M0"],
                           sources=[src], at="2026-12-18T09:00:00+08:00")
    return a, b


def enable_daily(st, tid, at="2026-12-18T09:00:00+08:00", time_of_day="15:30"):
    return st.set_schedule(tid, "daily", time_of_day=time_of_day,
                           timezone="Asia/Shanghai", confirm=True, at=at)


# ---------- 01 把跟踪意图变成可检查的计划 ----------

def test_01_plan_display_confirm_and_readback_before_enabled(store):
    cr = ContinuousResearch(store)
    a, _b = make_two(cr)
    fake = FakeScheduler()
    st = ScheduledTracking(store, scheduler=fake, data_dir="/tmp/tf-data")
    # 未明确确认长期更新，不创建计划
    with pytest.raises(ValueError):
        st.set_schedule(a["id"], "daily", confirm=False)
    assert fake.tasks == {}
    view = enable_daily(st, a["id"])
    assert view["enabled"] is True
    assert view["scheduler_status"] == "registered"
    assert view["frequency"] == "daily" and view["timezone"] == "Asia/Shanghai"
    assert view["objects"] and view["sources"][0]["key"] == "port-weekly"
    assert view["last_success_at"] is None
    assert view["next_run_at"].startswith("2026-12-18T15:30")
    assert view["manual_available"] is True
    # 注册后必须回读才显示已启用；任务命令只跑采集入口（无工作台/模型）
    assert ("readback", view["scheduler_task_name"]) in fake.calls
    cmd = " ".join(fake.tasks[view["scheduler_task_name"]]["command"])
    assert "thesisfolio.tracking_schedule" in cmd and "run-due" in cmd
    assert "workbench" not in cmd and "pi" not in cmd.split("tracking_schedule")[0][-30:]
    # 手动/每周频率与下次运行计算
    assert next_run_at("weekly", "09:00", 0, "Asia/Shanghai",
                       "2026-12-18T10:00:00+08:00").startswith("2026-12-21T09:00")
    assert next_run_at("manual", "09:00", 0, "Asia/Shanghai",
                       "2026-12-18T10:00:00+08:00") is None


def test_01_permission_denied_or_unavailable_keeps_manual(store):
    cr = ContinuousResearch(store)
    a, _b = make_two(cr)
    for kind in ("permission_denied", "unavailable"):
        st = ScheduledTracking(store, scheduler=FakeScheduler(fail_kind=kind))
        view = enable_daily(st, a["id"])
        assert view["enabled"] is False  # 没注册成功不显示已启用
        assert view["scheduler_status"] == kind
        assert view["manual_available"] is True
        assert "手动" in view["note"]
    # 手动检查仍可用
    r = cr.check_once(a["id"], {"port-weekly": lambda: [item()]},
                      at="2026-12-21T16:00:00+08:00")
    assert r["new_count"] == 1


def test_01_upgrade_does_not_auto_open_old_subscriptions(store):
    mon = store.add_monitor({"title": "旧豆粕监控", "symbols": ["M0"]})
    cr = ContinuousResearch(store)
    a, b = make_two(cr)
    fake = FakeScheduler()
    st = ScheduledTracking(store, scheduler=fake)
    enable_daily(st, a["id"])  # 只有 a 已确认启用；b 手动、旧监控未启用
    report = st.maintenance("upgrade", at="2026-12-19T09:00:00+08:00")
    assert report["reregistered"] == [a["id"]]
    assert b["id"] not in report["reregistered"]
    assert len(fake.tasks) == 1
    assert cr.list_legacy_monitors()[0]["background_enabled"] is False
    assert st.get_schedule(b["id"])["enabled"] is False


# ---------- 02 共用一次采集，处理重复与修订 ----------

def test_02_two_trackings_share_one_fetch_each_own_read_state(store):
    cr = ContinuousResearch(store)
    a, b = make_two(cr)
    st = ScheduledTracking(store, scheduler=FakeScheduler())
    enable_daily(st, a["id"]); enable_daily(st, b["id"])
    calls = []

    def fetch(spec):
        calls.append(spec)
        return [item()]

    r = st.run_due({"port-weekly": fetch}, at="2026-12-21T15:30:00+08:00")
    assert r["request_count"] == 1 and len(calls) == 1  # 真实请求只一次
    assert calls[0]["source_key"] == "port-weekly"
    assert r["stored_new_count"] == 1  # 落库只一份事实
    assert r["trackings"][a["id"]]["new_count"] == 1
    assert r["trackings"][b["id"]]["new_count"] == 0
    assert len(cr.get_tracking(a["id"])["materials"]) == 1
    assert len(cr.get_tracking(b["id"])["materials"]) == 1
    # 各自阅读状态互不影响
    cr.mark_read(a["id"], at="2026-12-21T16:00:00+08:00")
    assert cr.get_tracking(b["id"])["last_read_at"] is None
    # 重复启动（同一时点再跑）：已无到期项，零请求零新增
    r2 = st.run_due({"port-weekly": fetch}, at="2026-12-21T15:30:00+08:00")
    assert r2["request_count"] == 0 and len(calls) == 1
    # 修订只追加一个版本，分发到两个问题
    rev = item(172, title="港口周报大豆到港修订 172 万吨")
    rev["relation"] = "correction"
    r3 = st.run_collection({"port-weekly": lambda spec: [rev]},
                           tracking_ids=[a["id"], b["id"]],
                           at="2026-12-22T15:30:00+08:00", trigger="manual")
    assert r3["request_count"] == 1 and r3["stored_new_count"] == 1
    assert len(cr.get_tracking(a["id"])["materials"]) == 2
    assert len(cr.get_tracking(b["id"])["materials"]) == 2


def test_02_different_caliber_not_merged_and_rate_limit_deferred(store):
    cr = ContinuousResearch(store)
    a = cr.create_tracking("问题甲", objects=["M0"], at="2026-12-18T09:00:00+08:00",
                           sources=[{"key": "port-weekly", "caliber": "arrival"}])
    b = cr.create_tracking("问题乙", objects=["M0"], at="2026-12-18T09:00:00+08:00",
                           sources=[{"key": "port-weekly", "caliber": "stock"}])
    st = ScheduledTracking(store, scheduler=FakeScheduler())
    calls = []
    caps = {"port-weekly": {"min_interval_seconds": 3600}}
    r = st.run_collection(
        {"port-weekly": lambda spec: calls.append(spec["caliber"]) or [item(stable=f"s-{spec['caliber']}")]},
        tracking_ids=[a["id"], b["id"]], at="2026-12-21T15:30:00+08:00",
        source_capabilities=caps)
    assert sorted(calls) == ["arrival", "stock"] and r["request_count"] == 2
    # 限流间隔内再次采集：不发请求，明确推迟
    r2 = st.run_collection(
        {"port-weekly": lambda spec: calls.append("x") or []},
        tracking_ids=[a["id"]], at="2026-12-21T15:40:00+08:00",
        source_capabilities=caps)
    assert r2["request_count"] == 0
    assert r2["runs"][0]["status"] == "deferred_rate_limited"
    assert r2["runs"][0]["next_allowed_at"].startswith("2026-12-21T16:30")


def test_02_simultaneous_and_interrupted_run_no_duplicate(store):
    cr = ContinuousResearch(store)
    a, b = make_two(cr)
    st = ScheduledTracking(store, scheduler=FakeScheduler())
    inner = {}

    def fetch(spec):
        # 手动与定时同时执行：内层重复启动被锁挡住，不发第二次请求
        inner["r"] = st.run_collection(
            {"port-weekly": lambda s: [item()]}, tracking_ids=[b["id"]],
            at="2026-12-21T15:30:00+08:00", trigger="manual")
        return [item()]

    r = st.run_collection({"port-weekly": fetch}, tracking_ids=[a["id"], b["id"]],
                          at="2026-12-21T15:30:00+08:00")
    assert inner["r"]["request_count"] == 0
    assert inner["r"]["runs"][0]["status"] == "already_running"
    assert r["request_count"] == 1 and r["stored_new_count"] == 1

    # 进程意外退出：留下一条 running + 过期锁，下一轮接管且不重复入库
    store.conn.execute(
        "INSERT INTO collection_run(id,source_key,caliber,status,started_at,"
        "request_count,attempts) VALUES('COL-9999','port-weekly','','running',"
        "'2026-12-22T15:30:00+08:00',1,1)")
    store.conn.execute(
        "INSERT INTO collection_lock(lock_key,run_id,acquired_at,expires_at) "
        "VALUES('port-weekly|','COL-9999','2026-12-22T15:30:00+08:00',"
        "'2026-12-22T15:31:00+08:00')")
    store.conn.commit()
    r2 = st.run_collection({"port-weekly": lambda spec: [item()]},
                           tracking_ids=[a["id"], b["id"]],
                           at="2026-12-22T16:00:00+08:00")
    assert r2["stored_new_count"] == 0  # 重试同批材料零重复
    row = store._one("SELECT status FROM collection_run WHERE id='COL-9999'")
    assert row["status"] == "interrupted"
    assert len(cr.get_tracking(a["id"])["materials"]) == 1


# ---------- 03 离线、补采和无法补齐的空窗 ----------

def test_03_timeout_finite_retry_then_success_and_no_new_records_success(store):
    cr = ContinuousResearch(store)
    a, _b = make_two(cr)
    st = ScheduledTracking(store, scheduler=FakeScheduler())
    enable_daily(st, a["id"])
    attempts = {"n": 0}
    sleeps = []

    def flaky(spec):
        attempts["n"] += 1
        if attempts["n"] < 3:
            raise FetchTimeout("read timed out")
        return [item()]

    r = st.run_due({"port-weekly": flaky}, at="2026-12-21T15:30:00+08:00",
                   max_retries=2, sleep=sleeps.append)
    assert attempts["n"] == 3 and r["request_count"] == 3
    assert len(sleeps) == 2  # 有限重试，间隔可注入（离线不真睡）
    assert r["runs"][0]["status"] == "success"
    assert r["trackings"][a["id"]]["last_success_at"].startswith("2026-12-21T15:30")
    # 没有新资料也记录成功检查并推进上次成功
    r2 = st.run_collection({"port-weekly": lambda spec: []},
                           tracking_ids=[a["id"]],
                           at="2026-12-22T15:30:00+08:00", trigger="manual")
    assert r2["runs"][0]["status"] == "success" and r2["stored_new_count"] == 0
    assert st.get_schedule(a["id"])["last_success_at"].startswith("2026-12-22T15:30")
    checks = cr.get_tracking(a["id"])["checks"]
    assert checks[0]["status"] == "success"


def test_03_offline_gap_then_recovery_backfills_without_skipping(store):
    cr = ContinuousResearch(store)
    a, b = make_two(cr)
    st = ScheduledTracking(store, scheduler=FakeScheduler())
    enable_daily(st, a["id"]); enable_daily(st, b["id"])
    ok = st.run_due({"port-weekly": lambda spec: [item(180, stable="w1")]},
                    at="2026-12-18T15:30:00+08:00")
    assert ok["stored_new_count"] == 1
    # 断网：有限重试后失败，不推进上次成功，留下可补采缺口
    def offline(spec):
        raise FetchOffline("network unreachable api_key=should-not-leak")
    r = st.run_due({"port-weekly": offline}, at="2026-12-19T15:30:00+08:00",
                   max_retries=1, sleep=lambda s: None)
    assert r["request_count"] == 2  # 1 次 + 1 次重试，到顶停
    assert r["runs"][0]["status"] == "failed"
    assert r["runs"][0]["error_kind"] == "offline"
    assert "should-not-leak" not in json.dumps(r, ensure_ascii=False)
    view = st.get_schedule(a["id"])
    assert view["last_success_at"].startswith("2026-12-18T15:30")  # 未假推进
    assert len(view["gaps"]) == 1 and view["gaps"][0]["fillable"] is True
    assert view["gaps"][0]["gap_start"].startswith("2026-12-18T15:30")
    # 恢复后按上次成功区间补采（spec 带 since），缺口关闭、不重复
    seen = {}
    def backfill(spec):
        seen.update(spec)
        return [item(172, stable="w2"), item(180, stable="w1")]
    r2 = st.run_collection({"port-weekly": backfill},
                           tracking_ids=[a["id"], b["id"]],
                           at="2026-12-21T15:30:00+08:00", trigger="manual")
    assert seen["since"].startswith("2026-12-18T15:30")
    assert seen["until"].startswith("2026-12-21T15:30")
    assert r2["stored_new_count"] == 1  # w1 已有去重，只补 w2
    assert st.get_schedule(a["id"])["gaps"] == []
    assert st.get_schedule(a["id"])["last_success_at"].startswith("2026-12-21T15:30")


def test_03_error_kinds_separate_and_weekend_not_published(store):
    assert classify_error(FetchTimeout("t")) == "timeout"
    assert classify_error(FetchOffline("o")) == "offline"
    assert classify_error(FetchRateLimited("429", retry_after=30)) == "rate_limited"
    assert classify_error(FetchCredentialExpired("401")) == "credential_expired"
    assert classify_error(FetchStructureChanged("schema")) == "structure_changed"
    assert classify_error(TimeoutError("x")) == "timeout"
    assert classify_error(ConnectionError("x")) == "offline"
    assert "secret" not in redact_secrets("token=secret123 Bearer abc.def")

    cr = ContinuousResearch(store)
    a, _b = make_two(cr)
    st = ScheduledTracking(store, scheduler=FakeScheduler())
    enable_daily(st, a["id"])
    st.run_collection({"port-weekly": lambda spec: [item()]},
                      tracking_ids=[a["id"]], at="2026-12-18T15:30:00+08:00")
    # 周末未发布 ≠ 获取失败：不建缺口、不标失败、单独显示
    def unpublished(spec):
        raise FetchNotPublished("周末未发布")
    r = st.run_collection({"port-weekly": unpublished}, tracking_ids=[a["id"]],
                          at="2026-12-19T15:30:00+08:00", trigger="manual")
    assert r["runs"][0]["status"] == "not_published"
    assert "未发布" in r["runs"][0]["display"]
    assert st.get_schedule(a["id"])["gaps"] == []
    # 凭据过期/结构变化不盲目重试，原因保留
    for exc, kind in [(FetchCredentialExpired("凭据过期"), "credential_expired"),
                      (FetchStructureChanged("字段变了"), "structure_changed")]:
        calls = {"n": 0}
        def bad(spec, exc=exc, calls=calls):
            calls["n"] += 1
            raise exc
        r = st.run_collection({"port-weekly": bad}, tracking_ids=[a["id"]],
                              at="2026-12-20T15:30:00+08:00", trigger="manual",
                              max_retries=3, sleep=lambda s: None)
        assert calls["n"] == 1 and r["runs"][0]["error_kind"] == kind


def test_03_unfillable_gap_marked_not_faked_continuous(store):
    cr = ContinuousResearch(store)
    a = cr.create_tracking("周报问题", objects=["M0"], sources=["port-weekly"],
                           at="2026-12-01T09:00:00+08:00")
    st = ScheduledTracking(store, scheduler=FakeScheduler())
    st.set_schedule(a["id"], "weekly", time_of_day="15:30", weekday=0,
                    confirm=True, at="2026-12-01T09:00:00+08:00")
    st.run_collection({"port-weekly": lambda spec: [item(180, stable="w1")]},
                      tracking_ids=[a["id"]], at="2026-12-07T15:30:00+08:00")
    # 关机两周后恢复，上游不能补采历史：标空窗，只取当前，不假造连续
    r = st.run_collection(
        {"port-weekly": lambda spec: [item(168, stable="w4")]},
        tracking_ids=[a["id"]], at="2026-12-21T15:30:00+08:00",
        trigger="manual",
        source_capabilities={"port-weekly": {"backfill": False}})
    gaps = st.get_schedule(a["id"])["gaps"]
    assert len(gaps) == 1 and gaps[0]["fillable"] is False
    assert gaps[0]["gap_start"].startswith("2026-12-07T15:30")
    assert "无法补齐" in gaps[0]["display"]
    assert r["stored_new_count"] == 1


# ---------- 04 停止与维护路径 ----------

def test_04_pause_single_all_resume_immediate(store):
    cr = ContinuousResearch(store)
    a, b = make_two(cr)
    fake = FakeScheduler()
    st = ScheduledTracking(store, scheduler=fake)
    enable_daily(st, a["id"]); enable_daily(st, b["id"])
    st.pause_schedule(a["id"], at="2026-12-18T10:00:00+08:00")
    calls = []
    r = st.run_due({"port-weekly": lambda spec: calls.append(1) or [item()]},
                   at="2026-12-18T15:30:00+08:00")
    assert list(r["trackings"]) == [b["id"]]  # 暂停单项不跑，另一项照常
    # 暂停期间仍可立即检查
    r2 = st.immediate_check(a["id"], {"port-weekly": lambda spec: [item()]},
                            at="2026-12-18T16:00:00+08:00")
    assert r2["stored_new_count"] == 0  # 已由 b 落库，去重关联
    assert len(cr.get_tracking(a["id"])["materials"]) == 1
    # 暂停全部 → 到期零请求；恢复全部后继续
    st.pause_all(at="2026-12-18T17:00:00+08:00")
    r3 = st.run_due({"port-weekly": lambda spec: calls.append(1) or []},
                    at="2026-12-19T15:30:00+08:00")
    assert r3["request_count"] == 0
    st.resume_all(at="2026-12-19T16:00:00+08:00")
    assert st.get_schedule(a["id"])["enabled"] is True
    r4 = st.run_due({"port-weekly": lambda spec: []},
                    at="2026-12-19T16:05:00+08:00")
    assert r4["request_count"] == 1  # 两项共用一源，恢复后补跑一次


def test_04_disable_source_marks_affected_keeps_materials(store):
    cr = ContinuousResearch(store)
    a, b = make_two(cr)
    st = ScheduledTracking(store, scheduler=FakeScheduler())
    enable_daily(st, a["id"]); enable_daily(st, b["id"])
    st.run_due({"port-weekly": lambda spec: [item()]},
               at="2026-12-18T15:30:00+08:00")
    out = st.disable_source("port-weekly", reason="来源停更核查中",
                            at="2026-12-19T09:00:00+08:00")
    assert sorted(out["affected_tracking_ids"]) == sorted([a["id"], b["id"]])
    view = st.get_schedule(a["id"])
    assert view["affected_sources"][0]["key"] == "port-weekly"
    assert "停更" in view["affected_sources"][0]["reason"]
    assert len(cr.get_tracking(a["id"])["materials"]) == 1  # 旧资料保留
    r = st.run_collection({"port-weekly": lambda spec: [item(1, stable="x")]},
                          tracking_ids=[a["id"]],
                          at="2026-12-19T15:30:00+08:00", trigger="manual")
    assert r["request_count"] == 0
    assert r["runs"][0]["status"] == "source_disabled"
    st.enable_source("port-weekly", at="2026-12-20T09:00:00+08:00")
    assert st.get_schedule(a["id"])["affected_sources"] == []


def test_04_maintenance_data_dir_uninstall_and_task_xml(store):
    cr = ContinuousResearch(store)
    a, b = make_two(cr)
    fake = FakeScheduler()
    st = ScheduledTracking(store, scheduler=fake, data_dir="/old/data")
    va = enable_daily(st, a["id"])
    # 修改数据目录：只重注册已启用计划，命令指向新目录
    report = st.maintenance("data_dir_change", data_dir="/new/data",
                            at="2026-12-19T09:00:00+08:00")
    assert report["reregistered"] == [a["id"]]
    cmd = " ".join(fake.tasks[va["scheduler_task_name"]]["command"])
    assert "/new/data" in cmd
    # 卸载：移除本应用全部任务，保留资料与历史，回到手动
    report = st.maintenance("uninstall", at="2026-12-20T09:00:00+08:00")
    assert fake.tasks == {}
    assert report["removed_tasks"] == [va["scheduler_task_name"]]
    assert st.get_schedule(a["id"])["enabled"] is False
    assert cr.get_tracking(a["id"])["question"]  # 历史保留
    # 任务 XML：错过运行补跑、重复实例忽略、失败有限重启、最低权限
    xml = build_task_xml(["python.exe", "-m", "thesisfolio.tracking_schedule",
                          "run-due", "--data-dir", "D:\\data"],
                         "daily", "15:30", 0)
    assert "<StartWhenAvailable>true</StartWhenAvailable>" in xml
    assert "<MultipleInstancesPolicy>IgnoreNew</MultipleInstancesPolicy>" in xml
    assert "<RunLevel>LeastPrivilege</RunLevel>" in xml
    assert "15:30" in xml and "tracking_schedule" in xml


def test_04_windows_backend_schtasks_args_and_permission(store):
    seen = []

    def runner(args):
        seen.append(args)
        if "/Query" in args:
            return 0, ('<?xml version="1.0"?><Task><Actions><Exec>'
                       '<Command>python.exe</Command><Arguments>-m '
                       'thesisfolio.tracking_schedule run-due</Arguments>'
                       '</Exec></Actions><Settings><Enabled>true</Enabled>'
                       '</Settings></Task>'), ""
        return 0, "SUCCESS", ""

    backend = WindowsSchtasksBackend(runner=runner, platform="win32")
    out = backend.register("thesisfolio-tracking-TRK-0001",
                           ["python.exe", "-m", "thesisfolio.tracking_schedule",
                            "run-due"], "daily", "15:30", 0)
    assert out["ok"] is True
    assert seen[0][0] == "schtasks" and "/Create" in seen[0]
    back = backend.readback("thesisfolio-tracking-TRK-0001")
    assert back["enabled"] is True
    assert "tracking_schedule" in " ".join(back["command"])
    # 非 Windows / 权限不足如实分类，不假装已启用
    denied = WindowsSchtasksBackend(
        runner=lambda args: (1, "", "ERROR: Access is denied."),
        platform="win32")
    out = denied.register("x", ["python"], "daily", "09:00", 0)
    assert out["ok"] is False and out["error_kind"] == "permission_denied"
    linux = WindowsSchtasksBackend(runner=runner, platform="linux")
    out = linux.register("x", ["python"], "daily", "09:00", 0)
    assert out["ok"] is False and out["error_kind"] == "unavailable"


def test_acceptance_sequence_normal_timeout_offline_recover_pause(store):
    """验收串联：两项复用一源，正常→超时→断网→恢复→暂停/恢复。"""
    cr = ContinuousResearch(store)
    a, b = make_two(cr)
    st = ScheduledTracking(store, scheduler=FakeScheduler())
    enable_daily(st, a["id"]); enable_daily(st, b["id"])
    total_requests = 0
    # 正常
    r = st.run_due({"port-weekly": lambda spec: [item(180, stable="w1")]},
                   at="2026-12-18T15:30:00+08:00")
    total_requests += r["request_count"]
    assert (r["request_count"], r["stored_new_count"]) == (1, 1)
    # 超时（重试到顶仍失败）
    def timeout(spec):
        raise FetchTimeout("timed out")
    r = st.run_due({"port-weekly": timeout}, at="2026-12-19T15:30:00+08:00",
                   max_retries=1, sleep=lambda s: None)
    total_requests += r["request_count"]
    assert r["runs"][0]["error_kind"] == "timeout"
    assert st.get_schedule(a["id"])["last_success_at"].startswith("2026-12-18")
    # 断网恢复补采
    r = st.run_due({"port-weekly": lambda spec: [item(172, stable="w2")]},
                   at="2026-12-20T15:30:00+08:00")
    total_requests += r["request_count"]
    assert r["stored_new_count"] == 1
    assert st.get_schedule(a["id"])["gaps"] == []
    assert len(cr.get_tracking(a["id"])["materials"]) == 2
    assert len(cr.get_tracking(b["id"])["materials"]) == 2
    # 暂停与恢复
    st.pause_all(at="2026-12-20T16:00:00+08:00")
    r = st.run_due({"port-weekly": lambda spec: [item(1, stable="x")]},
                   at="2026-12-21T15:30:00+08:00")
    assert r["request_count"] == 0
    st.resume_all(at="2026-12-21T16:00:00+08:00")
    r = st.run_due({"port-weekly": lambda spec: [item(168, stable="w3")]},
                   at="2026-12-21T16:05:00+08:00")
    total_requests += r["request_count"]
    assert r["stored_new_count"] == 1
    assert total_requests == 1 + 2 + 1 + 1
    assert store.schema_version() == 9


def test_version_synced_current_051_file():
    assert (ROOT / "VERSION").read_text().strip() == "1.0.0"
    assert 'version = "1.0.0"' in (ROOT / "pyproject.toml").read_text(encoding="utf-8")
    assert '__version__ = "1.0.0"' in (ROOT / "thesisfolio/__init__.py").read_text(encoding="utf-8")
    assert json.loads((ROOT / "pi/thesisfolio/package.json").read_text(encoding="utf-8"))["version"] == "1.0.0"
    assert "version: 1.0.0" in (ROOT / "CITATION.cff").read_text(encoding="utf-8")
    assert '#define MyAppVersion "1.0.0"' in (ROOT / "installer/thesisfolio.iss").read_text(encoding="utf-8-sig")
    assert "## [1.0.0]" in (ROOT / "CHANGELOG.md").read_text(encoding="utf-8")
    assert "version-1.0.0" in (ROOT / "README.md").read_text(encoding="utf-8")
    assert "Version: 1.0.0" in (ROOT / "llms.txt").read_text(encoding="utf-8")


def test_02_zero_arg_fetcher_with_captured_default_not_passed_spec(store):
    # CLI/工作台手动导入用 lambda v=items: ... 零参取数，不能误传 spec
    cr = ContinuousResearch(store)
    a, _b = make_two(cr)
    st = ScheduledTracking(store, scheduler=FakeScheduler())
    items = [item()]
    r = st.immediate_check(
        a["id"], {"port-weekly": lambda v=items: list(v)},
        at="2026-12-21T15:30:00+08:00")
    assert r["request_count"] == 1 and r["stored_new_count"] == 1
