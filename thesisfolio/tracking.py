"""v0.5.0 持续研究第一步：手动检查同一个问题。

- 01 关注落在问题上：追踪保存用户原话、关联对象、来源、开始时间；
  可只留一个开放问题，后续增减标的/来源；同一来源供不同问题复用；
  旧 monitor 只展示原设置，明确确认后才转成手动追踪（不变成后台任务，
  后台调度是 v0.5.1）；暂停/结束保留历史。
- 02 检查一次：工作台与命令行共用 check_once。按来源读新增/修订/撤回，
  稳定资料 ID + 版本落库，成功写入后才推进该源进度；上次成功获取、
  已处理范围、上次阅读三者分开；重复点击/重复导入/中断重试不产生重复
  事实；晚到资料不因发布时间较早而漏掉（不用发布时间水位过滤）。
  关联歧义（仅关键词命中、无标的/事件信号）留给用户或模型判断。
- 03 统一历史截止：分别记录公开时间（published_at）、本机收到时间
  （first_seen_at）、可交易时间（tradable_at）；原始观测期与发布日期
  分别保存；未知发布时间保留未知，不倒推为观测当天。搜索/关联/详情/
  图表/摘要/模型上下文/导出共用同一截止谓词：内容只在收到后可见；
  已公开但本机尚未收到只显示状态占位（无标题/正文/数值），未公开
  完全不出现。回看旧判断不带后续更正、结果或未来信息生成的摘要。
- 04 事实与观点分开：检查结果展示新增原件、数值差异、原判断与未确定
  事项；用户可追加维持/改判理由，也可不表态；模型新解释另存草稿，
  不改写旧观点；更正可对照两个版本，缺失旧版本明确无法复原；
  误关联可解除（保留材料与历史）。
- 05 同一记录与查询入口复用于不同事件与跨会话（见 tests）。
关闭增量检查（暂停/结束）仍能搜索原始资料和历史记录；手动接续不
需要开启后台任务。
"""
from __future__ import annotations

import hashlib
import json
import re
from typing import Any, Callable, Iterable, Mapping

from .research_store import ResearchStore, normalize_dt, now_iso

ORIGIN_KINDS = ("open", "news", "market", "conversation", "record")
TRACKING_STATUSES = ("active", "paused", "ended")
ASSOCIATIONS = ("linked", "ambiguous", "unlinked")
STANCES = ("maintain", "change")
STANCE_LABELS = {"maintain": "维持原判断", "change": "改判"}
STATE_LABELS = {
    "received": "本机已收到",
    "published_not_received": "已经公开，本机尚未收到",
    "not_published": "尚未公开",
    "not_received": "本机尚未收到（发布时间未知）",
}

SCHEMA_V5 = """
CREATE TABLE IF NOT EXISTS tracking (
    id TEXT PRIMARY KEY,
    question_id TEXT,
    question TEXT NOT NULL,
    origin_kind TEXT NOT NULL DEFAULT 'open',
    origin_ref TEXT,
    status TEXT NOT NULL DEFAULT 'active',
    check_mode TEXT NOT NULL DEFAULT 'manual',
    legacy_monitor_id TEXT,
    started_at TEXT NOT NULL,
    ended_at TEXT,
    last_success_fetch_at TEXT,
    last_read_at TEXT,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS tracking_object (
    tracking_id TEXT NOT NULL,
    object_type TEXT NOT NULL DEFAULT 'symbol',
    object_id TEXT NOT NULL,
    label TEXT,
    added_at TEXT NOT NULL,
    removed_at TEXT,
    PRIMARY KEY (tracking_id, object_type, object_id)
);
CREATE TABLE IF NOT EXISTS tracking_source (
    tracking_id TEXT NOT NULL,
    source_key TEXT NOT NULL,
    label TEXT,
    added_at TEXT NOT NULL,
    removed_at TEXT,
    last_success_at TEXT,
    last_error TEXT,
    PRIMARY KEY (tracking_id, source_key)
);
CREATE TABLE IF NOT EXISTS tracking_material (
    tracking_id TEXT NOT NULL,
    observation_id TEXT NOT NULL,
    association TEXT NOT NULL DEFAULT 'linked',
    reason TEXT,
    first_linked_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    PRIMARY KEY (tracking_id, observation_id)
);
CREATE TABLE IF NOT EXISTS tracking_check (
    id TEXT PRIMARY KEY,
    tracking_id TEXT NOT NULL,
    started_at TEXT NOT NULL,
    finished_at TEXT,
    status TEXT NOT NULL DEFAULT 'running',
    new_count INTEGER NOT NULL DEFAULT 0,
    deduped INTEGER NOT NULL DEFAULT 0,
    result_json TEXT
);
CREATE INDEX IF NOT EXISTS idx_tracking_status ON tracking(status);
CREATE INDEX IF NOT EXISTS idx_tracking_material ON tracking_material(tracking_id);
"""


def _norm(value: Any) -> str | None:
    if value is None or str(value).strip() == "":
        return None
    return normalize_dt(value)


