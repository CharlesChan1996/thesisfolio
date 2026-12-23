"""研究信息分类与索引核心（v0.2.0）：SQLite-First 研究库。

- 结构化真源：SQLite（默认 data/research.db），含 FTS5 检索索引
- 证据原文快照：research/raw/<sha256>.md
- Markdown 仅单向导出（research/exports/）
- 所有时间统一 Asia/Shanghai ISO 字符串
"""
from __future__ import annotations

import difflib
import hashlib
import json
import re
import sqlite3
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

TZ = timezone(timedelta(hours=8))
SCHEMA_VERSION = 1

OBSERVATION_KINDS = (
    "news", "announcement", "macro", "weather", "market", "position", "fundamental", "note",
)
EVENT_STATUSES = ("rumor", "reported", "confirmed", "implementing", "revised", "closed")
THESIS_STATUSES = ("active", "hit", "miss", "expired", "dropped")
STANCES = ("support", "oppose", "alternative")
DECISION_ROLES = ("base_rule", "user_initial", "ai_independent", "user_final")
DIRECTIONS = ("long", "short", "neutral")


def now_iso() -> str:
    return datetime.now(TZ).isoformat(timespec="seconds")


def normalize_dt(value: Any, default: str | None = None) -> str | None:
    """把日期/时间统一为 Asia/Shanghai ISO 字符串；空值返回 default。"""
    if value is None or str(value).strip() == "":
        return default
    if isinstance(value, datetime):
        dt = value
    else:
        s = str(value).strip()
        if s.endswith("Z"):
            s = s[:-1] + "+00:00"
        dt = None
        try:
            dt = datetime.fromisoformat(s)
        except ValueError:
            for fmt in ("%Y-%m-%d %H:%M:%S", "%Y-%m-%d %H:%M", "%Y-%m-%d", "%Y%m%d"):
                try:
                    dt = datetime.strptime(s, fmt)
                    break
                except ValueError:
                    continue
        if dt is None:
            raise ValueError(f"无法解析时间：{value}（请用 ISO 格式，如 2026-12-22 或 2026-12-22T15:00:00）")
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=TZ)
    return dt.astimezone(TZ).isoformat(timespec="seconds")


def content_hash(*parts: Any) -> str:
    h = hashlib.sha256()
    for p in parts:
        h.update(str(p or "").encode("utf-8"))
        h.update(b"\x00")
    return h.hexdigest()


def infer_kind(title: str = "", content: str = "", url: str = "") -> str:
    text = f"{title} {content} {url}".lower()
    rules = [
        ("announcement", ("公告", "通知", "交易所", "证监会", "发改委", "停产", "复产", "批复")),
        ("weather", ("天气", "厄尔尼诺", "拉尼娜", "台风", "降雨", "干旱", "气温", "noaa", "oni", "降水", "气候")),
        ("macro", ("fomc", "美联储", "加息", "降息", "cpi", "gdp", "非农", "失业", "利率", "央行", "统计局", "pmi")),
        ("position", ("持仓", "龙虎榜", "实盘大赛", "多空", "人数", "席位", "北向", "保证金")),
        ("fundamental", ("库存", "基差", "开工", "产量", "利润", "现货", "供需", "产能", "进口", "出口", "usda")),
        ("market", ("收盘", "涨跌", "开盘", "最高", "最低", "成交", "主力", "K线".lower(), "价格")),
        ("news", ("快讯", "报道", "消息", "记者", "新闻", "转自")),
    ]
    for kind, keywords in rules:
        if any(k in text for k in keywords):
            return kind
    return "note"


def _tokens(text: str) -> list[str]:
    return [t for t in re.split(r"[\s,，。.;；:：!！?？、\"'“”‘’()（）\[\]【】]+", str(text or "")) if t]


def _question_terms(question: str) -> list[str]:
    """把中文问题拆出可用于 LIKE 检索的词（整词 + 2~4 字片段）。"""
    terms: list[str] = []
    for token in _tokens(question):
        terms.append(token)
        for n in (4, 3, 2):
            if len(token) >= n:
                for i in range(0, len(token) - n + 1):
                    terms.append(token[i:i + n])
    # 去重保序
    out = []
    for t in terms:
        if t and t not in out:
            out.append(t)
    return out[:80]


