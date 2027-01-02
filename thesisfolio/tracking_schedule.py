"""v0.5.1 关闭工作台也能更新，失败可以补采。

只调度 v0.5.0 已验收的单次检查（ContinuousResearch.check_once）：
- 01 计划可检查：对象/来源/频率（手动/每日/每周）/时区/上次成功/下次
  运行；明确确认长期更新后才创建或改变计划；优先 Windows 系统计划任务，
  注册成功且能回读才显示已启用；权限不足或不可用时保留手动检查；
  升级不自动打开旧订阅（只重注册已确认启用的计划）。
- 02 共用一次采集：同源+口径+时间范围合并读取，遵守来源最小间隔与
  限流；先经 check_once 保存原件/版本并分发到各问题，再推进共用采集
  进度；手动与定时同时执行靠来源锁挡住重复启动，进程中断留下
  interrupted 记录、过期锁可接管，写入重试靠稳定 ID 去重不重复入库。
- 03 离线与补采：断网/超时/限流/凭据过期/结构变化分开分类，前三者
  有限重试；失败不推进上次成功、不跳过未落库区间，恢复后按上次成功
  区间补采；上游不能补采时标无法补齐的空窗，不假造连续历史；周末
  未发布与获取失败分开显示；没有新资料也记录成功检查。
- 04 停止与维护：暂停单项/全部、恢复、立即检查；停用来源标出受影响
  跟踪项并保留旧资料与故障原因；升级/改数据目录只重注册已启用计划，
  卸载移除本应用全部计划任务；后台入口只做授权的读取与写入，不加载
  工作台/模型等用户交互工具，日志与错误信息不存密钥（统一脱敏）。

边界：不新建常驻 Agent 或云端依赖；电脑关机期间不承诺在线采集，
开机/唤醒后由计划任务的 StartWhenAvailable 补跑并按上游能力补采。
Windows 任务以当前用户登录时运行（InteractiveToken、LeastPrivilege），
不保存密码、不要求管理员权限；未登录/关机时不运行，如实保留缺口。
"""
from __future__ import annotations

import argparse
import inspect
import json
import os
import re
import shlex
import subprocess
import sys
import tempfile
import time as _time
import xml.etree.ElementTree as ET
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any, Callable, Mapping
from xml.sax.saxutils import escape as _xml_escape

from .research_store import ResearchStore, normalize_dt, now_iso
from .tracking import ContinuousResearch

FREQUENCIES = ("manual", "daily", "weekly")
TASK_PREFIX = "thesisfolio-tracking-"
ERROR_KINDS = ("timeout", "offline", "rate_limited", "credential_expired",
               "structure_changed", "not_published", "unwired", "fetch_failed")
ERROR_LABELS = {
    "timeout": "获取超时", "offline": "断网或无法连接",
    "rate_limited": "来源限流", "credential_expired": "凭据过期",
    "structure_changed": "来源结构变化", "not_published": "尚未发布",
    "unwired": "来源尚未接通自动取数", "fetch_failed": "获取失败",
}
RETRYABLE = ("timeout", "offline", "rate_limited")
WEEKDAYS = ("Monday", "Tuesday", "Wednesday", "Thursday", "Friday",
            "Saturday", "Sunday")

SCHEMA_V6 = """
CREATE TABLE IF NOT EXISTS tracking_schedule (
    tracking_id TEXT PRIMARY KEY,
    frequency TEXT NOT NULL DEFAULT 'manual',
    time_of_day TEXT NOT NULL DEFAULT '09:00',
    weekday INTEGER NOT NULL DEFAULT 0,
    timezone TEXT NOT NULL DEFAULT 'Asia/Shanghai',
    enabled INTEGER NOT NULL DEFAULT 0,
    paused INTEGER NOT NULL DEFAULT 0,
    confirmed_at TEXT,
    scheduler_task_name TEXT,
    scheduler_status TEXT NOT NULL DEFAULT 'manual_only',
    scheduler_error TEXT,
    last_run_at TEXT,
    next_run_at TEXT,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS source_collection_state (
    source_key TEXT NOT NULL,
    caliber TEXT NOT NULL DEFAULT '',
    last_success_at TEXT,
    last_checked_at TEXT,
    last_attempt_at TEXT,
    last_error_kind TEXT,
    last_error TEXT,
    next_allowed_at TEXT,
    min_interval_seconds INTEGER NOT NULL DEFAULT 0,
    disabled INTEGER NOT NULL DEFAULT 0,
    disabled_reason TEXT,
    updated_at TEXT,
    PRIMARY KEY (source_key, caliber)
);
CREATE TABLE IF NOT EXISTS collection_run (
    id TEXT PRIMARY KEY,
    source_key TEXT NOT NULL,
    caliber TEXT NOT NULL DEFAULT '',
    trigger TEXT NOT NULL DEFAULT 'scheduled',
    status TEXT NOT NULL DEFAULT 'running',
    error_kind TEXT,
    error TEXT,
    range_start TEXT,
    range_end TEXT,
    tracking_ids_json TEXT,
    request_count INTEGER NOT NULL DEFAULT 0,
    attempts INTEGER NOT NULL DEFAULT 0,
    new_count INTEGER NOT NULL DEFAULT 0,
    deduped INTEGER NOT NULL DEFAULT 0,
    started_at TEXT NOT NULL,
    finished_at TEXT,
    result_json TEXT
);
CREATE TABLE IF NOT EXISTS collection_gap (
    id TEXT PRIMARY KEY,
    source_key TEXT NOT NULL,
    caliber TEXT NOT NULL DEFAULT '',
    gap_start TEXT NOT NULL,
    gap_end TEXT NOT NULL,
    error_kind TEXT,
    reason TEXT,
    fillable INTEGER NOT NULL DEFAULT 1,
    detected_at TEXT NOT NULL,
    resolved_at TEXT
);
CREATE TABLE IF NOT EXISTS collection_lock (
    lock_key TEXT PRIMARY KEY,
    run_id TEXT NOT NULL,
    acquired_at TEXT NOT NULL,
    expires_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_collection_gap_open
    ON collection_gap(source_key, caliber, resolved_at);
"""


# ---------------- 错误分类与脱敏（03/04） ----------------

class FetchError(RuntimeError):
    kind = "fetch_failed"

    def __init__(self, message: str = "", *, retry_after: float | None = None):
        super().__init__(message or self.kind)
        self.retry_after = retry_after


class FetchTimeout(FetchError):
    kind = "timeout"


class FetchOffline(FetchError):
    kind = "offline"


class FetchRateLimited(FetchError):
    kind = "rate_limited"


class FetchCredentialExpired(FetchError):
    kind = "credential_expired"


class FetchStructureChanged(FetchError):
    kind = "structure_changed"


class FetchNotPublished(FetchError):
    kind = "not_published"


_SECRET_RE = re.compile(
    r"(?i)\b(api[_-]?key|access[_-]?token|token|password|passwd|secret|"
    r"authorization|credential)\b\s*[:=]\s*\S+")
_BEARER_RE = re.compile(r"(?i)\bBearer\s+\S+")