def material_state(material: Mapping, cutoff: Any) -> str:
    """统一截止谓词（03）：按公开/收到两时间判定材料在 cutoff 的状态。"""
    cut = _norm(cutoff)
    if cut is None:
        return "received"
    published = _norm(material.get("published_at"))
    received = _norm(material.get("received_at") or material.get("first_seen_at"))
    if published and published > cut:
        return "not_published"
    if received and received <= cut:
        return "received"
    if published and published <= cut:
        return "published_not_received"
    return "not_received"


def apply_cutoff(materials: Iterable[Mapping], cutoff: Any) -> list[dict]:
    """同一截止条件用于搜索/详情/图表/摘要/上下文/导出。

    内容仅在收到后可见；已公开未收到只留状态占位；未公开不出现。
    """
    out = []
    for m in materials:
        state = material_state(m, cutoff)
        if state in ("not_published", "not_received"):
            continue
        if state == "published_not_received":
            out.append({
                "state": state, "state_label": STATE_LABELS[state],
                "source": m.get("source") or "",
                "published_at": _norm(m.get("published_at")),
                "received_at": None,
                "note": "该版本已经公开，但本机在截止时点尚未收到，"
                        "内容与数值不展示，避免后见信息。",
            })
            continue
        out.append({**dict(m), "state": state,
                    "state_label": STATE_LABELS[state]})
    return out