SCHEMA = """
PRAGMA foreign_keys = ON;
CREATE TABLE IF NOT EXISTS meta (
    key TEXT PRIMARY KEY,
    value TEXT
);
CREATE TABLE IF NOT EXISTS observation (
    id TEXT PRIMARY KEY,
    kind TEXT NOT NULL DEFAULT 'note',
    title TEXT NOT NULL,
    content TEXT,
    source TEXT,
    url TEXT,
    occurred_at TEXT,
    published_at TEXT,
    first_seen_at TEXT NOT NULL,
    analyzed_at TEXT,
    tradable_at TEXT,
    metadata_json TEXT,
    content_hash TEXT,
    created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_observation_kind ON observation(kind);
CREATE INDEX IF NOT EXISTS idx_observation_hash ON observation(content_hash);
CREATE INDEX IF NOT EXISTS idx_observation_published ON observation(published_at);

CREATE TABLE IF NOT EXISTS event (
    id TEXT PRIMARY KEY,
    title TEXT NOT NULL,
    summary TEXT,
    status TEXT NOT NULL DEFAULT 'reported',
    occurred_at TEXT,
    first_seen_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS event_observation (
    event_id TEXT NOT NULL,
    observation_id TEXT NOT NULL,
    role TEXT DEFAULT 'report',
    added_at TEXT NOT NULL,
    PRIMARY KEY (event_id, observation_id),
    FOREIGN KEY (event_id) REFERENCES event(id),
    FOREIGN KEY (observation_id) REFERENCES observation(id)
);
CREATE TABLE IF NOT EXISTS event_history (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    event_id TEXT NOT NULL,
    version INTEGER NOT NULL,
    status TEXT NOT NULL,
    summary TEXT,
    reason TEXT,
    source_observation_id TEXT,
    changed_at TEXT NOT NULL,
    FOREIGN KEY (event_id) REFERENCES event(id)
);

CREATE TABLE IF NOT EXISTS thesis (
    id TEXT PRIMARY KEY,
    title TEXT NOT NULL,
    question TEXT,
    parent_id TEXT,
    symbol TEXT,
    topic TEXT,
    direction TEXT,
    confidence REAL,
    horizon TEXT,
    falsify_if TEXT NOT NULL,
    reverse_if TEXT,
    next_review_at TEXT,
    status TEXT NOT NULL DEFAULT 'active',
    current_version INTEGER NOT NULL DEFAULT 1,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_thesis_status ON thesis(status);
CREATE INDEX IF NOT EXISTS idx_thesis_symbol ON thesis(symbol);

CREATE TABLE IF NOT EXISTS thesis_version (
    thesis_id TEXT NOT NULL,
    version INTEGER NOT NULL,
    title TEXT,
    direction TEXT,
    confidence REAL,
    horizon TEXT,
    falsify_if TEXT,
    reverse_if TEXT,
    next_review_at TEXT,
    status TEXT,
    reason TEXT,
    snapshot_json TEXT,
    created_at TEXT NOT NULL,
    PRIMARY KEY (thesis_id, version),
    FOREIGN KEY (thesis_id) REFERENCES thesis(id)
);

CREATE TABLE IF NOT EXISTS evidence (
    id TEXT PRIMARY KEY,
    thesis_id TEXT,
    event_id TEXT,
    stance TEXT NOT NULL DEFAULT 'support',
    title TEXT NOT NULL,
    url TEXT,
    excerpt TEXT,
    raw_path TEXT,
    content_hash TEXT,
    published_at TEXT,
    fetched_at TEXT NOT NULL,
    created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_evidence_thesis ON evidence(thesis_id);

CREATE TABLE IF NOT EXISTS prediction (
    id TEXT PRIMARY KEY,
    thesis_id TEXT,
    symbol TEXT,
    baseline_at TEXT,
    baseline_price REAL,
    direction TEXT,
    target_low REAL,
    target_high REAL,
    expiry TEXT,
    settlement_rule TEXT,
    status TEXT NOT NULL DEFAULT 'open',
    created_at TEXT NOT NULL,
    FOREIGN KEY (thesis_id) REFERENCES thesis(id)
);

CREATE TABLE IF NOT EXISTS outcome (
    id TEXT PRIMARY KEY,
    prediction_id TEXT NOT NULL,
    settled_at TEXT NOT NULL,
    price REAL,
    change_pct REAL,
    direction_hit INTEGER,
    max_adverse REAL,
    note TEXT,
    created_at TEXT NOT NULL,
    FOREIGN KEY (prediction_id) REFERENCES prediction(id)
);

CREATE TABLE IF NOT EXISTS run (
    id TEXT PRIMARY KEY,
    thesis_id TEXT,
    name TEXT,
    variant TEXT,
    spec_json TEXT,
    status TEXT NOT NULL DEFAULT 'pending',
    result_json TEXT,
    artifact_path TEXT,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS decision (
    id TEXT PRIMARY KEY,
    thesis_id TEXT,
    opportunity_id TEXT,
    role TEXT NOT NULL,
    choice TEXT,
    reason TEXT,
    decided_at TEXT,
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS job (
    id TEXT PRIMARY KEY,
    kind TEXT NOT NULL,
    due_at TEXT,
    status TEXT NOT NULL DEFAULT 'pending',
    payload_json TEXT,
    attempts INTEGER NOT NULL DEFAULT 0,
    last_error TEXT,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS link (
    from_type TEXT NOT NULL,
    from_id TEXT NOT NULL,
    to_type TEXT NOT NULL,
    to_id TEXT NOT NULL,
    relation TEXT NOT NULL,
    note TEXT,
    created_at TEXT NOT NULL,
    PRIMARY KEY (from_type, from_id, to_type, to_id, relation)
);

CREATE TABLE IF NOT EXISTS session_note (
    session_id TEXT PRIMARY KEY,
    summary TEXT,
    ref_path TEXT,
    distilled_at TEXT,
    created_at TEXT NOT NULL
);
"""