def redact_secrets(text: Any) -> str:
    """日志/错误不存密钥：key=value 与 Bearer 一律抹掉。"""
    out = _SECRET_RE.sub(lambda m: f"{m.group(1)}=***", str(text or ""))
    return _BEARER_RE.sub("Bearer ***", out)


def classify_error(exc: BaseException) -> str:
    if isinstance(exc, FetchError):
        return exc.kind
    if isinstance(exc, TimeoutError):
        return "timeout"
    if isinstance(exc, ConnectionError):
        return "offline"
    msg = str(exc).lower()
    if "429" in msg or "rate limit" in msg or "限流" in msg or "too many" in msg:
        return "rate_limited"
    if any(k in msg for k in ("401", "403", "credential", "unauthorized",
                              "凭据", "token expired", "登录过期")):
        return "credential_expired"
    if any(k in msg for k in ("timed out", "timeout", "超时")):
        return "timeout"
    if any(k in msg for k in ("connection", "network", "offline",
                              "unreachable", "断网", "无法连接", "dns")):
        return "offline"
    if any(k in msg for k in ("not published", "未发布", "尚未发布")):
        return "not_published"
    if any(k in msg for k in ("schema", "structure", "结构变化", "字段",
                              "解析失败", "parse")):
        return "structure_changed"
    if "尚未接通" in msg or "unwired" in msg:
        return "unwired"
    return "fetch_failed"


# ---------------- 计划时间（01） ----------------

def _tz(name: str):
    try:
        from zoneinfo import ZoneInfo
        return ZoneInfo(name or "Asia/Shanghai")
    except Exception:
        from .research_store import TZ
        return TZ


def _parse_time_of_day(value: str) -> tuple[int, int]:
    m = re.fullmatch(r"([01]\d|2[0-3]):([0-5]\d)", str(value or "").strip())
    if not m:
        raise ValueError("运行时间须为 HH:MM（24 小时制）")
    return int(m.group(1)), int(m.group(2))


def next_run_at(frequency: str, time_of_day: str, weekday: int,
                timezone: str, after: Any) -> str | None:
    if frequency == "manual":
        return None
    if frequency not in FREQUENCIES:
        raise ValueError(f"频率须为 {FREQUENCIES}")
    hh, mm = _parse_time_of_day(time_of_day)
    tz = _tz(timezone)
    base = datetime.fromisoformat(normalize_dt(after) or now_iso())
    base = base.astimezone(tz)
    cand = base.replace(hour=hh, minute=mm, second=0, microsecond=0)
    if frequency == "daily":
        if cand <= base:
            cand += timedelta(days=1)
    else:
        if not 0 <= int(weekday) <= 6:
            raise ValueError("weekday 须为 0（周一）到 6（周日）")
        delta = (int(weekday) - cand.weekday()) % 7
        cand += timedelta(days=delta)
        if cand <= base:
            cand += timedelta(days=7)
    return cand.isoformat(timespec="seconds")


# ---------------- Windows 计划任务后端（01/04） ----------------

def build_task_xml(command: list[str], frequency: str, time_of_day: str,
                   weekday: int = 0) -> str:
    """schtasks /XML 任务定义：错过补跑、重复忽略、失败有限重启、最低权限。"""
    hh, mm = _parse_time_of_day(time_of_day)
    exe = _xml_escape(str(command[0])) if command else ""
    args = _xml_escape(" ".join(
        f'"{c}"' if (" " in str(c) or "\\" in str(c)) else str(c)
        for c in command[1:]))
    # 2026-01-05 是周一；起始边界日期与星期对齐，时刻即运行时刻
    boundary_date = datetime(2026, 1, 5) + timedelta(days=int(weekday or 0))
    boundary = boundary_date.strftime("%Y-%m-%d") + f"T{hh:02d}:{mm:02d}:00"
    if frequency == "weekly":
        schedule = ("<ScheduleByWeek><WeeksInterval>1</WeeksInterval>"
                    f"<DaysOfWeek><{WEEKDAYS[int(weekday)]} /></DaysOfWeek>"
                    "</ScheduleByWeek>")
    else:
        schedule = ("<ScheduleByDay><DaysInterval>1</DaysInterval>"
                    "</ScheduleByDay>")
    return f"""<?xml version="1.0" encoding="UTF-16"?>
<Task version="1.2" xmlns="http://schemas.microsoft.com/windows/2004/02/mit/task">
  <RegistrationInfo><Description>thesisfolio 持续追踪定时检查（关闭工作台也能更新）</Description></RegistrationInfo>
  <Triggers><CalendarTrigger><StartBoundary>{boundary}</StartBoundary><Enabled>true</Enabled>{schedule}</CalendarTrigger></Triggers>
  <Principals><Principal id="Author"><LogonType>InteractiveToken</LogonType><RunLevel>LeastPrivilege</RunLevel></Principal></Principals>
  <Settings>
    <MultipleInstancesPolicy>IgnoreNew</MultipleInstancesPolicy>
    <StartWhenAvailable>true</StartWhenAvailable>
    <AllowStartOnDemand>true</AllowStartOnDemand>
    <Enabled>true</Enabled>
    <ExecutionTimeLimit>PT1H</ExecutionTimeLimit>
    <RestartOnFailure><Interval>PT5M</Interval><Count>2</Count></RestartOnFailure>
  </Settings>
  <Actions Context="Author"><Exec><Command>{exe}</Command><Arguments>{args}</Arguments></Exec></Actions>
</Task>
"""


def build_schtasks_create_args(task_name: str, xml_path: str) -> list[str]:
    return ["schtasks", "/Create", "/TN", task_name, "/XML", xml_path, "/F"]


def _runner_result(res: Any) -> tuple[int, str, str]:
    if isinstance(res, tuple):
        rc, out, err = (list(res) + ["", ""])[:3]
        return int(rc), str(out or ""), str(err or "")
    return (int(getattr(res, "returncode", 1)),
            str(getattr(res, "stdout", "") or ""),
            str(getattr(res, "stderr", "") or ""))


def _schtasks_error(rc: int, out: str, err: str) -> dict:
    text = redact_secrets((err or out or "").strip())
    low = text.lower()
    kind = ("permission_denied"
            if "access is denied" in low or "拒绝访问" in text or "权限" in text
            else "unavailable")
    return {"ok": False, "error_kind": kind,
            "error": text or f"schtasks exit {rc}"}