class ContinuousResearch:
    """在 ResearchStore 之上组织持续追踪；判断/草稿复用 decision+link。"""

    def __init__(self, store: ResearchStore):
        self.store = store
        self.conn = store.conn
        from .research_record import SCHEMA_V4
        self.conn.executescript(SCHEMA_V4)
        self.conn.executescript(SCHEMA_V5)
        self.conn.commit()

    # ---------------- 01 创建与维护 ----------------
    def create_tracking(self, question: str, *, origin_kind: str = "open",
                        origin_ref: str = "", objects=None, sources=None,
                        at: str = "", legacy_monitor_id: str = "") -> dict:
        question = (question or "").strip()
        if not question:
            raise ValueError("追踪问题不能为空（至少留一个开放问题）")
        if origin_kind not in ORIGIN_KINDS:
            raise ValueError(f"来源类型须为 {ORIGIN_KINDS}")
        started = _norm(at) or now_iso()
        question_id = None
        if origin_kind == "record" and origin_ref:
            row = self.store._one(
                "SELECT id, question FROM research_question WHERE id=?",
                (origin_ref,))
            if row:
                question_id = row["id"]
        if question_id is None:
            from .research_record import ResearchRecords
            q = ResearchRecords(self.store).freeze_question(question)
            question_id = q["id"]
        tid = self.store._next_id("TRK", "tracking")
        self.conn.execute(
            "INSERT INTO tracking(id,question_id,question,origin_kind,origin_ref,"
            "status,check_mode,legacy_monitor_id,started_at,created_at,updated_at) "
            "VALUES(?,?,?,?,?,'active','manual',?,?,?,?)",
            (tid, question_id, question, origin_kind, origin_ref or None,
             legacy_monitor_id or None, started, started, started))
        self.conn.commit()
        for obj in objects or []:
            self._upsert_object(tid, obj, started)
        for src in sources or []:
            self._upsert_source(tid, src, started)
        self.conn.commit()
        return self.get_tracking(tid)

    @staticmethod
    def _object_fields(obj: Any) -> tuple[str, str, str]:
        if isinstance(obj, Mapping):
            return (str(obj.get("type") or "symbol"),
                    str(obj.get("id") or obj.get("symbol") or ""),
                    str(obj.get("label") or obj.get("name") or ""))
        return ("symbol", str(obj), "")

    @staticmethod
    def _source_fields(src: Any) -> tuple[str, str, str]:
        if isinstance(src, Mapping):
            return (str(src.get("key") or src.get("id") or ""),
                    str(src.get("label") or src.get("name") or ""),
                    str(src.get("caliber") or ""))
        return (str(src), "", "")

    def _upsert_object(self, tid: str, obj: Any, at: str) -> None:
        otype, oid, label = self._object_fields(obj)
        if not oid:
            raise ValueError("关联对象需要 id")
        self.conn.execute(
            "INSERT INTO tracking_object(tracking_id,object_type,object_id,label,"
            "added_at,removed_at) VALUES(?,?,?,?,?,NULL) "
            "ON CONFLICT(tracking_id,object_type,object_id) DO UPDATE SET "
            "label=excluded.label, removed_at=NULL",
            (tid, otype, oid, label or None, at))

    def _upsert_source(self, tid: str, src: Any, at: str) -> None:
        key, label, caliber = self._source_fields(src)
        if not key:
            raise ValueError("来源需要 key")
        cols = {r[1] for r in self.conn.execute(
            "PRAGMA table_info(tracking_source)").fetchall()}
        if "caliber" not in cols:  # schema v6 口径列（旧库兜底）
            self.conn.execute(
                "ALTER TABLE tracking_source ADD COLUMN caliber TEXT")
        self.conn.execute(
            "INSERT INTO tracking_source(tracking_id,source_key,label,added_at,"
            "removed_at,caliber) VALUES(?,?,?,?,NULL,?) "
            "ON CONFLICT(tracking_id,source_key) DO UPDATE SET "
            "label=excluded.label, caliber=excluded.caliber, removed_at=NULL",
            (tid, key, label or None, at, caliber or None))

    def _require(self, tid: str) -> dict:
        row = self.store._one("SELECT * FROM tracking WHERE id=?", (tid,))
        if not row:
            raise ValueError(f"追踪不存在：{tid}")
        return row

    def add_object(self, tid: str, obj: Any, *, at: str = "") -> dict:
        self._require(tid)
        self._upsert_object(tid, obj, _norm(at) or now_iso())
        self.conn.commit()
        return self.get_tracking(tid)

    def remove_object(self, tid: str, object_id: str, *,
                      object_type: str = "symbol", at: str = "") -> dict:
        self._require(tid)
        self.conn.execute(
            "UPDATE tracking_object SET removed_at=? WHERE tracking_id=? "
            "AND object_type=? AND object_id=? AND removed_at IS NULL",
            (_norm(at) or now_iso(), tid, object_type, object_id))
        self.conn.commit()
        return self.get_tracking(tid)

    def add_source(self, tid: str, src: Any, *, at: str = "") -> dict:
        self._require(tid)
        self._upsert_source(tid, src, _norm(at) or now_iso())
        self.conn.commit()
        return self.get_tracking(tid)

    def remove_source(self, tid: str, source_key: str, *, at: str = "") -> dict:
        self._require(tid)
        self.conn.execute(
            "UPDATE tracking_source SET removed_at=? WHERE tracking_id=? "
            "AND source_key=? AND removed_at IS NULL",
            (_norm(at) or now_iso(), tid, source_key))
        self.conn.commit()
        return self.get_tracking(tid)

    def _set_status(self, tid: str, status: str, at: str = "") -> dict:
        self._require(tid)
        when = _norm(at) or now_iso()
        self.conn.execute(
            "UPDATE tracking SET status=?, ended_at=?, updated_at=? WHERE id=?",
            (status, when if status == "ended" else None, when, tid))
        self.conn.commit()
        return self.get_tracking(tid)

    def pause(self, tid: str, *, at: str = "") -> dict:
        return self._set_status(tid, "paused", at)

    def resume(self, tid: str, *, at: str = "") -> dict:
        return self._set_status(tid, "active", at)

    def end(self, tid: str, *, at: str = "") -> dict:
        return self._set_status(tid, "ended", at)

    def mark_read(self, tid: str, *, at: str = "") -> dict:
        self._require(tid)
        self.conn.execute(
            "UPDATE tracking SET last_read_at=?, updated_at=? WHERE id=?",
            (_norm(at) or now_iso(), now_iso(), tid))
        self.conn.commit()
        return self.get_tracking(tid)

    # ---------------- 01 旧监控 ----------------
    def list_legacy_monitors(self) -> list[dict]:
        out = []
        converted = {r["legacy_monitor_id"]: r["id"] for r in self.store._rows(
            "SELECT id, legacy_monitor_id FROM tracking "
            "WHERE legacy_monitor_id IS NOT NULL")}
        for mon in self.store.list_monitors(limit=500):
            payload = mon.get("payload") or {}
            if not isinstance(payload, Mapping):
                payload = {"raw": payload}
            out.append({
                "id": mon["id"], "status": mon.get("status"),
                "settings": dict(payload),
                "background_enabled": False,
                "converted_tracking_id": converted.get(mon["id"], ""),
                "note": "旧监控只展示原设置；明确启用前不变成后台任务。",
            })
        return out

    def enable_legacy_monitor(self, monitor_id: str, *, confirm: bool = False,
                              at: str = "") -> dict:
        if not confirm:
            raise ValueError("旧监控需用户明确确认后才能启用为追踪")
        mon = next((m for m in self.store.list_monitors(limit=500)
                    if m["id"] == monitor_id), None)
        if mon is None:
            raise ValueError(f"旧监控不存在：{monitor_id}")
        existing = self.store._one(
            "SELECT id FROM tracking WHERE legacy_monitor_id=?", (monitor_id,))
        if existing:
            return self.get_tracking(existing["id"])
        payload = mon.get("payload") or {}
        if not isinstance(payload, Mapping):
            payload = {}
        symbols = payload.get("symbols") or (
            [payload["symbol"]] if payload.get("symbol") else [])
        question = str(payload.get("question") or payload.get("title")
                       or payload.get("name") or monitor_id)
        sources = payload.get("sources") or []
        return self.create_tracking(
            question, origin_kind="record", origin_ref=monitor_id,
            objects=[{"type": "symbol", "id": s} for s in symbols],
            sources=sources, at=at, legacy_monitor_id=monitor_id)

    # ---------------- 材料视图 ----------------
    def _material_view(self, row: Mapping) -> dict:
        try:
            meta = json.loads(row.get("metadata_json") or "{}")
        except Exception:
            meta = {}
        track = meta.get("tracking") or {}
        news = meta.get("news") or {}
        published = row.get("published_at")
        return {
            "id": row["id"], "kind": row.get("kind") or "news",
            "stable_id": track.get("stable_id") or news.get("upstream_id")
                         or news.get("canonical_url") or row["id"],
            "version": int(track.get("version") or news.get("version") or 1),
            "relation": track.get("relation") or news.get("relation")
                        or "original",
            "supersedes": track.get("supersedes") or news.get("supersedes")
                          or "",
            "title": row.get("title") or "",
            "content": row.get("content") or "",
            "source": row.get("source") or "",
            "url": row.get("url") or "",
            "published_at": published,
            "published_label": published or "发布时间未知",
            "received_at": row.get("first_seen_at"),
            "first_seen_at": row.get("first_seen_at"),
            "tradable_at": row.get("tradable_at"),
            "occurred_at": row.get("occurred_at"),
            "observed_period": track.get("observed_period") or "",
            "indicator": track.get("indicator") or "",
            "subject": track.get("subject") or "",
            "period": track.get("period") or "",
            "value": track.get("value"),
            "unit": track.get("unit") or "",
            "revision": track.get("revision") or "",
            "symbols": track.get("symbols") or [],
            # 0.6.0 历史对照：合约身份/状态、交易时段与日线结束分开保存
            "contract": track.get("contract") or "",
            "contract_status": track.get("contract_status") or "",
            "session_label": track.get("session_label") or "",
            "close_at": track.get("close_at") or None,
            "source_key": track.get("source_key") or "",
        }

    def _tracking_materials(self, tid: str) -> list[dict]:
        rows = self.store._rows(
            "SELECT o.*, tm.association, tm.reason AS assoc_reason "
            "FROM tracking_material tm JOIN observation o "
            "ON o.id=tm.observation_id WHERE tm.tracking_id=? "
            "ORDER BY COALESCE(o.published_at, o.first_seen_at), o.id", (tid,))
        out = []
        for r in rows:
            view = self._material_view(r)
            view["association"] = r.get("association") or "linked"
            view["association_reason"] = r.get("assoc_reason") or ""
            out.append(view)
        return out

    def _decisions(self, tid: str, relation: str) -> list[dict]:
        rows = self.store._rows(
            "SELECT d.* FROM link l JOIN decision d ON d.id=l.to_id "
            "WHERE l.from_type='tracking' AND l.from_id=? "
            "AND l.to_type='decision' AND l.relation=? "
            "ORDER BY d.decided_at, d.id", (tid, relation))
        out = []
        for i, r in enumerate(rows):
            reason = r.get("reason") or ""
            stance = ""
            if reason.startswith("stance:"):
                stance, _, reason = reason.partition(" ")
                stance = stance.split(":", 1)[1]
            out.append({
                "id": r["id"], "text": r.get("choice") or "",
                "author": r.get("actor") or "user",
                "author_label": {"user": "用户原话", "model": "模型推断"}.get(
                    r.get("actor") or "user", "用户原话"),
                "stance": stance,
                "stance_label": STANCE_LABELS.get(stance, ""),
                "reason": reason, "version": i + 1,
                "created_at": r.get("decided_at") or r.get("created_at"),
            })
        return out

    def get_tracking(self, tid: str, *, as_of: Any = None) -> dict:
        row = self._require(tid)
        objects = self.store._rows(
            "SELECT * FROM tracking_object WHERE tracking_id=? "
            "ORDER BY added_at, object_id", (tid,))
        sources = self.store._rows(
            "SELECT * FROM tracking_source WHERE tracking_id=? "
            "ORDER BY added_at, source_key", (tid,))
        obj_view = [{"type": o["object_type"], "id": o["object_id"],
                     "label": o.get("label") or "",
                     "added_at": o["added_at"],
                     "removed_at": o.get("removed_at")} for o in objects]
        src_view = [{"key": s["source_key"], "label": s.get("label") or "",
                     "caliber": s.get("caliber") or "",
                     "added_at": s["added_at"],
                     "removed_at": s.get("removed_at"),
                     "last_success_at": s.get("last_success_at"),
                     "last_error": s.get("last_error")} for s in sources]
        materials = self._tracking_materials(tid)
        judgments = self._decisions(tid, "judgment")
        drafts = self._decisions(tid, "model_draft")
        cut = _norm(as_of)
        if cut:
            materials = apply_cutoff(
                [m for m in materials if m["association"] != "unlinked"], cut)
            judgments = [j for j in judgments
                         if (j["created_at"] or "") <= cut]
            drafts = [d for d in drafts if (d["created_at"] or "") <= cut]
            obj_view = [o for o in obj_view if o["added_at"] <= cut]
            src_view = [s for s in src_view if s["added_at"] <= cut]
            return {
                "id": row["id"], "question_id": row.get("question_id"),
                "question": row["question"], "origin_kind": row["origin_kind"],
                "origin_ref": row.get("origin_ref") or "",
                "status": row["status"], "check_mode": row["check_mode"],
                "started_at": row["started_at"], "as_of": cut,
                "objects": [o for o in obj_view if not o["removed_at"]
                            or o["removed_at"] > cut],
                "sources": [s for s in src_view if not s["removed_at"]
                            or s["removed_at"] > cut],
                "materials": materials, "judgments": judgments,
                "model_drafts": drafts,
            }
        active_mats = [m for m in materials if m["association"] != "unlinked"]
        return {
            "id": row["id"], "question_id": row.get("question_id"),
            "question": row["question"], "origin_kind": row["origin_kind"],
            "origin_ref": row.get("origin_ref") or "",
            "status": row["status"], "check_mode": row["check_mode"],
            "legacy_monitor_id": row.get("legacy_monitor_id") or "",
            "started_at": row["started_at"], "ended_at": row.get("ended_at"),
            "last_success_fetch_at": row.get("last_success_fetch_at"),
            "last_read_at": row.get("last_read_at"),
            "processed_range": {
                "stable_ids": len({m["stable_id"] for m in active_mats}),
                "versions": len(active_mats),
                "materials": len(active_mats),
            },
            "objects": [o for o in obj_view if not o["removed_at"]],
            "object_history": obj_view,
            "sources": [s for s in src_view if not s["removed_at"]],
            "source_history": src_view,
            "materials": active_mats,
            "material_history": materials,
            "judgments": judgments, "model_drafts": drafts,
            "checks": self.store._rows(
                "SELECT id, started_at, finished_at, status, new_count, "
                "deduped FROM tracking_check WHERE tracking_id=? "
                "ORDER BY started_at DESC, id DESC LIMIT 20", (tid,)),
        }

    def list_trackings(self, status: str | None = None) -> list[dict]:
        rows = self.store._rows(
            "SELECT id FROM tracking WHERE (? IS NULL OR status=?) "
            "ORDER BY updated_at DESC, id DESC", (status, status))
        return [self.get_tracking(r["id"]) for r in rows]

    def as_of_view(self, tid: str, cutoff: Any) -> dict:
        return self.get_tracking(tid, as_of=cutoff)

    # ---------------- 03 同一截止的各入口 ----------------
    def search_materials(self, tid: str, keyword: str = "", *,
                         as_of: Any = None) -> list[dict]:
        view = self.get_tracking(tid, as_of=as_of)
        kw = (keyword or "").strip()
        out = []
        for m in view["materials"]:
            if m.get("state") == "published_not_received":
                if not kw:
                    out.append(m)
                continue
            if kw and kw not in (m.get("title", "") + m.get("content", "")):
                continue
            out.append(m)
        return out

    def chart_points(self, tid: str, *, as_of: Any = None) -> list[dict]:
        view = self.get_tracking(tid, as_of=as_of)
        points = []
        for m in view["materials"]:
            if m.get("state") == "published_not_received":
                continue
            if m.get("value") is None:
                continue
            points.append({
                "value": m["value"], "unit": m.get("unit") or "",
                "indicator": m.get("indicator") or "",
                "revision": m.get("revision") or "",
                "published_at": m.get("published_at"),
                "received_at": m.get("received_at"),
                "tradable_at": m.get("tradable_at"),
                "material_id": m["id"], "stable_id": m["stable_id"],
                "version": m["version"],
            })
        points.sort(key=lambda p: (p["published_at"] or p["received_at"] or "",
                                   p["version"]))
        return points

    def summary(self, tid: str, *, as_of: Any = None) -> dict:
        view = self.get_tracking(tid, as_of=as_of)
        received = [m for m in view["materials"]
                    if m.get("state", "received") == "received"]
        latest = received[-1] if received else None
        return {
            "tracking_id": tid, "question": view["question"],
            "as_of": _norm(as_of), "material_count": len(received),
            "latest_title": latest["title"] if latest else "",
            "latest_value": latest.get("value") if latest else None,
            "latest_unit": latest.get("unit") if latest else "",
            "judgment": (view["judgments"][-1]["text"]
                         if view["judgments"] else ""),
            "note": "摘要只用截止时点本机已收到的材料生成，不带未来信息。",
        }

    def model_context(self, tid: str, *, as_of: Any = None) -> dict:
        view = self.get_tracking(tid, as_of=as_of)
        lines = [f"追踪问题：{view['question']}"]
        for m in view["materials"]:
            if m.get("state") == "published_not_received":
                continue
            lines.append(
                f"- [{m['published_label']}] {m['title']}：{m['content']}"
                f"（来源 {m['source']}，本机收到 {m['received_at']}）")
        for j in view["judgments"]:
            lines.append(f"- 用户判断 v{j['version']}：{j['text']}")
        return {"tracking_id": tid, "as_of": _norm(as_of),
                "context": "\n".join(lines)}

    def export_tracking(self, tid: str, *, as_of: Any = None) -> dict:
        view = self.get_tracking(tid, as_of=as_of)
        lines = [f"# {view['id']} {view['question']}", "",
                 f"- 开始：{view['started_at']}　状态：{view['status']}",
                 f"- 截止：{_norm(as_of) or '当前'}", "", "## 材料", ""]
        for m in view["materials"]:
            if m.get("state") == "published_not_received":
                lines.append(f"- （{m['state_label']}，来源 {m['source']}，"
                             f"公开 {m['published_at']}，内容不展示）")
                continue
            lines += [f"### {m['title']}", "",
                      f"- 公开：{m['published_label']}　本机收到："
                      f"{m['received_at']}　可交易：{m['tradable_at'] or ''}",
                      f"- 观测期：{m['observed_period']}　版本：v{m['version']}"
                      f"　来源：{m['source']}", "", m["content"], ""]
        lines += ["## 用户判断", ""]
        lines += [f"- v{j['version']} {j['created_at']}：{j['text']}"
                  for j in view["judgments"]] or ["- （暂无）"]
        md = "\n".join(lines) + "\n"
        out_dir = self.store.research_dir / "exports" / "tracking"
        out_dir.mkdir(parents=True, exist_ok=True)
        path = out_dir / f"{tid}.md"
        path.write_text(md, encoding="utf-8")
        return {"id": tid, "markdown": md, "path": str(path)}

    # ---------------- 04 判断 / 草稿 / 对照 / 解除 ----------------
    def save_judgment(self, tid: str, text: str, *, at: str = "",
                      author: str = "user") -> dict:
        self._require(tid)
        text = (text or "").strip()
        if not text:
            raise ValueError("判断不能为空")
        dec = self.store.add_decision(
            choice=text, role="judgment", actor=author,
            reason=f"tracking:{tid}", decided_at=_norm(at) or now_iso())
        self.store.add_link("tracking", tid, "decision", dec["id"], "judgment")
        self.conn.commit()
        return self._decisions(tid, "judgment")[-1]

    def record_stance(self, tid: str, stance: str, *, reason: str = "",
                      at: str = "") -> dict:
        if stance not in STANCES:
            raise ValueError(f"表态须为 {STANCES}（不表态则不调用）")
        label = STANCE_LABELS[stance]
        text = f"{label}：{reason}" if reason else label
        dec = self.store.add_decision(
            choice=text, role="judgment", actor="user",
            reason=f"stance:{stance} {reason}".strip(),
            decided_at=_norm(at) or now_iso())
        self.store.add_link("tracking", tid, "decision", dec["id"], "judgment")
        self.conn.commit()
        return self._decisions(tid, "judgment")[-1]

    def save_model_draft(self, tid: str, text: str, *, at: str = "") -> dict:
        self._require(tid)
        text = (text or "").strip()
        if not text:
            raise ValueError("模型草稿不能为空")
        dec = self.store.add_decision(
            choice=text, role="model_draft", actor="model",
            reason=f"tracking:{tid}", decided_at=_norm(at) or now_iso())
        self.store.add_link("tracking", tid, "decision", dec["id"],
                            "model_draft")
        self.conn.commit()
        return self._decisions(tid, "model_draft")[-1]

    def compare_versions(self, material_id: str,
                         other_id: str = "") -> dict:
        row = self.store._one("SELECT * FROM observation WHERE id=?",
                              (material_id,))
        if not row:
            raise ValueError(f"材料不存在：{material_id}")
        current = self._material_view(row)
        prev_id = other_id or current.get("supersedes") or ""
        prev_row = (self.store._one("SELECT * FROM observation WHERE id=?",
                                    (prev_id,)) if prev_id else None)
        if prev_row is None:
            # 同 stable_id 的上一版本
            candidates = [m for m in self._all_materials()
                          if m["stable_id"] == current["stable_id"]
                          and m["version"] < current["version"]]
            if candidates:
                prev = max(candidates, key=lambda m: m["version"])
                prev_row = self.store._one(
                    "SELECT * FROM observation WHERE id=?", (prev["id"],))
        if prev_row is None:
            return {"current": current, "previous": None,
                    "can_restore": False, "delta": None,
                    "note": "缺失旧版本，无法复原更正前内容。"}
        previous = self._material_view(prev_row)
        delta = None
        if current.get("value") is not None and previous.get("value") is not None:
            delta = round(current["value"] - previous["value"], 10)
        return {"current": current, "previous": previous,
                "can_restore": True, "delta": delta,
                "note": "两个版本并存对照，旧版本未被覆盖。"}

    def unlink_material(self, tid: str, material_id: str, *,
                        reason: str = "") -> dict:
        self._require(tid)
        cur = self.conn.execute(
            "UPDATE tracking_material SET association='unlinked', reason=?, "
            "updated_at=? WHERE tracking_id=? AND observation_id=?",
            (reason or "解除误关联", now_iso(), tid, material_id))
        if cur.rowcount == 0:
            raise ValueError(f"材料未关联到该追踪：{material_id}")
        self.conn.commit()
        return {"tracking_id": tid, "material_id": material_id,
                "association": "unlinked", "note": "材料与历史保留。"}

    def resolve_association(self, tid: str, material_id: str, *,
                            linked: bool = True) -> dict:
        self._require(tid)
        assoc = "linked" if linked else "unlinked"
        cur = self.conn.execute(
            "UPDATE tracking_material SET association=?, updated_at=? "
            "WHERE tracking_id=? AND observation_id=?",
            (assoc, now_iso(), tid, material_id))
        if cur.rowcount == 0:
            raise ValueError(f"材料未关联到该追踪：{material_id}")
        self.conn.commit()
        return {"tracking_id": tid, "material_id": material_id,
                "association": assoc}

    # ---------------- 02 检查一次 ----------------
    def _all_materials(self) -> list[dict]:
        return [self._material_view(r) for r in self.store._rows(
            "SELECT * FROM observation ORDER BY id")]

    @staticmethod
    def _stable_id(item: Mapping) -> str:
        for key in ("stable_id", "upstream_id", "original_id",
                    "canonical_url", "url"):
            if item.get(key):
                return str(item[key])
        digest = hashlib.sha256(
            f"{item.get('source') or item.get('publisher') or ''}\x00"
            f"{item.get('title') or ''}".encode("utf-8")).hexdigest()
        return f"hash:{digest[:16]}"

    @staticmethod
    def _digest(item: Mapping) -> str:
        return hashlib.sha256(json.dumps(
            {k: item.get(k) for k in
             ("title", "content", "value", "unit", "relation")},
            ensure_ascii=False, sort_keys=True, default=str,
        ).encode("utf-8")).hexdigest()

    def _association(self, tid: str, question: str, item: Mapping,
                     objects: list[dict]) -> tuple[str, str]:
        explicit = str(item.get("association") or "")
        if explicit in ASSOCIATIONS:
            return explicit, "来源明确标注关联"
        if str(item.get("tracking_id") or "") == tid:
            return "linked", "明确指定该追踪问题"
        symbols = {str(s).upper() for s in
                   (item.get("symbols") or
                    [r.get("symbol") for r in item.get("related") or []
                     if isinstance(r, Mapping) and r.get("symbol")])}
        object_ids = {o["id"].upper() for o in objects}
        if symbols & object_ids:
            return "linked", f"关联标的 {sorted(symbols & object_ids)}"
        if item.get("event_id") and str(item["event_id"]).upper() in object_ids:
            return "linked", "关联事件"
        return "ambiguous", "仅来源/关键词信号，歧义留给用户或模型判断"

    def check_once(self, tid: str,
                   fetchers: Mapping[str, Callable[[], list[dict]] | list[dict]],
                   *, at: str = "") -> dict:
        """单次检查（工作台与命令行共用）。fetchers 按来源 key 提供。"""
        row = self._require(tid)
        if row["status"] != "active":
            raise ValueError(
                f"追踪已{row['status']}，不执行检查（历史仍可搜索）")
        started = _norm(at) or now_iso()
        view_before = self.get_tracking(tid)
        objects = view_before["objects"]
        check_id = self.store._next_id("CHK", "tracking_check")
        self.conn.execute(
            "INSERT INTO tracking_check(id,tracking_id,started_at,status) "
            "VALUES(?,?,?,'running')", (check_id, tid, started))
        self.conn.commit()

        new_materials, revised, retracted, ambiguous = [], [], [], []
        numeric_diffs, source_results = [], []
        deduped = newly_associated = 0
        any_failed = False

        for source_key, fetch in (fetchers or {}).items():
            src_new = src_dedup = 0
            try:
                items = fetch() if callable(fetch) else list(fetch or [])
            except Exception as e:  # 逐源隔离，失败不推进该源进度
                any_failed = True
                reason = str(e) or type(e).__name__
                self.conn.execute(
                    "UPDATE tracking_source SET last_error=? "
                    "WHERE tracking_id=? AND source_key=?",
                    (reason, tid, source_key))
                self.conn.commit()
                last = self.store._one(
                    "SELECT last_success_at FROM tracking_source "
                    "WHERE tracking_id=? AND source_key=?", (tid, source_key))
                source_results.append({
                    "key": source_key, "status": "failed", "new": 0,
                    "deduped": 0, "error": reason,
                    "last_success_at": (last or {}).get("last_success_at")})
                continue
            for raw in items or []:
                item = dict(raw or {})
                stable = self._stable_id(item)
                digest = self._digest(item)
                existing = [m for m in self._all_materials()
                            if m["stable_id"] == stable]
                same = next((m for m in existing
                             if self._stored_digest(m["id"]) == digest), None)
                if same is not None:
                    deduped += 1
                    src_dedup += 1
                    assoc, reason = self._association(
                        tid, row["question"], item, objects)
                    if self._link_material(tid, same["id"], assoc, reason,
                                           started):
                        newly_associated += 1
                        if assoc == "ambiguous":
                            ambiguous.append({**same, "association": assoc})
                    continue
                version = int(item.get("version") or 0) or (
                    max((m["version"] for m in existing), default=0) + 1)
                prior = (max(existing, key=lambda m: m["version"])
                         if existing else None)
                relation = str(item.get("relation") or
                               ("correction" if prior else "original"))
                if relation not in ("original", "reprint", "correction",
                                    "retraction", "counter"):
                    relation = "original"
                symbols = list(item.get("symbols") or
                               [r.get("symbol") for r in
                                item.get("related") or []
                                if isinstance(r, Mapping) and r.get("symbol")])
                metadata = dict(item.get("metadata") or {})
                metadata["tracking"] = {
                    "stable_id": stable, "version": version,
                    "relation": relation,
                    "supersedes": str(item.get("supersedes") or
                                      (prior["id"] if prior else "")),
                    "digest": digest, "source_key": source_key,
                    "observed_period": str(item.get("observed_period") or ""),
                    "indicator": str(item.get("indicator") or ""),
                    "subject": str(item.get("subject") or ""),
                    "period": str(item.get("period") or ""),
                    "value": item.get("value"),
                    "unit": str(item.get("unit") or ""),
                    "revision": str(item.get("revision") or ""),
                    "symbols": symbols,
                    "contract": str(item.get("contract") or ""),
                    "contract_status": str(
                        item.get("contract_status") or ""),
                    "session_label": str(item.get("session_label") or ""),
                    "close_at": str(item.get("close_at") or ""),
                }
                metadata.setdefault("news", {
                    "relation": relation,
                    "upstream_id": str(item.get("upstream_id") or stable),
                    "canonical_url": str(item.get("url") or ""),
                    "version": version,
                    "supersedes": metadata["tracking"]["supersedes"],
                })
                kind = str(item.get("kind") or "news")
                if kind not in ("news", "announcement", "macro", "weather",
                                "market", "position", "fundamental", "note",
                                "indicator"):
                    kind = "news"
                res = self.store.ingest_observation(
                    title=str(item.get("title") or stable),
                    content=str(item.get("content") or ""),
                    kind=kind,
                    source=str(item.get("source") or
                               item.get("publisher") or source_key),
                    url=str(item.get("url") or "") or None,
                    occurred_at=item.get("occurred_at") or None,
                    published_at=item.get("published_at") or None,
                    first_seen_at=(item.get("first_seen_at") or
                                   item.get("received_at") or started),
                    tradable_at=item.get("tradable_at") or None,
                    metadata=metadata,
                    event_id=item.get("event_id") or None)
                obs = res.get("observation") or {}
                obs_id = obs.get("id") or ""
                if res.get("deduped") or not obs_id:
                    deduped += 1
                    src_dedup += 1
                    continue
                src_new += 1
                assoc, reason = self._association(
                    tid, row["question"], item, objects)
                if self._link_material(tid, obs_id, assoc, reason, started):
                    newly_associated += 1
                mat = self._material_view(
                    self.store._one("SELECT * FROM observation WHERE id=?",
                                    (obs_id,)))
                mat["association"] = assoc
                new_materials.append(mat)
                if relation == "retraction":
                    retracted.append(mat)
                elif prior is not None or relation == "correction":
                    revised.append(mat)
                if assoc == "ambiguous":
                    ambiguous.append(mat)
                if (prior is not None and item.get("value") is not None
                        and prior.get("value") is not None):
                    numeric_diffs.append({
                        "stable_id": stable, "indicator":
                        item.get("indicator") or "",
                        "previous_value": prior["value"],
                        "value": item["value"],
                        "delta": round(item["value"] - prior["value"], 10),
                        "unit": item.get("unit") or "",
                        "previous_material_id": prior["id"],
                        "material_id": obs_id,
                    })
            # 成功写入后才更新该源进度
            self.conn.execute(
                "UPDATE tracking_source SET last_success_at=?, last_error=NULL "
                "WHERE tracking_id=? AND source_key=?",
                (started, tid, source_key))
            self.conn.commit()
            source_results.append({
                "key": source_key, "status": "success", "new": src_new,
                "deduped": src_dedup, "error": "",
                "last_success_at": started})

        status = "partial" if any_failed and source_results else \
            ("failed" if any_failed else "success")
        if any(s["status"] == "success" for s in source_results):
            self.conn.execute(
                "UPDATE tracking SET last_success_fetch_at=?, updated_at=? "
                "WHERE id=?", (started, started, tid))
        unresolved = []
        if ambiguous:
            unresolved.append(
                f"{len(ambiguous)} 条材料关联待确认（歧义留给用户或模型判断）")
        for s in source_results:
            if s["status"] == "failed":
                unresolved.append(f"来源 {s['key']} 检查失败：{s['error']}")
        judgments = self._decisions(tid, "judgment")
        view = self.get_tracking(tid)
        result = {
            "tracking_id": tid, "check_id": check_id, "status": status,
            "checked_at": started,
            "new_count": len(new_materials),
            "new_materials": new_materials,
            "revised": revised, "retracted": retracted,
            "deduped": deduped, "newly_associated": newly_associated,
            "ambiguous": ambiguous, "numeric_diffs": numeric_diffs,
            "original_judgment": judgments[-1] if judgments else None,
            "unresolved": unresolved, "sources": source_results,
            "last_success_fetch_at": view["last_success_fetch_at"],
            "processed_range": view["processed_range"],
            "last_read_at": view["last_read_at"],
        }
        self.conn.execute(
            "UPDATE tracking_check SET finished_at=?, status=?, new_count=?, "
            "deduped=?, result_json=? WHERE id=?",
            (started, status, len(new_materials), deduped,
             json.dumps({k: result[k] for k in
                         ("status", "new_count", "deduped",
                          "newly_associated", "sources", "unresolved")},
                        ensure_ascii=False), check_id))
        self.conn.commit()
        return result

    def _stored_digest(self, obs_id: str) -> str:
        row = self.store._one(
            "SELECT metadata_json FROM observation WHERE id=?", (obs_id,))
        if not row:
            return ""
        try:
            meta = json.loads(row.get("metadata_json") or "{}")
        except Exception:
            return ""
        return str((meta.get("tracking") or {}).get("digest") or "")

    def _link_material(self, tid: str, obs_id: str, assoc: str,
                       reason: str, at: str) -> bool:
        existing = self.store._one(
            "SELECT association FROM tracking_material "
            "WHERE tracking_id=? AND observation_id=?", (tid, obs_id))
        if existing:
            return False
        self.conn.execute(
            "INSERT INTO tracking_material(tracking_id,observation_id,"
            "association,reason,first_linked_at,updated_at) "
            "VALUES(?,?,?,?,?,?)", (tid, obs_id, assoc, reason, at, at))
        self.conn.commit()
        return True