class ResearchStore:
    def __init__(self, db_path: Path | str, research_dir: Path | str):
        self.db_path = Path(db_path)
        self.research_dir = Path(research_dir)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self.research_dir.mkdir(parents=True, exist_ok=True)
        (self.research_dir / "raw").mkdir(parents=True, exist_ok=True)
        (self.research_dir / "exports").mkdir(parents=True, exist_ok=True)
        self.conn = sqlite3.connect(str(self.db_path))
        self.conn.row_factory = sqlite3.Row
        self._init_schema()

    def close(self) -> None:
        try:
            self.conn.close()
        except Exception:
            pass

    def _init_schema(self) -> None:
        cur = self.conn.cursor()
        cur.executescript(SCHEMA)
        row = cur.execute("SELECT value FROM meta WHERE key='schema_version'").fetchone()
        if row is None:
            cur.execute("INSERT INTO meta(key, value) VALUES('schema_version', ?)", (str(SCHEMA_VERSION),))
        elif int(row["value"]) > SCHEMA_VERSION:
            raise RuntimeError(f"research.db schema 版本 {row['value']} 高于当前程序支持的 {SCHEMA_VERSION}")
        # FTS5 索引（trigram 支持中文 >=3 字子串；<3 字查询由 LIKE 兜底）
        try:
            cur.execute(
                "CREATE VIRTUAL TABLE IF NOT EXISTS search_fts USING fts5("
                "kind, ref_id, title, content, tokenize='trigram')"
            )
        except sqlite3.OperationalError:
            cur.execute(
                "CREATE VIRTUAL TABLE IF NOT EXISTS search_fts USING fts5("
                "kind, ref_id, title, content)"
            )
        self.conn.commit()

    def schema_version(self) -> int:
        row = self.conn.execute("SELECT value FROM meta WHERE key='schema_version'").fetchone()
        return int(row["value"]) if row else 0

    # ---------------- 通用 ----------------
    def _next_id(self, prefix: str, table: str) -> str:
        rows = self.conn.execute(f"SELECT id FROM {table} WHERE id LIKE ?", (f"{prefix}-%",)).fetchall()
        nums = []
        for r in rows:
            m = re.search(r"(\d+)$", r["id"])
            if m:
                nums.append(int(m.group(1)))
        return f"{prefix}-{(max(nums) + 1 if nums else 1):04d}"

    def _index(self, kind: str, ref_id: str, title: str, content: str) -> None:
        self.conn.execute("DELETE FROM search_fts WHERE kind=? AND ref_id=?", (kind, ref_id))
        self.conn.execute(
            "INSERT INTO search_fts(kind, ref_id, title, content) VALUES(?,?,?,?)",
            (kind, ref_id, title or "", content or ""),
        )

    def _rows(self, sql: str, params: tuple = ()) -> list[dict]:
        return [dict(r) for r in self.conn.execute(sql, params).fetchall()]

    def _one(self, sql: str, params: tuple = ()) -> dict | None:
        r = self.conn.execute(sql, params).fetchone()
        return dict(r) if r else None

    # ---------------- 信息录入 / 分类 ----------------
    def ingest_observation(
        self,
        title: str = "",
        content: str = "",
        *,
        kind: str = "auto",
        source: str | None = None,
        url: str | None = None,
        occurred_at: Any = None,
        published_at: Any = None,
        first_seen_at: Any = None,
        analyzed_at: Any = None,
        tradable_at: Any = None,
        metadata: dict | None = None,
        event_id: str | None = None,
        event_title: str | None = None,
        event_status: str = "reported",
    ) -> dict:
        title = (title or "").strip() or (content or "").strip().splitlines()[0][:80] if (content or "").strip() else (title or "").strip()
        if not title:
            raise ValueError("observation 需要 title 或 content")
        if kind in ("", "auto", None):
            kind = infer_kind(title, content, url or "")
        if kind not in OBSERVATION_KINDS:
            raise ValueError(f"非法 observation 分类：{kind}；可选 {OBSERVATION_KINDS}")
        content = content or ""
        now = now_iso()
        h = content_hash(kind, title, content, url or "")
        # 同来源同链接同内容视为重复采集
        dup = self._one(
            "SELECT * FROM observation WHERE content_hash=? AND COALESCE(source,'')=? AND COALESCE(url,'')=?",
            (h, source or "", url or ""),
        )
        if dup:
            return {"observation": dup, "deduped": True, "event_id": event_id}
        obs_id = self._next_id("OB", "observation")
        row = dict(
            id=obs_id, kind=kind, title=title, content=content, source=source, url=url,
            occurred_at=normalize_dt(occurred_at),
            published_at=normalize_dt(published_at),
            first_seen_at=normalize_dt(first_seen_at, now) or now,
            analyzed_at=normalize_dt(analyzed_at),
            tradable_at=normalize_dt(tradable_at),
            metadata_json=json.dumps(metadata or {}, ensure_ascii=False),
            content_hash=h, created_at=now,
        )
        self.conn.execute(
            "INSERT INTO observation(id,kind,title,content,source,url,occurred_at,published_at,"
            "first_seen_at,analyzed_at,tradable_at,metadata_json,content_hash,created_at) "
            "VALUES(:id,:kind,:title,:content,:source,:url,:occurred_at,:published_at,"
            ":first_seen_at,:analyzed_at,:tradable_at,:metadata_json,:content_hash,:created_at)", row)
        self._index("observation", obs_id, title, f"{content} {source or ''} {url or ''}")
        ev = None
        if event_id:
            ev = self.get_event(event_id)
            if not ev:
                raise ValueError(f"event 不存在：{event_id}")
            self._attach_observation(event_id, obs_id)
        elif event_title:
            ev = self._find_or_create_event(event_title, event_status=event_status, occurred_at=occurred_at,
                                            source_observation_id=obs_id)
            self._attach_observation(ev["id"], obs_id)
        self.conn.commit()
        return {"observation": row, "event": ev or None, "deduped": False}

    def ingest_file(self, path: str | Path, *, kind: str = "note", title: str | None = None, **kwargs) -> dict:
        p = Path(path)
        text = p.read_text(encoding="utf-8")
        return self.ingest_observation(
            title or p.stem, text, kind=kind, source=kwargs.pop("source", p.name), **kwargs)

    def classify(self, obs_id: str | None = None, kind: str | None = None) -> dict:
        if obs_id:
            obs = self._one("SELECT * FROM observation WHERE id=?", (obs_id,))
            if not obs:
                raise ValueError(f"observation 不存在：{obs_id}")
            new_kind = kind or infer_kind(obs["title"], obs["content"] or "", obs["url"] or "")
            if new_kind not in OBSERVATION_KINDS:
                raise ValueError(f"非法分类：{new_kind}")
            self.conn.execute("UPDATE observation SET kind=? WHERE id=?", (new_kind, obs_id))
            self.conn.commit()
            return {"id": obs_id, "kind": new_kind}
        updated = []
        for obs in self._rows("SELECT * FROM observation WHERE kind IN ('', 'auto', 'unknown')"):
            k = infer_kind(obs["title"], obs["content"] or "", obs["url"] or "")
            self.conn.execute("UPDATE observation SET kind=? WHERE id=?", (k, obs["id"]))
            updated.append({"id": obs["id"], "kind": k})
        self.conn.commit()
        return {"updated": updated, "count": len(updated)}

    # ---------------- 事件 ----------------
    @staticmethod
    def _norm_title(title: str) -> str:
        return re.sub(r"[\s：:，,。.;；\-—_|/\\()（）【】\[\]“”\"']+", "", str(title or "")).lower()

    def _find_or_create_event(self, title: str, *, event_status: str = "reported",
                              occurred_at: Any = None, source_observation_id: str | None = None) -> dict:
        title = (title or "").strip()
        if not title:
            raise ValueError("event_title 不能为空")
        if event_status not in EVENT_STATUSES:
            raise ValueError(f"非法 event 状态：{event_status}；可选 {EVENT_STATUSES}")
        norm = self._norm_title(title)
        for e in self._rows("SELECT * FROM event ORDER BY created_at"):
            en = self._norm_title(e["title"])
            if norm and (en == norm or en in norm or norm in en or
                         difflib.SequenceMatcher(None, en, norm).ratio() >= 0.72):
                return e
        now = now_iso()
        eid = self._next_id("EV", "event")
        occ = normalize_dt(occurred_at)
        self.conn.execute(
            "INSERT INTO event(id,title,summary,status,occurred_at,first_seen_at,updated_at,created_at) "
            "VALUES(?,?,?,?,?,?,?,?)",
            (eid, title, None, event_status, occ, now, now, now),
        )
        self.conn.execute(
            "INSERT INTO event_history(event_id,version,status,summary,reason,source_observation_id,changed_at) "
            "VALUES(?,?,?,?,?,?,?)",
            (eid, 1, event_status, None, "initial", source_observation_id, now),
        )
        self._index("event", eid, title, "")
        return self._one("SELECT * FROM event WHERE id=?", (eid,)) or {}

    def _attach_observation(self, event_id: str, observation_id: str, role: str = "report") -> None:
        self.conn.execute(
            "INSERT OR IGNORE INTO event_observation(event_id,observation_id,role,added_at) VALUES(?,?,?,?)",
            (event_id, observation_id, role, now_iso()),
        )

    def update_event(self, event_id: str, status: str, summary: str | None = None,
                     reason: str | None = None, source_observation_id: str | None = None) -> dict:
        if status not in EVENT_STATUSES:
            raise ValueError(f"非法 event 状态：{status}；可选 {EVENT_STATUSES}")
        ev = self._one("SELECT * FROM event WHERE id=?", (event_id,))
        if not ev:
            raise ValueError(f"event 不存在：{event_id}")
        now = now_iso()
        ver_row = self.conn.execute("SELECT COALESCE(MAX(version),0)+1 AS v FROM event_history WHERE event_id=?",
                                    (event_id,)).fetchone()
        ver = int(ver_row["v"])
        self.conn.execute(
            "UPDATE event SET status=?, summary=COALESCE(?, summary), updated_at=? WHERE id=?",
            (status, summary, now, event_id),
        )
        self.conn.execute(
            "INSERT INTO event_history(event_id,version,status,summary,reason,source_observation_id,changed_at) "
            "VALUES(?,?,?,?,?,?,?)", (event_id, ver, status, summary, reason, source_observation_id, now))
        if source_observation_id:
            self._attach_observation(event_id, source_observation_id, role="update")
        new_ev = self._one("SELECT * FROM event WHERE id=?", (event_id,))
        self._index("event", event_id, new_ev["title"], new_ev.get("summary") or "")
        self.conn.commit()
        return new_ev or {}

    def get_event(self, event_id: str) -> dict | None:
        ev = self._one("SELECT * FROM event WHERE id=?", (event_id,))
        if not ev:
            return None
        ev["observations"] = self._rows(
            "SELECT o.*, eo.role, eo.added_at FROM event_observation eo JOIN observation o ON o.id=eo.observation_id "
            "WHERE eo.event_id=? ORDER BY COALESCE(o.published_at, o.first_seen_at), o.id", (event_id,))
        ev["history"] = self._rows(
            "SELECT * FROM event_history WHERE event_id=? ORDER BY version", (event_id,))
        return ev

    def list_events(self, status: str | None = None, limit: int = 100) -> list[dict]:
        if status:
            return self._rows("SELECT * FROM event WHERE status=? ORDER BY updated_at DESC LIMIT ?", (status, limit))
        return self._rows("SELECT * FROM event ORDER BY updated_at DESC LIMIT ?", (limit,))

    # ---------------- 观点 / 证据 / 预测 ----------------
    def create_thesis(self, title: str, *, falsify_if: str, symbol: str | None = None,
                      topic: str | None = None, direction: str | None = None,
                      confidence: float | None = None, horizon: str | None = None,
                      reverse_if: str | None = None, next_review_at: Any = None,
                      question: str | None = None, parent_id: str | None = None,
                      status: str = "active") -> dict:
        title = (title or "").strip()
        falsify_if = (falsify_if or "").strip()
        if not title or not falsify_if:
            raise ValueError("thesis 需要 title 和 falsify_if（可证伪条件）")
        if status not in THESIS_STATUSES:
            raise ValueError(f"非法 thesis 状态：{status}；可选 {THESIS_STATUSES}")
        if direction and direction not in DIRECTIONS:
            raise ValueError(f"方向应为 {DIRECTIONS} 或留空")
        if confidence is not None and not (0 <= float(confidence) <= 100):
            raise ValueError("confidence 必须在 0-100")
        if parent_id and not self._one("SELECT id FROM thesis WHERE id=?", (parent_id,)):
            raise ValueError(f"parent thesis 不存在：{parent_id}")
        now = now_iso()
        tid = self._next_id("TH", "thesis")
        nr = normalize_dt(next_review_at)
        row = dict(id=tid, title=title, question=question, parent_id=parent_id, symbol=symbol, topic=topic,
                   direction=direction, confidence=float(confidence) if confidence is not None else None,
                   horizon=horizon, falsify_if=falsify_if, reverse_if=reverse_if, next_review_at=nr,
                   status=status, current_version=1, created_at=now, updated_at=now)
        self.conn.execute(
            "INSERT INTO thesis(id,title,question,parent_id,symbol,topic,direction,confidence,horizon,"
            "falsify_if,reverse_if,next_review_at,status,current_version,created_at,updated_at) "
            "VALUES(:id,:title,:question,:parent_id,:symbol,:topic,:direction,:confidence,:horizon,"
            ":falsify_if,:reverse_if,:next_review_at,:status,:current_version,:created_at,:updated_at)", row)
        self._insert_thesis_version(row, 1, reason="initial")
        self._index("thesis", tid, title, f"{question or ''} {symbol or ''} {topic or ''} {falsify_if} {reverse_if or ''}")
        self.conn.commit()
        return row

    def _insert_thesis_version(self, row: dict, version: int, reason: str) -> None:
        self.conn.execute(
            "INSERT INTO thesis_version(thesis_id,version,title,direction,confidence,horizon,falsify_if,"
            "reverse_if,next_review_at,status,reason,snapshot_json,created_at) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (row["id"], version, row["title"], row.get("direction"), row.get("confidence"), row.get("horizon"),
             row["falsify_if"], row.get("reverse_if"), row.get("next_review_at"), row["status"], reason,
             json.dumps(row, ensure_ascii=False, sort_keys=True), now_iso()))

    def revise_thesis(self, thesis_id: str, *, reason: str, **changes) -> dict:
        if not (reason or "").strip():
            raise ValueError("thesis 修订需要 reason（为什么改主意）")
        cur = self._one("SELECT * FROM thesis WHERE id=?", (thesis_id,))
        if not cur:
            raise ValueError(f"thesis 不存在：{thesis_id}")
        allowed = {"title", "question", "parent_id", "symbol", "topic", "direction", "confidence",
                   "horizon", "falsify_if", "reverse_if", "next_review_at", "status"}
        updates = {k: v for k, v in changes.items() if k in allowed and v is not None}
        if "next_review_at" in updates:
            updates["next_review_at"] = normalize_dt(updates["next_review_at"])
        if not updates:
            raise ValueError("没有可修订字段")
        if "status" in updates and updates["status"] not in THESIS_STATUSES:
            raise ValueError(f"非法 thesis 状态：{updates['status']}")
        if "direction" in updates and updates["direction"] not in DIRECTIONS:
            raise ValueError(f"非法方向：{updates['direction']}")
        if "confidence" in updates and not (0 <= float(updates["confidence"]) <= 100):
            raise ValueError("confidence 必须在 0-100")
        if "parent_id" in updates and updates["parent_id"] and \
                not self._one("SELECT id FROM thesis WHERE id=?", (updates["parent_id"],)):
            raise ValueError(f"parent thesis 不存在：{updates['parent_id']}")
        new_ver = int(cur["current_version"]) + 1
        cur.update(updates)
        cur["current_version"] = new_ver
        cur["updated_at"] = now_iso()
        if not cur.get("title") or not cur.get("falsify_if"):
            raise ValueError("thesis 需要 title 和 falsify_if")
        cols = ["title", "question", "parent_id", "symbol", "topic", "direction", "confidence", "horizon",
                "falsify_if", "reverse_if", "next_review_at", "status", "current_version", "updated_at"]
        self.conn.execute(
            f"UPDATE thesis SET {', '.join(f'{c}=?' for c in cols)} WHERE id=?",
            tuple(cur.get(c) for c in cols) + (thesis_id,))
        self._insert_thesis_version(cur, new_ver, reason)
        self._index("thesis", thesis_id, cur["title"],
                    f"{cur.get('question') or ''} {cur.get('symbol') or ''} {cur.get('topic') or ''} "
                    f"{cur['falsify_if']} {cur.get('reverse_if') or ''}")
        self.conn.commit()
        return cur

    def get_thesis(self, thesis_id: str) -> dict | None:
        t = self._one("SELECT * FROM thesis WHERE id=?", (thesis_id,))
        if not t:
            return None
        t["versions"] = self._rows(
            "SELECT thesis_id,version,title,direction,confidence,horizon,falsify_if,reverse_if,"
            "next_review_at,status,reason,created_at FROM thesis_version WHERE thesis_id=? ORDER BY version",
            (thesis_id,))
        t["evidence"] = self._rows("SELECT * FROM evidence WHERE thesis_id=? ORDER BY created_at", (thesis_id,))
        t["predictions"] = self._rows("SELECT * FROM prediction WHERE thesis_id=? ORDER BY created_at", (thesis_id,))
        return t

    def list_theses(self, status: str | None = None, symbol: str | None = None,
                    topic: str | None = None, limit: int = 200) -> list[dict]:
        where, params = ["1=1"], []
        if status:
            where.append("status=?"); params.append(status)
        if symbol:
            where.append("upper(symbol)=upper(?)"); params.append(symbol)
        if topic:
            where.append("topic=?"); params.append(topic)
        sql = f"SELECT * FROM thesis WHERE {' AND '.join(where)} ORDER BY updated_at DESC LIMIT ?"
        return self._rows(sql, tuple(params) + (limit,))

    def add_evidence(self, thesis_id: str | None, stance: str, title: str, *, url: str | None = None,
                     excerpt: str | None = None, content: str | None = None, raw_path: str | None = None,
                     event_id: str | None = None, published_at: Any = None) -> dict:
        if stance not in STANCES:
            raise ValueError(f"stance 应为 {STANCES}")
        if thesis_id and not self._one("SELECT id FROM thesis WHERE id=?", (thesis_id,)):
            raise ValueError(f"thesis 不存在：{thesis_id}")
        if event_id and not self._one("SELECT id FROM event WHERE id=?", (event_id,)):
            raise ValueError(f"event 不存在：{event_id}")
        if not thesis_id and not event_id:
            raise ValueError("evidence 至少要关联 thesis_id 或 event_id")
        now = now_iso()
        h = content_hash(title, excerpt or "", content or "", url or "")
        saved_path = raw_path
        if content and not raw_path:
            file_hash = hashlib.sha256(content.encode("utf-8")).hexdigest()
            raw = self.research_dir / "raw" / f"{file_hash[:16]}.md"
            raw.parent.mkdir(parents=True, exist_ok=True)
            if not raw.exists():
                header = f"---\ntitle: {title}\nurl: {url or ''}\nfetched_at: {now}\nsha256: {file_hash}\n---\n\n"
                raw.write_text(header + content, encoding="utf-8")
            saved_path = raw.relative_to(self.research_dir).as_posix()
        elif raw_path:
            p = Path(raw_path)
            if not p.is_absolute():
                p = self.research_dir / p
            if p.exists():
                file_hash = hashlib.sha256(p.read_bytes()).hexdigest()
            saved_path = str(raw_path)
        eid = self._next_id("EVD", "evidence")
        row = dict(id=eid, thesis_id=thesis_id, event_id=event_id, stance=stance, title=title, url=url,
                   excerpt=excerpt, raw_path=saved_path, content_hash=h,
                   published_at=normalize_dt(published_at), fetched_at=now, created_at=now)
        self.conn.execute(
            "INSERT INTO evidence(id,thesis_id,event_id,stance,title,url,excerpt,raw_path,content_hash,"
            "published_at,fetched_at,created_at) VALUES(:id,:thesis_id,:event_id,:stance,:title,:url,:excerpt,"
            ":raw_path,:content_hash,:published_at,:fetched_at,:created_at)", row)
        self._index("evidence", eid, title, f"{excerpt or ''} {content or ''} {url or ''}")
        if thesis_id:
            self.add_link("thesis", thesis_id, "evidence", eid, stance)
        if event_id:
            self.add_link("event", event_id, "evidence", eid, "evidence")
        self.conn.commit()
        return row

    def add_prediction(self, thesis_id: str, *, symbol: str, direction: str, expiry: Any,
                       target_low: float | None = None, target_high: float | None = None,
                       baseline_price: float | None = None, baseline_at: Any = None,
                       settlement_rule: str | None = None) -> dict:
        if not self._one("SELECT id FROM thesis WHERE id=?", (thesis_id,)):
            raise ValueError(f"thesis 不存在：{thesis_id}")
        if direction not in DIRECTIONS:
            raise ValueError(f"方向应为 {DIRECTIONS}")
        if not symbol:
            raise ValueError("prediction 需要 symbol")
        now = now_iso()
        pid = self._next_id("PRED", "prediction")
        row = dict(id=pid, thesis_id=thesis_id, symbol=symbol, baseline_at=normalize_dt(baseline_at, now),
                   baseline_price=baseline_price, direction=direction,
                   target_low=target_low, target_high=target_high,
                   expiry=normalize_dt(expiry), settlement_rule=settlement_rule, status="open", created_at=now)
        self.conn.execute(
            "INSERT INTO prediction(id,thesis_id,symbol,baseline_at,baseline_price,direction,target_low,"
            "target_high,expiry,settlement_rule,status,created_at) VALUES(:id,:thesis_id,:symbol,:baseline_at,"
            ":baseline_price,:direction,:target_low,:target_high,:expiry,:settlement_rule,:status,:created_at)", row)
        self.add_link("thesis", thesis_id, "prediction", pid, "predicts")
        self.conn.commit()
        return row

    # ---------------- 通用 link / job / decision / run 预留 ----------------
    def add_link(self, from_type: str, from_id: str, to_type: str, to_id: str,
                 relation: str, note: str | None = None) -> None:
        self.conn.execute(
            "INSERT OR IGNORE INTO link(from_type,from_id,to_type,to_id,relation,note,created_at) "
            "VALUES(?,?,?,?,?,?,?)", (from_type, from_id, to_type, to_id, relation, note, now_iso()))

    # ---------------- 检索 ----------------
    def _fts(self, query: str, kinds: list[str] | None, limit: int) -> list[dict]:
        q = query.strip()
        if len(q) < 3 or not q:
            return []
        match = '"' + q.replace('"', '""') + '"'
        try:
            rows = self.conn.execute(
                "SELECT kind, ref_id, title, content FROM search_fts WHERE search_fts MATCH ? LIMIT ?",
                (match, limit * 3)).fetchall()
        except sqlite3.OperationalError:
            return []
        out = []
        for r in rows:
            if kinds and r["kind"] not in kinds:
                continue
            out.append({"kind": r["kind"], "id": r["ref_id"], "title": r["title"], "snippet": (r["content"] or "")[:240]})
        return out[:limit]

    def _like_search(self, query: str, kinds: list[str] | None, limit: int,
                     exact: str | None = None) -> list[dict]:
        terms = _tokens(query) or [query]
        exact = exact or query
        kinds = kinds or ["observation", "event", "thesis", "evidence"]
        results: list[dict] = []
        def add(kind, rows, title_col="title", body_col="content"):
            for r in rows:
                results.append({"kind": kind, "id": r["id"], "title": r.get(title_col) or "",
                                "snippet": str(r.get(body_col) or "")[:240]})
        like_terms = [f"%{t}%" for t in terms if t] or [f"%{exact}%"]
        if "observation" in kinds:
            cond = " AND ".join(["(title LIKE ? OR content LIKE ? OR source LIKE ? OR url LIKE ?)" for _ in like_terms])
            args = []
            for lt in like_terms: args += [lt, lt, lt, lt]
            add("observation", self._rows(f"SELECT * FROM observation WHERE {cond} ORDER BY COALESCE(published_at,created_at) DESC LIMIT ?", tuple(args) + (limit,)))
        if "event" in kinds:
            cond = " AND ".join(["(title LIKE ? OR summary LIKE ?)" for _ in like_terms])
            args = []
            for lt in like_terms: args += [lt, lt]
            add("event", self._rows(f"SELECT * FROM event WHERE {cond} ORDER BY updated_at DESC LIMIT ?", tuple(args) + (limit,)))
        if "thesis" in kinds:
            cond = " AND ".join(["(title LIKE ? OR falsify_if LIKE ? OR reverse_if LIKE ? OR question LIKE ? OR topic LIKE ? OR symbol LIKE ?)" for _ in like_terms])
            args = []
            for lt in like_terms: args += [lt, lt, lt, lt, lt, lt]
            add("thesis", self._rows(f"SELECT * FROM thesis WHERE {cond} ORDER BY updated_at DESC LIMIT ?", tuple(args) + (limit,)))
        if "evidence" in kinds:
            cond = " AND ".join(["(title LIKE ? OR excerpt LIKE ? OR url LIKE ?)" for _ in like_terms])
            args = []
            for lt in like_terms: args += [lt, lt, lt]
            add("evidence", self._rows(f"SELECT * FROM evidence WHERE {cond} ORDER BY created_at DESC LIMIT ?", tuple(args) + (limit,)))
        return results[:limit]

    def search(self, query: str, *, kinds: list[str] | None = None, symbol: str | None = None,
               topic: str | None = None, limit: int = 50) -> list[dict]:
        query = (query or "").strip()
        results: list[dict] = []
        if query and len(query) >= 3:
            results = self._fts(query, kinds, limit)
        if not results and query:
            results = self._like_search(query, kinds, limit)
        # 结构化过滤补充
        if symbol or topic:
            extra = self._like_search("", kinds, limit, exact="") if not query else []
            if symbol:
                for t in self.list_theses(symbol=symbol):
                    if not any(r["kind"] == "thesis" and r["id"] == t["id"] for r in results):
                        results.append({"kind": "thesis", "id": t["id"], "title": t["title"],
                                        "snippet": t.get("falsify_if") or ""})
            if topic:
                for t in self.list_theses(topic=topic):
                    if not any(r["kind"] == "thesis" and r["id"] == t["id"] for r in results):
                        results.append({"kind": "thesis", "id": t["id"], "title": t["title"],
                                        "snippet": t.get("falsify_if") or ""})
        return results[:limit]

    # ---------------- Context Builder v1 ----------------
    def build_context(self, question: str | None = None, *, symbol: str | None = None,
                      topic: str | None = None, limit: int = 20) -> dict:
        question = (question or "").strip()
        terms = _question_terms(question) if question else []
        # 检索词：去掉过短/停用噪声
        stop = {"现在", "还能", "能做", "做多", "做空", "怎么", "什么", "是否", "可以", "如何", "一个", "这个"}
        terms = [t for t in terms if t not in stop]
        theses: list[dict] = []
        seen_t: set[str] = set()

        def add_t(t: dict):
            if t and t["id"] not in seen_t:
                seen_t.add(t["id"])
                theses.append(t)

        if symbol:
            for t in self.list_theses(symbol=symbol, limit=limit):
                add_t(t)
        if topic:
            for t in self.list_theses(topic=topic, limit=limit):
                add_t(t)
        if question:
            for term in terms[:30]:
                for t in self._like_search(term, ["thesis"], limit):
                    add_t(self._one("SELECT * FROM thesis WHERE id=?", (t["id"],)) or {})
                if len(theses) >= limit:
                    break
        theses = theses[:limit]
        for t in theses:
            t["predictions"] = self._rows(
                "SELECT * FROM prediction WHERE thesis_id=? ORDER BY created_at", (t["id"],))
        # 事件/观察/证据：按问题词与 symbol/topic 检索
        events: list[dict] = []
        observations: list[dict] = []
        evidence: list[dict] = []
        seen_e, seen_o, seen_v = set(), set(), set()

        def add_events(rows):
            for e in rows:
                if e["id"] not in seen_e:
                    seen_e.add(e["id"]); events.append(e)

        def add_obs(rows):
            for o in rows:
                if o["id"] not in seen_o:
                    seen_o.add(o["id"]); observations.append(o)

        def add_ev(rows):
            for e in rows:
                if e["id"] not in seen_v:
                    seen_v.add(e["id"]); evidence.append(e)

        if question:
            search_terms = terms[:20]
            for term in search_terms:
                for r in self._like_search(term, ["observation", "event", "evidence"], limit):
                    if r["kind"] == "observation":
                        add_obs(self._rows("SELECT * FROM observation WHERE id=?", (r["id"],)))
                    elif r["kind"] == "event":
                        add_events(self._rows("SELECT * FROM event WHERE id=?", (r["id"],)))
                    else:
                        add_ev(self._rows("SELECT * FROM evidence WHERE id=?", (r["id"],)))
        for t in theses:
            ev_rows = self._rows("SELECT * FROM evidence WHERE thesis_id=? ORDER BY created_at", (t["id"],))
            add_ev(ev_rows)
            # 关联事件证据/观察
            for ev in ev_rows:
                if ev.get("event_id"):
                    add_events(self._rows("SELECT * FROM event WHERE id=?", (ev["event_id"],)))
        events = events[:limit]
        observations = observations[:limit]
        evidence = evidence[:limit]
        conflicts = [e for e in evidence if e.get("stance") in ("oppose", "alternative")]
        summary = (
            f"找到 {len(theses)} 条相关观点、{len(events)} 个事件、{len(observations)} 条观察、{len(evidence)} 条证据"
            + (f"（其中反证/替代解释 {len(conflicts)} 条）" if conflicts else "")
        )
        return {
            "question": question, "symbol": symbol, "topic": topic,
            "summary": summary,
            "guidance": "回答前请区分：继承 / 修订 / 推翻 / 新增；引用旧观点时标注 thesis ID；对反证与替代解释分别列出。",
            "theses": theses, "events": events, "observations": observations, "evidence": evidence,
            "conflicts": conflicts,
        }

    # ---------------- 会话沉淀 ----------------
    def ingest_session(self, session_id: str, summary: str, *, ref_path: str | None = None,
                       candidates: dict | list | None = None, confirm: bool = False) -> dict:
        if not session_id:
            raise ValueError("session_id 不能为空")
        if not summary:
            raise ValueError("session summary 不能为空")
        candidates_list: list[dict] = []
        if isinstance(candidates, list):
            candidates_list = candidates
        elif isinstance(candidates, dict):
            for key, val in candidates.items():
                if isinstance(val, list):
                    for item in val:
                        if isinstance(item, dict):
                            action = item.get("action") or key
                            candidates_list.append({**item, "action": action})
                elif isinstance(val, dict):
                    candidates_list.append({**val, "action": val.get("action", key)})
        if candidates_list and not confirm:
            return {"session_id": session_id, "needs_confirmation": True, "candidates": candidates_list,
                    "summary": "尚未写入；请确认后加 --yes"}
        now = now_iso()
        self.conn.execute(
            "INSERT INTO session_note(session_id,summary,ref_path,distilled_at,created_at) VALUES(?,?,?,?,?) "
            "ON CONFLICT(session_id) DO UPDATE SET summary=excluded.summary, ref_path=excluded.ref_path, "
            "distilled_at=excluded.distilled_at",
            (session_id, summary, ref_path, now, now))
        applied = []
        errors = []
        for act in candidates_list:
            action = act.get("action")
            try:
                if action in ("observation", "ingest"):
                    applied.append({"action": action, **self.ingest_observation(
                        title=act.get("title", ""), content=act.get("content", ""),
                        kind=act.get("kind", "auto"), source=act.get("source"),
                        url=act.get("url"), event_title=act.get("event_title"),
                        event_id=act.get("event_id"), published_at=act.get("published_at"),
                        occurred_at=act.get("occurred_at"))})
                elif action == "thesis_create":
                    payload = {k: v for k, v in act.items() if k not in ("action",)}
                    applied.append({"action": action, "thesis": self.create_thesis(**payload)})
                elif action in ("thesis_revise", "thesis_update"):
                    tid = act.get("id") or act.get("thesis_id")
                    reason = act.get("reason") or ""
                    changes = {k: v for k, v in act.items()
                               if k not in ("action", "id", "thesis_id", "reason")}
                    applied.append({"action": action, "thesis": self.revise_thesis(tid, reason=reason, **changes)})
                elif action == "evidence_add":
                    payload = {k: v for k, v in act.items() if k not in ("action",)}
                    applied.append({"action": action, "evidence": self.add_evidence(**payload)})
                elif action == "prediction_add":
                    payload = {k: v for k, v in act.items() if k not in ("action",)}
                    applied.append({"action": action, "prediction": self.add_prediction(**payload)})
                elif action == "event_update":
                    payload = {k: v for k, v in act.items() if k not in ("action",)}
                    applied.append({"action": action, "event": self.update_event(**payload)})
                else:
                    errors.append({"action": action, "error": "未知 action"})
            except Exception as e:  # 单条失败不阻断其它
                errors.append({"action": action, "error": str(e)})
        self.conn.commit()
        return {"session_id": session_id, "needs_confirmation": False, "applied": applied,
                "errors": errors, "ok": not errors}

    # ---------------- 到期 / 导出 / 备份 ----------------
    def due(self, now: Any = None) -> dict:
        at = normalize_dt(now, now_iso()) or now_iso()
        theses = self._rows(
            "SELECT * FROM thesis WHERE status='active' AND next_review_at IS NOT NULL AND next_review_at <= ? "
            "ORDER BY next_review_at", (at,))
        preds = self._rows(
            "SELECT * FROM prediction WHERE status='open' AND expiry IS NOT NULL AND expiry <= ? "
            "ORDER BY expiry", (at,))
        return {"at": at, "theses": theses, "predictions": preds}

    def export_markdown(self, thesis_id: str | None = None) -> list[str]:
        out_dir = self.research_dir / "exports" / "theses"
        out_dir.mkdir(parents=True, exist_ok=True)
        rows = [self.get_thesis(thesis_id)] if thesis_id else self.list_theses(limit=10000)
        paths = []
        for t in rows:
            if not t:
                continue
            p = out_dir / f"{t['id']}.md"
            lines = [
                f"# {t['id']} {t['title']}", "",
                f"- status: {t['status']}",
                f"- symbol: {t.get('symbol') or ''}",
                f"- topic: {t.get('topic') or ''}",
                f"- direction: {t.get('direction') or ''}",
                f"- confidence: {t.get('confidence') if t.get('confidence') is not None else ''}",
                f"- horizon: {t.get('horizon') or ''}",
                f"- next_review_at: {t.get('next_review_at') or ''}",
                f"- falsify_if: {t['falsify_if']}",
                f"- reverse_if: {t.get('reverse_if') or ''}",
                "", "## Versions", "",
            ]
            for v in t.get("versions", []):
                lines.append(f"- v{v['version']} {v['created_at']} status={v['status']} "
                             f"confidence={v.get('confidence')} reason={v.get('reason') or ''}")
            lines += ["", "## Evidence", ""]
            for e in t.get("evidence", []):
                lines.append(f"- [{e['stance']}] {e['id']} {e['title']} {e.get('url') or ''} {e.get('raw_path') or ''}")
            p.write_text("\n".join(lines) + "\n", encoding="utf-8")
            paths.append(str(p))
        return paths

    def backup(self, dest: str | Path) -> str:
        dest = Path(dest)
        dest.parent.mkdir(parents=True, exist_ok=True)
        b = sqlite3.connect(str(dest))
        try:
            self.conn.backup(b)
        finally:
            b.close()
        return str(dest)