class WindowsSchtasksBackend:
    """Windows 系统计划任务；非 Windows 如实报 unavailable，不假装启用。

    runner 可注入以便离线测试；默认 subprocess.run(schtasks ...)。
    不保存密码、不提权：任务只在当前用户登录时以最低权限运行。
    """

    def __init__(self, runner: Callable | None = None,
                 platform: str | None = None):
        self.runner = runner or (lambda args: subprocess.run(
            args, capture_output=True, text=True, timeout=60))
        self.platform = platform or sys.platform

    def _available(self) -> bool:
        return self.platform.startswith("win")

    def _run(self, args: list[str]) -> tuple[int, str, str]:
        try:
            return _runner_result(self.runner(args))
        except Exception as e:  # schtasks 缺失等
            return 1, "", f"{type(e).__name__}: {e}"

    def register(self, name, command, frequency, time_of_day, weekday):
        if not self._available():
            return {"ok": False, "error_kind": "unavailable",
                    "error": "当前不是 Windows，系统计划任务不可用"}
        xml = build_task_xml(list(command), frequency, time_of_day, weekday)
        fd, path = tempfile.mkstemp(suffix=".xml", prefix="thesisfolio-task-")
        try:
            with os.fdopen(fd, "w", encoding="utf-16") as f:
                f.write(xml)
            rc, out, err = self._run(build_schtasks_create_args(name, path))
        finally:
            try:
                os.unlink(path)
            except OSError:
                pass
        if rc != 0:
            return _schtasks_error(rc, out, err)
        return {"ok": True, "error_kind": "", "error": ""}

    def readback(self, name):
        if not self._available():
            return None
        rc, out, _err = self._run(["schtasks", "/Query", "/TN", name, "/XML"])
        if rc != 0 or not out.strip():
            return None
        try:
            root = ET.fromstring(out[out.index("<"):])
        except Exception:
            return None
        ns = {"t": "http://schemas.microsoft.com/windows/2004/02/mit/task"}

        def _text(path):
            el = root.find(path, ns)
            if el is None:  # 无命名空间兜底
                el = root.find(path.replace("t:", ""))
            return (el.text or "").strip() if el is not None else ""

        cmd = _text(".//t:Exec/t:Command")
        args = _text(".//t:Exec/t:Arguments")
        enabled = _text(".//t:Settings/t:Enabled").lower() != "false"
        command = ([cmd] + shlex.split(args, posix=False)) if cmd else []
        command = [c.strip('"') for c in command]
        return {"name": name, "command": command, "enabled": enabled}

    def unregister(self, name):
        if not self._available():
            return {"ok": False, "error_kind": "unavailable",
                    "error": "当前不是 Windows，系统计划任务不可用"}
        rc, out, err = self._run(["schtasks", "/Delete", "/TN", name, "/F"])
        if rc != 0 and "cannot find" not in (err + out).lower() \
                and "找不到" not in (err + out):
            return _schtasks_error(rc, out, err)
        return {"ok": True, "error_kind": "", "error": ""}

    def set_enabled(self, name, enabled):
        if not self._available():
            return {"ok": False, "error_kind": "unavailable",
                    "error": "当前不是 Windows，系统计划任务不可用"}
        rc, out, err = self._run(
            ["schtasks", "/Change", "/TN", name,
             "/ENABLE" if enabled else "/DISABLE"])
        if rc != 0:
            return _schtasks_error(rc, out, err)
        return {"ok": True, "error_kind": "", "error": ""}

    def list_tasks(self):
        if not self._available():
            return []
        rc, out, _err = self._run(["schtasks", "/Query", "/FO", "CSV", "/NH"])
        if rc != 0:
            return []
        names = []
        for line in out.splitlines():
            first = line.split(",")[0].strip().strip('"').lstrip("\\")
            if first:
                names.append(first)
        return names


class _UnavailableScheduler:
    def register(self, *a):
        return {"ok": False, "error_kind": "unavailable",
                "error": "系统计划任务不可用"}

    def readback(self, name):
        return None

    def unregister(self, name):
        return {"ok": True, "error_kind": "", "error": ""}

    def set_enabled(self, name, enabled):
        return {"ok": False, "error_kind": "unavailable",
                "error": "系统计划任务不可用"}

    def list_tasks(self):
        return []


# ---------------- 调度与共用采集 ----------------

class ScheduledTracking:
    def __init__(self, store: ResearchStore, scheduler=None,
                 data_dir: str | Path | None = None,
                 python_exe: str | None = None):
        self.store = store
        self.conn = store.conn
        self.cr = ContinuousResearch(store)
        self.conn.executescript(SCHEMA_V6)
        cols = {r[1] for r in self.conn.execute(
            "PRAGMA table_info(tracking_source)").fetchall()}
        if "caliber" not in cols:
            self.conn.execute(
                "ALTER TABLE tracking_source ADD COLUMN caliber TEXT")
        self.conn.commit()
        self.scheduler = scheduler if scheduler is not None \
            else WindowsSchtasksBackend()
        if data_dir is None:
            from . import paths
            data_dir = paths.data_root()
        self.data_dir = str(data_dir)
        self.python_exe = python_exe or sys.executable

    # ---- 基础 ----
    def _command(self, data_dir: str | None = None) -> list[str]:
        return [self.python_exe, "-m", "thesisfolio.tracking_schedule",
                "run-due", "--data-dir", str(data_dir or self.data_dir)]

    @staticmethod
    def task_name(tid: str) -> str:
        return f"{TASK_PREFIX}{tid}"

    def _schedule_row(self, tid: str) -> dict | None:
        return self.store._one(
            "SELECT * FROM tracking_schedule WHERE tracking_id=?", (tid,))

    def _state(self, source_key: str, caliber: str) -> dict | None:
        return self.store._one(
            "SELECT * FROM source_collection_state "
            "WHERE source_key=? AND caliber=?", (source_key, caliber))

    def _upsert_state(self, source_key: str, caliber: str, **fields) -> None:
        now = fields.pop("updated_at", None) or now_iso()
        cols = ["source_key", "caliber", "updated_at"] + list(fields)
        vals = [source_key, caliber, now] + list(fields.values())
        updates = ", ".join(f"{c}=excluded.{c}" for c in cols[2:])
        self.conn.execute(
            f"INSERT INTO source_collection_state({','.join(cols)}) "
            f"VALUES({','.join('?' * len(cols))}) "
            f"ON CONFLICT(source_key,caliber) DO UPDATE SET {updates}", vals)
        self.conn.commit()

    def _open_gaps(self, source_keys: list[str]) -> list[dict]:
        if not source_keys:
            return []
        marks = ",".join("?" * len(source_keys))
        rows = self.store._rows(
            f"SELECT * FROM collection_gap WHERE resolved_at IS NULL "
            f"AND source_key IN ({marks}) ORDER BY gap_start, id",
            tuple(source_keys))
        out = []
        for g in rows:
            fillable = bool(g["fillable"])
            out.append({
                "id": g["id"], "source_key": g["source_key"],
                "caliber": g.get("caliber") or "",
                "gap_start": g["gap_start"], "gap_end": g["gap_end"],
                "error_kind": g.get("error_kind") or "",
                "reason": g.get("reason") or "", "fillable": fillable,
                "detected_at": g["detected_at"],
                "display": (f"{g['gap_start']} 至 {g['gap_end']} 尚未补齐，"
                            "恢复后按上游能力补采" if fillable else
                            f"{g['gap_start']} 至 {g['gap_end']} 上游无法补齐，"
                            "该空窗不假造连续历史"),
            })
        return out

    # ---- 01 计划 ----
    def get_schedule(self, tid: str) -> dict:
        view = self.cr.get_tracking(tid)
        row = self._schedule_row(tid)
        sources = []
        affected = []
        for s in view["sources"]:
            caliber = s.get("caliber") or ""
            state = self._state(s["key"], caliber) or {}
            entry = {**s, "caliber": caliber,
                     "disabled": bool(state.get("disabled")),
                     "disabled_reason": state.get("disabled_reason") or "",
                     "last_error_kind": state.get("last_error_kind") or ""}
            sources.append(entry)
            if entry["disabled"]:
                affected.append({"key": s["key"], "caliber": caliber,
                                 "reason": entry["disabled_reason"]
                                 or "来源已停用"})
        removed = [{"key": s["key"], "reason": "来源已从该跟踪移除，旧资料保留"}
                   for s in view["source_history"] if s.get("removed_at")]
        base = {
            "tracking_id": tid, "question": view["question"],
            "status": view["status"], "objects": view["objects"],
            "sources": sources, "removed_sources": removed,
            "affected_sources": affected,
            "last_success_at": view.get("last_success_fetch_at"),
            "last_read_at": view.get("last_read_at"),
            "manual_available": True,
            "gaps": self._open_gaps([s["key"] for s in sources]),
        }
        if row is None:
            return {**base, "frequency": "manual", "time_of_day": "09:00",
                    "weekday": 0, "timezone": "Asia/Shanghai",
                    "enabled": False, "registered": False, "paused": False,
                    "scheduler_status": "manual_only",
                    "scheduler_task_name": self.task_name(tid),
                    "next_run_at": None, "last_run_at": None,
                    "note": "手动检查；明确确认长期更新后才创建定时计划。"}
        registered = bool(row["enabled"])
        paused = bool(row["paused"])
        enabled = registered and not paused and row["frequency"] != "manual"
        note = ("已启用：关闭工作台后由系统计划任务定时检查。"
                if enabled else
                "已暂停定时检查，仍可立即检查。" if paused and registered else
                "手动检查；定时计划未启用，可随时手动检查一次。"
                if row["frequency"] == "manual" else
                "定时计划未注册成功，保留手动检查；处理权限/计划任务后可重试启用。")
        return {**base,
                "frequency": row["frequency"],
                "time_of_day": row["time_of_day"],
                "weekday": row["weekday"], "timezone": row["timezone"],
                "enabled": enabled, "registered": registered,
                "paused": paused,
                "scheduler_status": row["scheduler_status"],
                "scheduler_error": row.get("scheduler_error") or "",
                "scheduler_task_name": row.get("scheduler_task_name")
                or self.task_name(tid),
                "next_run_at": row.get("next_run_at") if enabled else None,
                "last_run_at": row.get("last_run_at"),
                "confirmed_at": row.get("confirmed_at"), "note": note}

    def list_schedules(self) -> list[dict]:
        rows = self.store._rows("SELECT id FROM tracking ORDER BY id")
        return [self.get_schedule(r["id"]) for r in rows]

    def _register_and_verify(self, tid: str, frequency: str,
                             time_of_day: str, weekday: int,
                             data_dir: str | None = None) -> dict:
        name = self.task_name(tid)
        out = self.scheduler.register(name, self._command(data_dir),
                                      frequency, time_of_day, weekday)
        if not out.get("ok"):
            return {"ok": False, "error_kind": out.get("error_kind")
                    or "unavailable",
                    "error": redact_secrets(out.get("error") or "")}
        back = self.scheduler.readback(name)
        cmd = " ".join(str(c) for c in (back or {}).get("command") or [])
        if not back or "thesisfolio.tracking_schedule" not in cmd \
                or "run-due" not in cmd:
            return {"ok": False, "error_kind": "unavailable",
                    "error": "计划任务注册后回读不一致，未显示已启用"}
        return {"ok": True, "error_kind": "", "error": ""}

    def set_schedule(self, tid: str, frequency: str, *,
                     time_of_day: str = "09:00", weekday: int = 0,
                     timezone: str = "Asia/Shanghai", confirm: bool = False,
                     at: str = "") -> dict:
        self.cr._require(tid)
        if frequency not in FREQUENCIES:
            raise ValueError(f"频率须为 {FREQUENCIES}")
        _parse_time_of_day(time_of_day)
        if not confirm:
            raise ValueError("明确确认长期更新后才创建或改变计划")
        when = normalize_dt(at) or now_iso()
        name = self.task_name(tid)
        if frequency == "manual":
            self.scheduler.unregister(name)
            self._save_schedule(tid, frequency, time_of_day, weekday,
                                timezone, enabled=0, paused=0,
                                confirmed_at=when, status="manual_only",
                                error="", next_run=None, when=when)
            self._set_check_mode(tid, "manual", when)
            return self.get_schedule(tid)
        result = self._register_and_verify(tid, frequency, time_of_day,
                                           weekday)
        nxt = next_run_at(frequency, time_of_day, weekday, timezone, when)
        if result["ok"]:
            self._save_schedule(tid, frequency, time_of_day, weekday,
                                timezone, enabled=1, paused=0,
                                confirmed_at=when, status="registered",
                                error="", next_run=nxt, when=when)
            self._set_check_mode(tid, "scheduled", when)
        else:
            # 意图保留但不显示已启用，手动检查照常
            self._save_schedule(tid, frequency, time_of_day, weekday,
                                timezone, enabled=0, paused=0,
                                confirmed_at=when,
                                status=result["error_kind"],
                                error=result["error"], next_run=nxt, when=when)
            self._set_check_mode(tid, "manual", when)
        return self.get_schedule(tid)

    def _save_schedule(self, tid, frequency, time_of_day, weekday, timezone,
                       *, enabled, paused, confirmed_at, status, error,
                       next_run, when):
        self.conn.execute(
            "INSERT INTO tracking_schedule(tracking_id,frequency,time_of_day,"
            "weekday,timezone,enabled,paused,confirmed_at,scheduler_task_name,"
            "scheduler_status,scheduler_error,next_run_at,created_at,"
            "updated_at) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?) "
            "ON CONFLICT(tracking_id) DO UPDATE SET frequency=excluded.frequency,"
            "time_of_day=excluded.time_of_day,weekday=excluded.weekday,"
            "timezone=excluded.timezone,enabled=excluded.enabled,"
            "paused=excluded.paused,confirmed_at=excluded.confirmed_at,"
            "scheduler_task_name=excluded.scheduler_task_name,"
            "scheduler_status=excluded.scheduler_status,"
            "scheduler_error=excluded.scheduler_error,"
            "next_run_at=excluded.next_run_at,updated_at=excluded.updated_at",
            (tid, frequency, time_of_day, int(weekday), timezone, enabled,
             paused, confirmed_at, self.task_name(tid), status, error,
             next_run, when, when))
        self.conn.commit()

    def _set_check_mode(self, tid: str, mode: str, when: str) -> None:
        self.conn.execute(
            "UPDATE tracking SET check_mode=?, updated_at=? WHERE id=?",
            (mode, when, tid))
        self.conn.commit()

    def remove_schedule(self, tid: str, *, at: str = "") -> dict:
        self.cr._require(tid)
        self.scheduler.unregister(self.task_name(tid))
        self.conn.execute(
            "DELETE FROM tracking_schedule WHERE tracking_id=?", (tid,))
        self.conn.commit()
        self._set_check_mode(tid, "manual", normalize_dt(at) or now_iso())
        return self.get_schedule(tid)

    # ---- 04 暂停/恢复/立即 ----
    def pause_schedule(self, tid: str, *, at: str = "") -> dict:
        self.cr._require(tid)
        row = self._schedule_row(tid)
        when = normalize_dt(at) or now_iso()
        if row is None:
            self._save_schedule(tid, "manual", "09:00", 0, "Asia/Shanghai",
                                enabled=0, paused=1, confirmed_at=None,
                                status="manual_only", error="",
                                next_run=None, when=when)
        else:
            if row["enabled"]:
                self.scheduler.set_enabled(self.task_name(tid), False)
            self.conn.execute(
                "UPDATE tracking_schedule SET paused=1, updated_at=? "
                "WHERE tracking_id=?", (when, tid))
            self.conn.commit()
        return self.get_schedule(tid)

    def resume_schedule(self, tid: str, *, at: str = "") -> dict:
        self.cr._require(tid)
        row = self._schedule_row(tid)
        when = normalize_dt(at) or now_iso()
        if row is None or row["frequency"] == "manual":
            if row is not None:
                self.conn.execute(
                    "UPDATE tracking_schedule SET paused=0, updated_at=? "
                    "WHERE tracking_id=?", (when, tid))
                self.conn.commit()
            return self.get_schedule(tid)
        if row["enabled"]:
            out = self.scheduler.set_enabled(self.task_name(tid), True)
            back = self.scheduler.readback(self.task_name(tid)) \
                if out.get("ok") else None
            if not out.get("ok") or not back:
                self.conn.execute(
                    "UPDATE tracking_schedule SET scheduler_status=?,"
                    "scheduler_error=?, updated_at=? WHERE tracking_id=?",
                    (out.get("error_kind") or "unavailable",
                     redact_secrets(out.get("error") or "回读失败"),
                     when, tid))
                self.conn.commit()
                return self.get_schedule(tid)
            self.conn.execute(
                "UPDATE tracking_schedule SET paused=0, updated_at=? "
                "WHERE tracking_id=?", (when, tid))
            self.conn.commit()
        else:
            # 此前已确认但注册失败：恢复时重试注册+回读
            return self.set_schedule(
                tid, row["frequency"], time_of_day=row["time_of_day"],
                weekday=row["weekday"], timezone=row["timezone"],
                confirm=True, at=when)
        return self.get_schedule(tid)

    def pause_all(self, *, at: str = "") -> dict:
        ids = [r["tracking_id"] for r in self.store._rows(
            "SELECT tracking_id FROM tracking_schedule "
            "WHERE frequency!='manual' ORDER BY tracking_id")]
        for tid in ids:
            self.pause_schedule(tid, at=at)
        return {"paused": ids}

    def resume_all(self, *, at: str = "") -> dict:
        ids = [r["tracking_id"] for r in self.store._rows(
            "SELECT tracking_id FROM tracking_schedule "
            "WHERE frequency!='manual' AND paused=1 ORDER BY tracking_id")]
        for tid in ids:
            self.resume_schedule(tid, at=at)
        return {"resumed": ids}

    def immediate_check(self, tid: str, fetchers, *, at: str = "",
                        **kw) -> dict:
        return self.run_collection(fetchers, tracking_ids=[tid], at=at,
                                   trigger="immediate", **kw)

    # ---- 04 来源停用 / 维护 ----
    def affected_trackings(self, source_key: str) -> list[str]:
        rows = self.store._rows(
            "SELECT DISTINCT tracking_id FROM tracking_source "
            "WHERE source_key=? AND removed_at IS NULL ORDER BY tracking_id",
            (source_key,))
        return [r["tracking_id"] for r in rows]

    def disable_source(self, source_key: str, *, reason: str = "",
                       caliber: str = "", at: str = "") -> dict:
        when = normalize_dt(at) or now_iso()
        self._upsert_state(source_key, caliber, disabled=1,
                           disabled_reason=reason or "来源已停用",
                           updated_at=when)
        return {"source_key": source_key, "caliber": caliber,
                "disabled": True, "reason": reason or "来源已停用",
                "affected_tracking_ids": self.affected_trackings(source_key),
                "note": "旧资料与故障原因保留，受影响跟踪项已标出。"}

    def enable_source(self, source_key: str, *, caliber: str = "",
                      at: str = "") -> dict:
        when = normalize_dt(at) or now_iso()
        self._upsert_state(source_key, caliber, disabled=0,
                           disabled_reason=None, updated_at=when)
        return {"source_key": source_key, "caliber": caliber,
                "disabled": False,
                "affected_tracking_ids": self.affected_trackings(source_key)}

    def maintenance(self, action: str, *, data_dir: str | None = None,
                    at: str = "") -> dict:
        when = normalize_dt(at) or now_iso()
        if action in ("upgrade", "data_dir_change"):
            if data_dir:
                self.data_dir = str(data_dir)
            rows = self.store._rows(
                "SELECT * FROM tracking_schedule WHERE frequency!='manual' "
                "AND enabled=1 AND confirmed_at IS NOT NULL "
                "ORDER BY tracking_id")
            done, failed = [], []
            for row in rows:
                result = self._register_and_verify(
                    row["tracking_id"], row["frequency"], row["time_of_day"],
                    row["weekday"], data_dir=self.data_dir)
                if result["ok"]:
                    if row["paused"]:
                        self.scheduler.set_enabled(
                            self.task_name(row["tracking_id"]), False)
                    done.append(row["tracking_id"])
                else:
                    self.conn.execute(
                        "UPDATE tracking_schedule SET enabled=0,"
                        "scheduler_status=?,scheduler_error=?,updated_at=? "
                        "WHERE tracking_id=?",
                        (result["error_kind"], result["error"], when,
                         row["tracking_id"]))
                    self.conn.commit()
                    self._set_check_mode(row["tracking_id"], "manual", when)
                    failed.append(row["tracking_id"])
            return {"action": action, "reregistered": done, "failed": failed,
                    "note": "只重注册已确认启用的计划；旧订阅/手动跟踪不自动打开。"}
        if action == "uninstall":
            names = {self.task_name(r["tracking_id"]) for r in
                     self.store._rows("SELECT tracking_id FROM "
                                      "tracking_schedule")}
            try:
                names |= {n for n in self.scheduler.list_tasks()
                          if n.startswith(TASK_PREFIX)}
            except Exception:
                pass
            removed = []
            for name in sorted(names):
                out = self.scheduler.unregister(name)
                if out.get("ok"):
                    removed.append(name)
            self.conn.execute(
                "UPDATE tracking_schedule SET enabled=0,paused=0,"
                "scheduler_status='uninstalled',next_run_at=NULL,"
                "updated_at=?", (when,))
            self.conn.execute(
                "UPDATE tracking SET check_mode='manual',updated_at=? "
                "WHERE check_mode='scheduled'", (when,))
            self.conn.commit()
            return {"action": action, "removed_tasks": removed,
                    "note": "本应用计划任务已移除，恢复手动模式；资料与历史保留。"}
        raise ValueError(f"未知维护动作：{action}")

    # ---- 02/03 共用采集 ----
    def run_due(self, fetchers, *, at: str = "", **kw) -> dict:
        when = normalize_dt(at) or now_iso()
        rows = self.store._rows(
            "SELECT s.tracking_id FROM tracking_schedule s "
            "JOIN tracking t ON t.id=s.tracking_id "
            "WHERE s.frequency!='manual' AND s.enabled=1 AND s.paused=0 "
            "AND t.status='active' AND s.next_run_at IS NOT NULL "
            "AND s.next_run_at<=? ORDER BY s.tracking_id", (when,))
        due = [r["tracking_id"] for r in rows]
        result = self.run_collection(fetchers, tracking_ids=due, at=when,
                                     trigger="scheduled", **kw)
        result["due_tracking_ids"] = due
        # 已实际检查（成功/未发布/失败到顶）的计划推进到下一次；
        # 推迟/重复启动/来源停用保留到期，下轮再试，不跳过区间。
        advance = set()
        for run in result["runs"]:
            if run["status"] in ("success", "not_published", "failed"):
                advance.update(run["tracking_ids"])
        for tid in due:
            row = self._schedule_row(tid)
            if row is None:
                continue
            nxt = row["next_run_at"]
            if tid in advance:
                nxt = next_run_at(row["frequency"], row["time_of_day"],
                                  row["weekday"], row["timezone"], when)
            self.conn.execute(
                "UPDATE tracking_schedule SET last_run_at=?,next_run_at=?,"
                "updated_at=? WHERE tracking_id=?", (when, nxt, when, tid))
        self.conn.commit()
        return result

    def run_collection(self, fetchers: Mapping[str, Any], *,
                       tracking_ids: list[str] | None = None,
                       at: str = "", trigger: str = "scheduled",
                       max_retries: int = 2,
                       sleep: Callable[[float], None] | None = None,
                       source_capabilities: Mapping[str, Mapping] | None = None,
                       lock_ttl_seconds: int = 3600) -> dict:
        when = normalize_dt(at) or now_iso()
        sleep = sleep or _time.sleep
        caps = source_capabilities or {}
        if tracking_ids is None:
            tracking_ids = [r["id"] for r in self.store._rows(
                "SELECT id FROM tracking WHERE status='active' ORDER BY id")]
        trackings_result: dict[str, dict] = {}
        groups: dict[tuple[str, str], dict] = {}
        for tid in tracking_ids:
            view = self.cr.get_tracking(tid)
            if view["status"] != "active":
                trackings_result[tid] = {
                    "status": f"skipped_{view['status']}", "new_count": 0,
                    "deduped": 0,
                    "last_success_at": view.get("last_success_fetch_at")}
                continue
            trackings_result[tid] = {
                "status": "success", "new_count": 0, "deduped": 0,
                "last_success_at": view.get("last_success_fetch_at")}
            for src in view["sources"]:
                caliber = src.get("caliber") or ""
                key = (src["key"], caliber)
                group = groups.setdefault(key, {
                    "source_key": src["key"], "caliber": caliber,
                    "tracking_ids": [], "started_ats": []})
                if tid not in group["tracking_ids"]:
                    group["tracking_ids"].append(tid)
                group["started_ats"].append(view["started_at"])

        runs, gaps_out = [], []
        total_requests = total_new = 0
        for group in groups.values():
            run = self._collect_group(
                group, fetchers or {}, when=when, trigger=trigger,
                max_retries=max_retries, sleep=sleep,
                capability=dict(caps.get(group["source_key"]) or {}),
                lock_ttl_seconds=lock_ttl_seconds)
            runs.append(run)
            total_requests += run["request_count"]
            total_new += run["new_count"]
            if run.get("gap"):
                gaps_out.append(run["gap"])
            for tid in group["tracking_ids"]:
                per = run["per_tracking"].get(tid) or {}
                entry = trackings_result[tid]
                entry["new_count"] += per.get("new_count", 0)
                entry["deduped"] += per.get("deduped", 0)
                if run["status"] != "success":
                    entry["status"] = run["status"]
                entry["last_success_at"] = self.cr.get_tracking(
                    tid).get("last_success_fetch_at")
        return {"trigger": trigger, "checked_at": when,
                "request_count": total_requests,
                "stored_new_count": total_new, "runs": runs,
                "trackings": trackings_result, "gaps": gaps_out}

    def _collect_group(self, group, fetchers, *, when, trigger,
                       max_retries, sleep, capability,
                       lock_ttl_seconds) -> dict:
        source_key, caliber = group["source_key"], group["caliber"]
        tids = group["tracking_ids"]
        state = self._state(source_key, caliber) or {}
        range_start = state.get("last_success_at") or min(group["started_ats"])
        base = {"source_key": source_key, "caliber": caliber,
                "tracking_ids": list(tids), "request_count": 0,
                "attempts": 0, "new_count": 0, "deduped": 0,
                "error_kind": "", "error": "", "gap": None,
                "per_tracking": {t: {"new_count": 0, "deduped": 0}
                                 for t in tids},
                "last_success_at": state.get("last_success_at"),
                "last_checked_at": state.get("last_checked_at"),
                "range_start": range_start, "range_end": when}
        if state.get("disabled"):
            return {**base, "status": "source_disabled",
                    "error_kind": "source_disabled",
                    "error": state.get("disabled_reason") or "来源已停用",
                    "display": f"来源已停用：{state.get('disabled_reason') or ''}"
                               "（旧资料保留）"}
        next_allowed = state.get("next_allowed_at")
        if next_allowed and next_allowed > when:
            return {**base, "status": "deferred_rate_limited",
                    "error_kind": "rate_limited",
                    "next_allowed_at": next_allowed,
                    "display": f"遵守来源限流，推迟到 {next_allowed} 再取"}
        # 来源锁：手动与定时同时执行只跑一个；过期锁=进程中断，可接管
        lock_key = f"{source_key}|{caliber}"
        lock = self.store._one(
            "SELECT * FROM collection_lock WHERE lock_key=?", (lock_key,))
        if lock and lock["expires_at"] > when:
            return {**base, "status": "already_running",
                    "display": "同一来源正在采集，重复启动已忽略"}
        run_id = self.store._next_id("COL", "collection_run")
        if lock:
            self.conn.execute(
                "UPDATE collection_run SET status='interrupted',"
                "finished_at=? WHERE id=? AND status='running'",
                (when, lock["run_id"]))
            self.conn.execute(
                "DELETE FROM collection_lock WHERE lock_key=?", (lock_key,))
        expires = (datetime.fromisoformat(when)
                   + timedelta(seconds=lock_ttl_seconds)).isoformat(
                       timespec="seconds")
        self.conn.execute(
            "INSERT INTO collection_lock(lock_key,run_id,acquired_at,"
            "expires_at) VALUES(?,?,?,?)", (lock_key, run_id, when, expires))
        self.conn.execute(
            "INSERT INTO collection_run(id,source_key,caliber,trigger,status,"
            "range_start,range_end,tracking_ids_json,started_at) "
            "VALUES(?,?,?,?,?,?,?,?,?)",
            (run_id, source_key, caliber, trigger, "running", range_start,
             when, json.dumps(tids), when))
        self.conn.commit()
        try:
            return self._collect_locked(
                base, run_id, fetchers, when=when, trigger=trigger,
                max_retries=max_retries, sleep=sleep,
                capability=capability, state=state)
        finally:
            self.conn.execute(
                "DELETE FROM collection_lock WHERE lock_key=? AND run_id=?",
                (lock_key, run_id))
            self.conn.commit()

    def _finish_run(self, run_id, when, status, *, error_kind="", error="",
                    requests=0, attempts=0, new=0, deduped=0):
        self.conn.execute(
            "UPDATE collection_run SET status=?,error_kind=?,error=?,"
            "request_count=?,attempts=?,new_count=?,deduped=?,finished_at=? "
            "WHERE id=?",
            (status, error_kind or None, redact_secrets(error) or None,
             requests, attempts, new, deduped, when, run_id))
        self.conn.commit()

    def _record_gap(self, source_key, caliber, start, end, kind, reason,
                    fillable, when) -> dict:
        existing = self.store._one(
            "SELECT * FROM collection_gap WHERE source_key=? AND caliber=? "
            "AND gap_start=? AND gap_end=? AND resolved_at IS NULL",
            (source_key, caliber, start, end))
        if existing:
            gid = existing["id"]
        else:
            gid = self.store._next_id("GAP", "collection_gap")
            self.conn.execute(
                "INSERT INTO collection_gap(id,source_key,caliber,gap_start,"
                "gap_end,error_kind,reason,fillable,detected_at) "
                "VALUES(?,?,?,?,?,?,?,?,?)",
                (gid, source_key, caliber, start, end, kind,
                 redact_secrets(reason), 1 if fillable else 0, when))
            self.conn.commit()
        return {"id": gid, "source_key": source_key, "caliber": caliber,
                "gap_start": start, "gap_end": end, "error_kind": kind,
                "reason": redact_secrets(reason), "fillable": bool(fillable),
                "display": (f"{start} 至 {end} 尚未补齐，恢复后补采"
                            if fillable else
                            f"{start} 至 {end} 上游无法补齐，"
                            "该空窗不假造连续历史")}

    def _collect_locked(self, base, run_id, fetchers, *, when, trigger,
                        max_retries, sleep, capability, state) -> dict:
        source_key, caliber, tids = (base["source_key"], base["caliber"],
                                     base["tracking_ids"])
        range_start = base["range_start"]
        backfill = capability.get("backfill")
        min_interval = int(capability.get("min_interval_seconds") or 0)
        # 关机/休眠错过且上游不能补采：先标空窗，再取当前
        unfillable_gap = None
        if backfill is False and state.get("last_success_at"):
            gap_seconds = (datetime.fromisoformat(when)
                           - datetime.fromisoformat(
                               state["last_success_at"])).total_seconds()
            threshold = self._missed_threshold(tids)
            if gap_seconds > threshold:
                unfillable_gap = self._record_gap(
                    source_key, caliber, state["last_success_at"], when,
                    "unfillable", "上游不能补采错过区间", False, when)
        spec = {"source_key": source_key, "caliber": caliber,
                "since": range_start, "until": when,
                "tracking_ids": list(tids), "trigger": trigger}
        fetch = fetchers.get(source_key)
        if fetch is None:
            fetch = fetchers.get((source_key, caliber))
        attempts = requests = 0
        items = None
        last_exc: BaseException | None = None
        while True:
            attempts += 1
            try:
                if fetch is None:
                    raise FetchError(
                        f"来源 {source_key} 尚未接通自动取数，请手动导入材料")
                requests += 1
                raw = self._call_fetcher(fetch, spec)
                if isinstance(raw, Mapping) and \
                        raw.get("status") == "not_published":
                    raise FetchNotPublished(
                        str(raw.get("reason") or "尚未发布"))
                items = list((raw.get("items") if isinstance(raw, Mapping)
                              else raw) or [])
                break
            except BaseException as e:  # 分类后决定重试/停
                last_exc = e
                kind = classify_error(e)
                if kind == "not_published":
                    self._upsert_state(
                        source_key, caliber, last_checked_at=when,
                        last_attempt_at=when, last_error_kind=None,
                        last_error=None, updated_at=when)
                    self._finish_run(run_id, when, "not_published",
                                     error_kind=kind, error=str(e),
                                     requests=requests, attempts=attempts)
                    return {**base, "status": "not_published",
                            "error_kind": kind,
                            "error": redact_secrets(str(e)),
                            "request_count": requests, "attempts": attempts,
                            "last_checked_at": when,
                            "display": "尚未发布（周末/未到发布时间，"
                                       "不是获取失败）"}
                if kind in RETRYABLE and attempts <= max_retries:
                    delay = getattr(e, "retry_after", None)
                    if delay is None:
                        delay = min(2 ** (attempts - 1), 60)
                    sleep(float(delay))
                    continue
                # 失败：不推进上次成功，留下可补采缺口（不跳过区间）
                gap = self._record_gap(
                    source_key, caliber, range_start, when, kind, str(e),
                    backfill is not False, when)
                next_allowed = None
                if kind == "rate_limited":
                    retry_after = getattr(e, "retry_after", None) or 60
                    next_allowed = (datetime.fromisoformat(when)
                                    + timedelta(seconds=float(retry_after))
                                    ).isoformat(timespec="seconds")
                self._upsert_state(
                    source_key, caliber, last_attempt_at=when,
                    last_checked_at=when, last_error_kind=kind,
                    last_error=redact_secrets(str(e)),
                    next_allowed_at=next_allowed, updated_at=when)
                for tid in tids:
                    self.conn.execute(
                        "UPDATE tracking_source SET last_error=? "
                        "WHERE tracking_id=? AND source_key=?",
                        (redact_secrets(str(e)), tid, source_key))
                self.conn.commit()
                self._finish_run(run_id, when, "failed", error_kind=kind,
                                 error=str(e), requests=requests,
                                 attempts=attempts)
                return {**base, "status": "failed", "error_kind": kind,
                        "error": redact_secrets(str(e)),
                        "request_count": requests, "attempts": attempts,
                        "gap": gap, "last_checked_at": when,
                        "display": f"{ERROR_LABELS.get(kind, kind)}："
                                   f"{redact_secrets(str(e))}"}
        # 成功：先保存原件/版本并分发到各问题，再推进共用采集进度
        per_tracking, total_new, total_dedup = {}, 0, 0
        for tid in tids:
            result = self.cr.check_once(
                tid, {source_key: (lambda v=items: list(v))}, at=when)
            per_tracking[tid] = {"new_count": result["new_count"],
                                 "deduped": result["deduped"]}
            total_new += result["new_count"]
            total_dedup += result["deduped"]
        next_allowed = None
        if min_interval > 0:
            next_allowed = (datetime.fromisoformat(when)
                            + timedelta(seconds=min_interval)).isoformat(
                                timespec="seconds")
        self._upsert_state(
            source_key, caliber, last_success_at=when, last_checked_at=when,
            last_attempt_at=when, last_error_kind=None, last_error=None,
            next_allowed_at=next_allowed,
            min_interval_seconds=min_interval, updated_at=when)
        # 补采覆盖到的可补缺口关闭；无法补齐的空窗保留
        self.conn.execute(
            "UPDATE collection_gap SET resolved_at=? WHERE source_key=? "
            "AND caliber=? AND resolved_at IS NULL AND fillable=1 "
            "AND gap_start>=? AND gap_end<=?",
            (when, source_key, caliber, range_start, when))
        self.conn.commit()
        self._finish_run(run_id, when, "success", requests=requests,
                         attempts=attempts, new=total_new,
                         deduped=total_dedup)
        return {**base, "status": "success", "request_count": requests,
                "attempts": attempts, "new_count": total_new,
                "deduped": total_dedup, "per_tracking": per_tracking,
                "last_success_at": when, "last_checked_at": when,
                "gap": unfillable_gap,
                "display": (f"检查成功，新增 {total_new} 条" if total_new
                            else "检查成功，没有新资料")}

    def _missed_threshold(self, tids: list[str]) -> float:
        thresholds = []
        for tid in tids:
            row = self._schedule_row(tid)
            freq = row["frequency"] if row else "manual"
            thresholds.append(8 * 86400 if freq == "weekly" else 36 * 3600)
        return min(thresholds) if thresholds else 36 * 3600

    @staticmethod
    def _call_fetcher(fetch: Any, spec: dict) -> Any:
        if not callable(fetch):
            return list(fetch or [])
        try:
            # 只有必填位置参数（或 *args）才传 spec；带默认值的捕获参数
            # （如 lambda v=items: ...）是零参取数，不能误传 spec。
            params = [p for p in inspect.signature(fetch).parameters.values()
                      if p.kind == p.VAR_POSITIONAL
                      or (p.kind in (p.POSITIONAL_ONLY,
                                     p.POSITIONAL_OR_KEYWORD)
                          and p.default is inspect.Parameter.empty)]
        except (TypeError, ValueError):
            params = [object()]
        return fetch(spec) if params else fetch()


# ---------------- 后台入口（只做授权读取与写入） ----------------

def _default_fetchers(at: str, source_keys: list[str]) -> dict:
    from . import news_feed as nf
    defaults = nf.default_fetchers(at)
    fetchers = {}
    for key in source_keys:
        if key in defaults:
            fetchers[key] = defaults[key]
        else:
            def _unwired(spec, k=key):
                raise FetchError(f"来源 {k} 尚未接通自动取数，请手动导入材料")
            fetchers[key] = _unwired
    return fetchers


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(
        description="thesisfolio 定时采集入口（关闭工作台也能更新；"
                    "不加载工作台/模型，日志不存密钥）")
    ap.add_argument("action", choices=(
        "run-due", "run-one", "list", "set", "pause", "resume",
        "pause-all", "resume-all", "remove", "maintenance",
        "disable-source", "enable-source"))
    ap.add_argument("--tracking-id", default="")
    ap.add_argument("--data-dir", default=None,
                    help="数据根目录（默认 THESISFOLIO_DATA_DIR 或 data/）")
    ap.add_argument("--research-dir", default=None)
    ap.add_argument("--items-file", default=None,
                    help="手动导入材料 JSON（{来源key: [材料...]}），离线补采")
    ap.add_argument("--at", default="")
    ap.add_argument("--frequency", default="daily", choices=FREQUENCIES)
    ap.add_argument("--time", default="09:00", dest="time_of_day")
    ap.add_argument("--weekday", type=int, default=0)
    ap.add_argument("--timezone", default="Asia/Shanghai")
    ap.add_argument("--confirm", action="store_true",
                    help="明确确认长期更新（创建/改变计划必填）")
    ap.add_argument("--maintenance-action", default="upgrade",
                    choices=("upgrade", "data_dir_change", "uninstall"))
    ap.add_argument("--source", default="")
    ap.add_argument("--reason", default="")
    args = ap.parse_args(argv)
    from . import paths
    data_dir = Path(args.data_dir).expanduser() if args.data_dir \
        else paths.data_root()
    research_dir = Path(args.research_dir).expanduser() \
        if args.research_dir else paths.research_root()
    store = ResearchStore(data_dir / "research.db", research_dir)
    try:
        st = ScheduledTracking(store, data_dir=data_dir)
        when = args.at or now_iso()
        if args.action in ("run-due", "run-one"):
            tids = [args.tracking_id] if args.action == "run-one" else None
            if args.items_file:
                items = json.loads(Path(args.items_file).read_text(
                    encoding="utf-8"))
                fetchers = {k: (lambda v=v: list(v or []))
                            for k, v in items.items()}
            else:
                keys = sorted({s["key"] for view in st.list_schedules()
                               for s in view["sources"]})
                fetchers = _default_fetchers(when, keys)
            if args.action == "run-one":
                if not args.tracking_id:
                    raise ValueError("run-one 需要 --tracking-id")
                out = st.immediate_check(args.tracking_id, fetchers, at=when)
            else:
                out = st.run_due(fetchers, at=when)
            print(json.dumps({"ok": True, "collection": out},
                             ensure_ascii=False, indent=2, default=str))
            failed = any(r["status"] == "failed" for r in out["runs"])
            return 1 if failed else 0
        if args.action == "list":
            out = {"schedules": st.list_schedules()}
        elif args.action == "set":
            out = {"schedule": st.set_schedule(
                args.tracking_id, args.frequency,
                time_of_day=args.time_of_day, weekday=args.weekday,
                timezone=args.timezone, confirm=args.confirm, at=when)}
        elif args.action == "pause":
            out = {"schedule": st.pause_schedule(args.tracking_id, at=when)}
        elif args.action == "resume":
            out = {"schedule": st.resume_schedule(args.tracking_id, at=when)}
        elif args.action == "pause-all":
            out = st.pause_all(at=when)
        elif args.action == "resume-all":
            out = st.resume_all(at=when)
        elif args.action == "remove":
            out = {"schedule": st.remove_schedule(args.tracking_id, at=when)}
        elif args.action == "maintenance":
            out = st.maintenance(args.maintenance_action,
                                 data_dir=str(data_dir), at=when)
        elif args.action == "disable-source":
            out = st.disable_source(args.source, reason=args.reason, at=when)
        else:
            out = st.enable_source(args.source, at=when)
        print(json.dumps({"ok": True, **out}, ensure_ascii=False,
                         indent=2, default=str))
        return 0
    except Exception as e:
        print(json.dumps({"ok": False,
                          "error": redact_secrets(f"{type(e).__name__}: {e}")},
                         ensure_ascii=False))
        return 1
    finally:
        store.close()


if __name__ == "__main__":
    sys.exit(main())
