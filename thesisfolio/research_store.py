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
SCHEMA_VERSION = 9

OBSERVATION_KINDS = (
    "news", "announcement", "macro", "weather", "market", "position", "fundamental", "note", "indicator",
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
    interval TEXT NOT NULL DEFAULT 'd',
    settlement_rule TEXT,
    status TEXT NOT NULL DEFAULT 'open',
    statement TEXT,
    probability REAL,
    origin TEXT,
    caliber_json TEXT,
    supersedes_id TEXT,
    frozen_topic TEXT,
    frozen_confidence REAL,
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
    verification_status TEXT,
    verification_reason TEXT,
    provenance_json TEXT,
    created_at TEXT NOT NULL,
    FOREIGN KEY (prediction_id) REFERENCES prediction(id)
);

CREATE TABLE IF NOT EXISTS run (
    id TEXT PRIMARY KEY,
    thesis_id TEXT,
    name TEXT,
    goal TEXT,
    variant TEXT,
    spec_json TEXT,
    status TEXT NOT NULL DEFAULT 'pending',
    command TEXT,
    config_path TEXT,
    data_manifest TEXT,
    data_fingerprint TEXT,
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
    stage TEXT,
    actor TEXT,
    choice TEXT,
    reason TEXT,
    decided_at TEXT,
    created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS opportunity (
    id TEXT PRIMARY KEY,
    thesis_id TEXT,
    symbol TEXT,
    title TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'open',
    note TEXT,
    meta_json TEXT,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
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
        old_version = int(row["value"]) if row is not None else 0
        if old_version > SCHEMA_VERSION:
            raise RuntimeError(f"research.db schema 版本 {old_version} 高于当前程序支持的 {SCHEMA_VERSION}")
        if old_version < 2:
            self._migrate_v2(cur)
        if old_version < 3:
            self._migrate_v3(cur)
        if old_version < 4:
            self._migrate_v4(cur)
        if old_version < 5:
            self._migrate_v5(cur)
        if old_version < 6:
            self._migrate_v6(cur)
        if old_version < 7:
            self._migrate_v7(cur)
        if old_version < 8:
            self._migrate_v8(cur)
        if old_version < 9:
            self._migrate_v9(cur)
        if row is None:
            cur.execute("INSERT INTO meta(key, value) VALUES('schema_version', ?)", (str(SCHEMA_VERSION),))
        elif old_version < SCHEMA_VERSION:
            cur.execute("UPDATE meta SET value=? WHERE key='schema_version'", (str(SCHEMA_VERSION),))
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

    def _add_column_if_missing(self, cur: sqlite3.Cursor, table: str, column: str, decl: str) -> None:
        cols = {r[1] for r in cur.execute(f"PRAGMA table_info({table})").fetchall()}
        if column not in cols:
            cur.execute(f"ALTER TABLE {table} ADD COLUMN {column} {decl}")

    def _migrate_v2(self, cur: sqlite3.Cursor) -> None:
        """v0.2.1/v0.2.2 轻结构扩展：run/decision/prediction 新列 + opportunity 表。"""
        for col, decl in [
            ("goal", "TEXT"), ("command", "TEXT"), ("config_path", "TEXT"),
            ("data_manifest", "TEXT"), ("data_fingerprint", "TEXT"),
        ]:
            self._add_column_if_missing(cur, "run", col, decl)
        for col, decl in [("stage", "TEXT"), ("actor", "TEXT")]:
            self._add_column_if_missing(cur, "decision", col, decl)
        self._add_column_if_missing(cur, "prediction", "interval", "TEXT DEFAULT 'd'")
        cur.execute("""CREATE TABLE IF NOT EXISTS opportunity (
            id TEXT PRIMARY KEY, thesis_id TEXT, symbol TEXT, title TEXT NOT NULL,
            status TEXT NOT NULL DEFAULT 'open', note TEXT, meta_json TEXT,
            created_at TEXT NOT NULL, updated_at TEXT NOT NULL)""")

    def _migrate_v3(self, cur: sqlite3.Cursor) -> None:
        """0.4.3-06：outcome 验证状态/原因/出处；旧行保留并标 legacy_unknown。"""
        for col in ("verification_status", "verification_reason", "provenance_json"):
            self._add_column_if_missing(cur, "outcome", col, "TEXT")
        from .verification_guard import LEGACY_REASON
        cur.execute(
            "UPDATE outcome SET verification_status='legacy_unknown', "
            "verification_reason=COALESCE(verification_reason, ?) "
            "WHERE verification_status IS NULL OR verification_status NOT IN "
            "('verified','manual','legacy_unknown')", (LEGACY_REASON,))

    def _migrate_v4(self, cur: sqlite3.Cursor) -> None:
        """0.4.8：研究问题 + 冻结引用表（判断/连接复用 decision/link）。"""
        from .research_record import SCHEMA_V4
        cur.executescript(SCHEMA_V4)

    def _migrate_v5(self, cur: sqlite3.Cursor) -> None:
        """0.5.0：持续追踪问题/对象/来源/材料关联/检查记录表。"""
        from .tracking import SCHEMA_V5
        cur.executescript(SCHEMA_V5)

    def _migrate_v6(self, cur: sqlite3.Cursor) -> None:
        """0.5.1：定时计划/共用采集状态/运行/缺口/锁表 + 来源口径列。

        迁移只建表，不创建任何计划、不打开旧订阅。"""
        from .tracking_schedule import SCHEMA_V6
        cur.executescript(SCHEMA_V6)
        self._add_column_if_missing(cur, "tracking_source", "caliber", "TEXT")

    def _migrate_v7(self, cur: sqlite3.Cursor) -> None:
        """0.5.2：变化提醒规则/提醒/设置/静音/模型运行/反馈/评估表。

        迁移只建表，自动分析默认关，不打开任何模型调用。"""
        from .tracking_alerts import SCHEMA_V7
        cur.executescript(SCHEMA_V7)

    def _migrate_v8(self, cur: sqlite3.Cursor) -> None:
        """0.6.0：历史案例对照冻结候选/摘要版本表。迁移只建表。"""
        from .history_review import SCHEMA_V8
        cur.executescript(SCHEMA_V8)

    def _migrate_v9(self, cur: sqlite3.Cursor) -> None:
        """v0.7.0：预测冻结列 + 复盘建议表。旧预测提交者无法判明标 legacy，
        单列不进可信统计；迁移不改旧判断内容。"""
        from .prediction_review import PREDICTION_V9_COLUMNS, SCHEMA_V9
        for col, decl in PREDICTION_V9_COLUMNS:
            self._add_column_if_missing(cur, "prediction", col, decl)
        cur.execute("UPDATE prediction SET origin='legacy' "
                    "WHERE origin IS NULL OR origin=''")
        cur.executescript(SCHEMA_V9)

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

    def attach_observation(self, event_id: str, observation_id: str,
                           role: str = "report") -> None:
        """0.4.6：把材料挂到事件并标角色（原文/转载/更正/反证等），可更新角色。"""
        if not self._one("SELECT id FROM event WHERE id=?", (event_id,)):
            raise ValueError(f"event 不存在：{event_id}")
        if not self._one("SELECT id FROM observation WHERE id=?", (observation_id,)):
            raise ValueError(f"observation 不存在：{observation_id}")
        self.conn.execute(
            "INSERT INTO event_observation(event_id,observation_id,role,added_at) "
            "VALUES(?,?,?,?) ON CONFLICT(event_id,observation_id) "
            "DO UPDATE SET role=excluded.role",
            (event_id, observation_id, role, now_iso()))
        self.conn.commit()

    def set_job_status(self, job_id: str, status: str) -> dict:
        """0.4.6：停用/恢复跟踪记录（取消关注不删除材料）。"""
        if not self._one("SELECT id FROM job WHERE id=?", (job_id,)):
            raise ValueError(f"job 不存在：{job_id}")
        self.conn.execute(
            "UPDATE job SET status=?, updated_at=? WHERE id=?",
            (status, now_iso(), job_id))
        self.conn.commit()
        return self._decode_job(
            self._one("SELECT * FROM job WHERE id=?", (job_id,)) or {})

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
        from .prediction_review import decode_prediction
        preds = [decode_prediction(r) for r in self._rows(
            "SELECT * FROM prediction WHERE thesis_id=? ORDER BY created_at", (thesis_id,))]
        for pr in preds:
            pr["outcome"] = self.get_outcome(pr["id"])
        t["predictions"] = preds
        t["decisions"] = self.list_decisions(thesis_id=thesis_id)
        t["experiments"] = self.list_experiments(thesis_id=thesis_id)
        return t

    def list_theses(self, status: str | None = None, symbol: str | None = None,
                    topic: str | None = None, parent_id: str | None = None,
                    limit: int = 200) -> list[dict]:
        where, params = ["1=1"], []
        if status:
            where.append("status=?"); params.append(status)
        if symbol:
            where.append("upper(symbol)=upper(?)"); params.append(symbol)
        if topic:
            where.append("topic=?"); params.append(topic)
        if parent_id:
            where.append("parent_id=?"); params.append(parent_id)
        sql = f"SELECT * FROM thesis WHERE {' AND '.join(where)} ORDER BY updated_at DESC LIMIT ?"
        return self._rows(sql, tuple(params) + (limit,))

    def link_thesis(self, thesis_id: str, parent_id: str | None, reason: str = "link parent") -> dict:
        """设置/清除父问题（走版本化修订，保留历史）。"""
        return self.revise_thesis(thesis_id, reason=reason or "link parent", parent_id=parent_id or None)

    def thesis_children(self, parent_id: str) -> list[dict]:
        return self.list_theses(parent_id=parent_id, limit=10000)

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

    def add_prediction(self, thesis_id: str | None = None, *, symbol: str, direction: str, expiry: Any,
                       target_low: float | None = None, target_high: float | None = None,
                       baseline_price: float | None = None, baseline_at: Any = None,
                       interval: str = "d", settlement_rule: str | None = None,
                       statement: str | None = None, probability: float | None = None,
                       origin: str = "user", caliber: dict | None = None,
                       supersedes_id: str | None = None,
                       topic: str | None = None) -> dict:
        """冻结一条可检验判断（v0.7.0-01）。

        origin='user' 表示用户明确提交（本方法的默认调用方是用户入口）；
        模型推测须 origin='model'，可结算留痕但不进可信统计/校准。
        提交时冻结原话、概率、价格口径与分组快照（主题/信心取当时
        thesis 值），后续 thesis 改判不改变本条分组与评价条件。
        """
        thesis = None
        if thesis_id:
            thesis = self._one("SELECT * FROM thesis WHERE id=?", (thesis_id,))
            if not thesis:
                raise ValueError(f"thesis 不存在：{thesis_id}")
        if direction not in DIRECTIONS:
            raise ValueError(f"方向应为 {DIRECTIONS}")
        if not symbol:
            raise ValueError("prediction 需要 symbol")
        if origin not in ("user", "model"):
            raise ValueError("origin 只能是 user（用户明确提交）或 model（模型推测）")
        if probability is not None and not (0.0 <= float(probability) <= 1.0):
            raise ValueError("probability 须在 0-1（方向事件发生的明确概率）")
        if caliber is not None and not isinstance(caliber, dict):
            raise ValueError("caliber 须是价格口径对象（price_kind/adjust/channel 等）")
        if supersedes_id and not self._one(
                "SELECT id FROM prediction WHERE id=?", (supersedes_id,)):
            raise ValueError(f"被修订的 prediction 不存在：{supersedes_id}")
        now = now_iso()
        pid = self._next_id("PRED", "prediction")
        row = dict(id=pid, thesis_id=thesis_id, symbol=symbol, baseline_at=normalize_dt(baseline_at, now),
                   baseline_price=baseline_price, direction=direction,
                   target_low=target_low, target_high=target_high,
                   expiry=normalize_dt(expiry), interval=interval or "d",
                   settlement_rule=settlement_rule, status="open",
                   statement=statement,
                   probability=float(probability) if probability is not None else None,
                   origin=origin,
                   caliber_json=self._dumps(caliber) if caliber else None,
                   supersedes_id=supersedes_id,
                   frozen_topic=topic if topic is not None else (thesis or {}).get("topic"),
                   frozen_confidence=(thesis or {}).get("confidence"),
                   created_at=now)
        self.conn.execute(
            "INSERT INTO prediction(id,thesis_id,symbol,baseline_at,baseline_price,direction,target_low,"
            "target_high,expiry,interval,settlement_rule,status,statement,probability,origin,caliber_json,"
            "supersedes_id,frozen_topic,frozen_confidence,created_at) VALUES(:id,:thesis_id,:symbol,:baseline_at,"
            ":baseline_price,:direction,:target_low,:target_high,:expiry,:interval,:settlement_rule,:status,"
            ":statement,:probability,:origin,:caliber_json,:supersedes_id,:frozen_topic,:frozen_confidence,"
            ":created_at)", row)
        if thesis_id:
            self.add_link("thesis", thesis_id, "prediction", pid, "predicts")
        self.conn.commit()
        from .prediction_review import decode_prediction
        return decode_prediction(row)

    def revise_prediction(self, prediction_id: str, **changes) -> dict:
        """改判新建记录（v0.7.0-01）：旧判断原样保留，分组不跟随新版本。

        未指定的条款继承旧记录；分组快照按修订时 thesis 当前值重新冻结。
        """
        old = self._one("SELECT * FROM prediction WHERE id=?", (prediction_id,))
        if not old:
            raise ValueError(f"prediction 不存在：{prediction_id}")
        allowed = {"symbol", "direction", "expiry", "target_low", "target_high",
                   "baseline_price", "baseline_at", "interval", "settlement_rule",
                   "statement", "probability", "caliber", "topic", "thesis_id"}
        unknown = set(changes) - allowed
        if unknown:
            raise ValueError(f"revise_prediction 不支持修改：{sorted(unknown)}")
        from .prediction_review import decode_prediction
        old = decode_prediction(old)
        kw = {k: old.get(k) for k in
              ("symbol", "direction", "expiry", "target_low", "target_high",
               "baseline_price", "baseline_at", "interval", "settlement_rule",
               "statement", "probability")}
        kw["caliber"] = old.get("caliber")
        kw.update(changes)
        thesis_id = kw.pop("thesis_id", old.get("thesis_id"))
        return self.add_prediction(thesis_id, origin="user",
                                   supersedes_id=prediction_id, **kw)

    # ---------------- 通用 link / job / decision / run ----------------
    def add_link(self, from_type: str, from_id: str, to_type: str, to_id: str,
                 relation: str, note: str | None = None) -> None:
        self.conn.execute(
            "INSERT OR IGNORE INTO link(from_type,from_id,to_type,to_id,relation,note,created_at) "
            "VALUES(?,?,?,?,?,?,?)", (from_type, from_id, to_type, to_id, relation, note, now_iso()))

    def list_links(self, from_type: str | None = None, from_id: str | None = None,
                   to_type: str | None = None, to_id: str | None = None, limit: int = 500) -> list[dict]:
        where, params = ["1=1"], []
        for col, val in (("from_type", from_type), ("from_id", from_id), ("to_type", to_type), ("to_id", to_id)):
            if val:
                where.append(f"{col}=?"); params.append(val)
        return self._rows(f"SELECT * FROM link WHERE {' AND '.join(where)} ORDER BY created_at DESC LIMIT ?",
                          tuple(params) + (limit,))

    # ---------------- v0.2.1 研究实验 / run（模型自主） ----------------
    @staticmethod
    def _dumps(value: Any) -> str | None:
        if value is None:
            return None
        if isinstance(value, str):
            return value
        return json.dumps(value, ensure_ascii=False, sort_keys=True, default=str)

    @staticmethod
    def _maybe_json(text: str | None) -> Any:
        if text is None:
            return None
        try:
            return json.loads(text)
        except Exception:
            return text

    def _decode_run(self, row: dict) -> dict:
        out = dict(row)
        for k in ("spec_json", "result_json", "data_manifest", "meta_json"):
            if k in out:
                out[k[:-5] if k.endswith("_json") else k] = self._maybe_json(out.get(k))
        return out

    def create_experiment(self, name: str, *, thesis_id: str | None = None, goal: str | None = None,
                          spec: Any = None, status: str = "pending", command: str | None = None,
                          config_path: str | None = None, data_manifest: Any = None,
                          data_fingerprint: str | None = None, result: Any = None,
                          artifact_path: str | None = None, variant: str | None = None) -> dict:
        name = (name or "").strip()
        if not name:
            raise ValueError("experiment 需要 name")
        if thesis_id and not self._one("SELECT id FROM thesis WHERE id=?", (thesis_id,)):
            raise ValueError(f"thesis 不存在：{thesis_id}")
        manifest_text = self._dumps(data_manifest) if data_manifest is not None else None
        if manifest_text and not data_fingerprint:
            data_fingerprint = hashlib.sha256(manifest_text.encode("utf-8")).hexdigest()[:16]
        now = now_iso()
        rid = self._next_id("RUN", "run")
        row = dict(id=rid, thesis_id=thesis_id, name=name, goal=goal, variant=variant,
                   spec_json=self._dumps(spec) if spec is not None else "{}", status=status,
                   command=command, config_path=config_path, data_manifest=manifest_text,
                   data_fingerprint=data_fingerprint,
                   result_json=self._dumps(result) if result is not None else None,
                   artifact_path=artifact_path, created_at=now, updated_at=now)
        self.conn.execute(
            "INSERT INTO run(id,thesis_id,name,goal,variant,spec_json,status,command,config_path,"
            "data_manifest,data_fingerprint,result_json,artifact_path,created_at,updated_at) "
            "VALUES(:id,:thesis_id,:name,:goal,:variant,:spec_json,:status,:command,:config_path,"
            ":data_manifest,:data_fingerprint,:result_json,:artifact_path,:created_at,:updated_at)", row)
        if thesis_id:
            self.add_link("thesis", thesis_id, "run", rid, "experiment")
        self.conn.commit()
        return self._decode_run(self._one("SELECT * FROM run WHERE id=?", (rid,)) or {})

    def update_experiment(self, run_id: str, **changes) -> dict:
        cur = self._one("SELECT * FROM run WHERE id=?", (run_id,))
        if not cur:
            raise ValueError(f"experiment 不存在：{run_id}")
        allowed = {"name", "goal", "variant", "spec_json", "status", "command", "config_path",
                   "data_manifest", "data_fingerprint", "result_json", "artifact_path"}
        # 接受友好参数 spec/result/data_manifest -> *_json
        mapping = {"spec": "spec_json", "result": "result_json", "data_manifest": "data_manifest"}
        for k, target in mapping.items():
            if k in changes and changes[k] is not None:
                changes[target] = self._dumps(changes[k])
        updates = {}
        for k, v in changes.items():
            if k in allowed and v is not None:
                updates[k] = v
        if not updates:
            raise ValueError("没有可更新的 experiment 字段")
        updates["updated_at"] = now_iso()
        self.conn.execute(f"UPDATE run SET {', '.join(f'{k}=?' for k in updates)} WHERE id=?",
                          tuple(updates.values()) + (run_id,))
        self.conn.commit()
        return self._decode_run(self._one("SELECT * FROM run WHERE id=?", (run_id,)) or {})

    def get_experiment(self, run_id: str) -> dict | None:
        row = self._one("SELECT * FROM run WHERE id=?", (run_id,))
        return self._decode_run(row) if row else None

    def list_experiments(self, thesis_id: str | None = None, status: str | None = None,
                         limit: int = 200) -> list[dict]:
        where, params = ["1=1"], []
        if thesis_id:
            where.append("thesis_id=?"); params.append(thesis_id)
        if status:
            where.append("status=?"); params.append(status)
        rows = self._rows(f"SELECT * FROM run WHERE {' AND '.join(where)} ORDER BY created_at DESC LIMIT ?",
                          tuple(params) + (limit,))
        return [self._decode_run(r) for r in rows]

    def compare_experiments(self, ids: list[str]) -> list[dict]:
        return [self.get_experiment(i) or {"id": i, "missing": True} for i in ids]

    def experiment_stats(self, run_id: str) -> dict:
        """可选统计辅助：样本量/t 值/近似 luck-bar，仅作参考，不阻断研究。"""
        import math
        exp = self.get_experiment(run_id)
        if not exp:
            raise ValueError(f"experiment 不存在：{run_id}")
        result = exp.get("result")
        result = result if isinstance(result, dict) else {}
        returns = result.get("returns")
        if not isinstance(returns, list):
            returns = []
        vals = [float(x) for x in returns if isinstance(x, (int, float))]
        n = len(vals)
        mean = sum(vals) / n if n else None
        std = None
        t_stat = None
        if n > 1:
            var = sum((x - mean) ** 2 for x in vals) / (n - 1)
            std = math.sqrt(var)
            if std > 0:
                t_stat = mean / (std / math.sqrt(n))
        # 同一 thesis（或同类）已有实验数作为尝试次数参考
        if exp.get("thesis_id"):
            trials = len(self.list_experiments(thesis_id=exp["thesis_id"], limit=10000))
        else:
            trials = len(self.list_experiments(limit=10000))
        luck_t = math.sqrt(2 * math.log(max(trials, 1))) + 0.5
        return {
            "experiment_id": run_id, "sample_size": n, "mean": mean, "std": std,
            "t_stat": t_stat, "trial_count_reference": trials, "approx_luck_t": luck_t,
            "above_luck_bar": (t_stat is not None and t_stat >= luck_t),
            "advisory": True,
            "note": "参考指标，不是强制门禁；模型可自行决定是否采信/继续研究",
        }

    # ---------------- v0.2.2 决策 / opportunity / prediction / outcome / stats ----------------
    def add_decision(self, *, choice: str | None = None, thesis_id: str | None = None,
                     opportunity_id: str | None = None, role: str | None = None,
                     stage: str | None = None, actor: str | None = None, reason: str | None = None,
                     decided_at: Any = None) -> dict:
        if thesis_id and not self._one("SELECT id FROM thesis WHERE id=?", (thesis_id,)):
            raise ValueError(f"thesis 不存在：{thesis_id}")
        if opportunity_id and not self._one("SELECT id FROM opportunity WHERE id=?", (opportunity_id,)):
            raise ValueError(f"opportunity 不存在：{opportunity_id}")
        if not (choice or reason or role or stage or actor):
            raise ValueError("decision 至少需要 choice/reason 或 role/stage/actor")
        now = now_iso()
        did = self._next_id("DEC", "decision")
        row = dict(id=did, thesis_id=thesis_id, opportunity_id=opportunity_id,
                   role=role or stage or actor or "note", stage=stage, actor=actor,
                   choice=choice, reason=reason, decided_at=normalize_dt(decided_at, now), created_at=now)
        self.conn.execute(
            "INSERT INTO decision(id,thesis_id,opportunity_id,role,stage,actor,choice,reason,decided_at,created_at) "
            "VALUES(:id,:thesis_id,:opportunity_id,:role,:stage,:actor,:choice,:reason,:decided_at,:created_at)", row)
        self.conn.commit()
        return row

    def list_decisions(self, thesis_id: str | None = None, opportunity_id: str | None = None,
                       limit: int = 200) -> list[dict]:
        where, params = ["1=1"], []
        if thesis_id:
            where.append("thesis_id=?"); params.append(thesis_id)
        if opportunity_id:
            where.append("opportunity_id=?"); params.append(opportunity_id)
        return self._rows(f"SELECT * FROM decision WHERE {' AND '.join(where)} ORDER BY decided_at DESC, id DESC LIMIT ?",
                          tuple(params) + (limit,))

    def add_opportunity(self, title: str, *, symbol: str | None = None, thesis_id: str | None = None,
                        status: str = "open", note: str | None = None, meta: Any = None) -> dict:
        title = (title or "").strip()
        if not title:
            raise ValueError("opportunity 需要 title")
        if thesis_id and not self._one("SELECT id FROM thesis WHERE id=?", (thesis_id,)):
            raise ValueError(f"thesis 不存在：{thesis_id}")
        now = now_iso()
        oid = self._next_id("OPP", "opportunity")
        row = dict(id=oid, thesis_id=thesis_id, symbol=symbol, title=title, status=status, note=note,
                   meta_json=self._dumps(meta) if meta is not None else None, created_at=now, updated_at=now)
        self.conn.execute(
            "INSERT INTO opportunity(id,thesis_id,symbol,title,status,note,meta_json,created_at,updated_at) "
            "VALUES(:id,:thesis_id,:symbol,:title,:status,:note,:meta_json,:created_at,:updated_at)", row)
        self.conn.commit()
        return self._decode_run(row)

    def update_opportunity(self, opp_id: str, **changes) -> dict:
        cur = self._one("SELECT * FROM opportunity WHERE id=?", (opp_id,))
        if not cur:
            raise ValueError(f"opportunity 不存在：{opp_id}")
        allowed = {"title", "symbol", "thesis_id", "status", "note"}
        updates = {k: v for k, v in changes.items() if k in allowed and v is not None}
        if "meta" in changes and changes["meta"] is not None:
            updates["meta_json"] = self._dumps(changes["meta"])
        if not updates:
            raise ValueError("没有可更新的 opportunity 字段")
        updates["updated_at"] = now_iso()
        self.conn.execute(f"UPDATE opportunity SET {', '.join(f'{k}=?' for k in updates)} WHERE id=?",
                          tuple(updates.values()) + (opp_id,))
        self.conn.commit()
        return self._decode_run(self._one("SELECT * FROM opportunity WHERE id=?", (opp_id,)) or {})

    def list_opportunities(self, status: str | None = None, limit: int = 200) -> list[dict]:
        if status:
            rows = self._rows("SELECT * FROM opportunity WHERE status=? ORDER BY updated_at DESC LIMIT ?", (status, limit))
        else:
            rows = self._rows("SELECT * FROM opportunity ORDER BY updated_at DESC LIMIT ?", (limit,))
        return [self._decode_run(r) for r in rows]

    def list_predictions(self, status: str | None = None, thesis_id: str | None = None,
                         limit: int = 500) -> list[dict]:
        where, params = ["1=1"], []
        if status:
            where.append("status=?"); params.append(status)
        if thesis_id:
            where.append("thesis_id=?"); params.append(thesis_id)
        rows = self._rows(f"SELECT * FROM prediction WHERE {' AND '.join(where)} ORDER BY created_at DESC LIMIT ?",
                          tuple(params) + (limit,))
        from .prediction_review import decode_prediction
        out = []
        for r in rows:
            r = decode_prediction(r)
            r["outcome"] = self.get_outcome(r["id"])
            out.append(r)
        return out

    @staticmethod
    def _decode_outcome(row: dict | None) -> dict | None:
        if row is None:
            return None
        from .verification_guard import LABELS, LEGACY_REASON, classify_outcome
        out = dict(row)
        out["verification_status"] = classify_outcome(out)
        out["verification_label"] = LABELS[out["verification_status"]]
        if out["verification_status"] == "legacy_unknown" and not out.get("verification_reason"):
            out["verification_reason"] = LEGACY_REASON
        out["provenance"] = ResearchStore._maybe_json(out.get("provenance_json"))
        return out

    def get_outcome(self, prediction_id: str) -> dict | None:
        """首选 outcome：已验证优先，其次最新手填/旧记录（其余行保留在 list_outcomes）。"""
        row = self._one(
            "SELECT * FROM outcome WHERE prediction_id=? "
            "ORDER BY (verification_status='verified') DESC, settled_at DESC, id DESC LIMIT 1",
            (prediction_id,))
        return self._decode_outcome(row)

    def record_outcome(self, prediction_id: str, *, settled_at: Any, price: float | None,
                       change_pct: float | None, direction_hit: int | None,
                       max_adverse: float | None = None, note: str | None = None,
                       verification_status: str = "manual",
                       verification_reason: str | None = None,
                       provenance: dict | None = None) -> dict:
        """写入 outcome。默认人工补录（manual）：保留记录但不关预测、不进可信统计。

        只有带完整 provenance（合约/口径/覆盖/基准与到期根）才可标 verified，
        且只有 verified 才把预测标 settled。已有 verified 不被覆盖；已有
        manual/legacy 时 verified 可 supersede，旧行保留。
        """
        from .verification_guard import MANUAL_REASON, validate_verified_provenance
        pred = self._one("SELECT * FROM prediction WHERE id=?", (prediction_id,))
        if not pred:
            raise ValueError(f"prediction 不存在：{prediction_id}")
        if verification_status not in ("verified", "manual"):
            raise ValueError(f"verification_status 只能由系统定为 verified/manual：{verification_status}")
        if verification_status == "verified":
            validate_verified_provenance(provenance, pred)
        existing = self.get_outcome(prediction_id)
        if existing and verification_status == "manual":
            return existing
        if existing and existing["verification_status"] == "verified":
            # 同一结算输入重跑不重复计数；数据修订（指纹变化）才写新结果，
            # 旧结果保留可回查，统计只数最新一条（v0.7.0-02）
            old_fp = (existing.get("provenance") or {}).get("input_fingerprint")
            new_fp = (provenance or {}).get("input_fingerprint")
            if not new_fp or new_fp == old_fp:
                return existing
        now = now_iso()
        oid = self._next_id("OUT", "outcome")
        row = dict(id=oid, prediction_id=prediction_id, settled_at=normalize_dt(settled_at, now),
                   price=price, change_pct=change_pct, direction_hit=direction_hit,
                   max_adverse=max_adverse, note=note,
                   verification_status=verification_status,
                   verification_reason=verification_reason or (
                       None if verification_status == "verified" else MANUAL_REASON),
                   provenance_json=self._dumps(provenance) if provenance else None,
                   created_at=now)
        self.conn.execute(
            "INSERT INTO outcome(id,prediction_id,settled_at,price,change_pct,direction_hit,"
            "max_adverse,note,verification_status,verification_reason,provenance_json,created_at) "
            "VALUES(:id,:prediction_id,:settled_at,:price,:change_pct,:direction_hit,:max_adverse,"
            ":note,:verification_status,:verification_reason,:provenance_json,:created_at)", row)
        if verification_status == "verified":
            self.conn.execute("UPDATE prediction SET status='settled' WHERE id=?", (prediction_id,))
        self.conn.commit()
        return self._decode_outcome(row)

    def list_outcomes(self, limit: int = 500) -> list[dict]:
        rows = self._rows(
            "SELECT o.*, p.symbol, p.direction, p.thesis_id, p.target_low, p.target_high, p.expiry, p.baseline_price "
            "FROM outcome o JOIN prediction p ON p.id=o.prediction_id ORDER BY o.settled_at DESC, o.id DESC LIMIT ?",
            (limit,))
        return [self._decode_outcome(r) for r in rows]

    # ---------------- v0.3.0 通用原语 record / query / monitor ----------------
    @staticmethod
    def _decode_job(row: dict) -> dict:
        out = dict(row)
        if "payload_json" in out:
            out["payload"] = ResearchStore._maybe_json(out.get("payload_json"))
        return out

    def add_monitor(self, payload: dict) -> dict:
        if not isinstance(payload, dict) or not payload:
            raise ValueError("monitor payload 需要是非空 JSON 对象")
        if not any(k in payload for k in ("name", "title", "symbols", "symbol", "keywords", "thresholds", "topics", "topic")):
            raise ValueError("monitor 至少需要 name/title/symbol(s)/keywords/thresholds/topics 之一")
        now = now_iso()
        jid = self._next_id("MON", "job")
        row = dict(id=jid, kind="monitor", due_at=normalize_dt(payload.get("next_run_at") or payload.get("due_at")),
                   status=str(payload.get("status") or "active"), payload_json=self._dumps(payload),
                   attempts=0, last_error=None, created_at=now, updated_at=now)
        self.conn.execute(
            "INSERT INTO job(id,kind,due_at,status,payload_json,attempts,last_error,created_at,updated_at) "
            "VALUES(:id,:kind,:due_at,:status,:payload_json,:attempts,:last_error,:created_at,:updated_at)", row)
        self.conn.commit()
        return self._decode_job(row)

    def list_monitors(self, status: str | None = None, limit: int = 200) -> list[dict]:
        if status:
            rows = self._rows("SELECT * FROM job WHERE kind='monitor' AND status=? ORDER BY updated_at DESC LIMIT ?",
                              (status, limit))
        else:
            rows = self._rows("SELECT * FROM job WHERE kind='monitor' ORDER BY updated_at DESC LIMIT ?", (limit,))
        return [self._decode_job(r) for r in rows]

    def record(self, kind: str, payload: Any) -> dict:
        """统一写入原语：按 kind 分发到现有业务方法，并对每种 kind 做内部 schema/必填校验。"""
        kind = str(kind or "").strip().lower()
        if isinstance(payload, str):
            try:
                payload = json.loads(payload)
            except json.JSONDecodeError as e:
                raise ValueError(f"payload 不是合法 JSON：{e}")
        if not isinstance(payload, dict):
            raise ValueError("record payload 必须是 JSON 对象")
        p = dict(payload)
        if kind in ("observation", "obs", "ingest"):
            return self.ingest_observation(
                title=p.get("title", ""), content=p.get("content", ""), kind=p.get("kind", "auto"),
                source=p.get("source"), url=p.get("url"), occurred_at=p.get("occurred_at"),
                published_at=p.get("published_at"), first_seen_at=p.get("first_seen_at"),
                tradable_at=p.get("tradable_at"), metadata=p.get("metadata"),
                event_id=p.get("event_id"), event_title=p.get("event_title"),
                event_status=p.get("event_status", "reported"))
        if kind == "event":
            if not p.get("title"):
                raise ValueError("record(event) 需要 title")
            ev = self._find_or_create_event(
                p["title"], event_status=p.get("status", "reported"),
                occurred_at=p.get("occurred_at"), source_observation_id=p.get("source_observation_id"))
            if p.get("summary"):
                ev = self.update_event(ev["id"], p.get("status", ev.get("status", "reported")),
                                       summary=p.get("summary"), reason=p.get("reason"))
            self.conn.commit()
            return self._one("SELECT * FROM event WHERE id=?", (ev["id"],)) or {}
        if kind in ("event_update", "event_status"):
            if not p.get("id") and not p.get("event_id"):
                raise ValueError("record(event_update) 需要 id/event_id")
            ev = self.update_event(p.get("id") or p.get("event_id"), p.get("status", "revised"),
                                   summary=p.get("summary"), reason=p.get("reason"),
                                   source_observation_id=p.get("source_observation_id"))
            return ev
        if kind in ("thesis", "thesis_create"):
            required = ("title", "falsify_if")
            missing = [k for k in required if not p.get(k)]
            if missing:
                raise ValueError(f"record(thesis) 缺少必填字段：{missing}")
            return self.create_thesis(
                p["title"], falsify_if=p["falsify_if"], symbol=p.get("symbol"), topic=p.get("topic"),
                direction=p.get("direction"), confidence=p.get("confidence"), horizon=p.get("horizon"),
                reverse_if=p.get("reverse_if"), next_review_at=p.get("next_review_at"),
                question=p.get("question"), parent_id=p.get("parent_id"))
        if kind in ("thesis_revise", "thesis_update"):
            tid = p.get("id") or p.get("thesis_id")
            if not tid:
                raise ValueError("record(thesis_revise) 需要 id/thesis_id")
            reason = p.get("reason")
            if not reason:
                raise ValueError("record(thesis_revise) 需要 reason")
            changes = {k: v for k, v in p.items()
                       if k in {"title", "question", "parent_id", "symbol", "topic", "direction", "confidence",
                                "horizon", "falsify_if", "reverse_if", "next_review_at", "status"} and v is not None}
            return self.revise_thesis(tid, reason=reason, **changes)
        if kind in ("evidence", "evidence_add"):
            if not p.get("title") or not p.get("stance"):
                raise ValueError("record(evidence) 需要 title、stance")
            return self.add_evidence(
                p.get("thesis_id") or p.get("thesis"), p["stance"], p["title"], url=p.get("url"),
                excerpt=p.get("excerpt"), content=p.get("content"), raw_path=p.get("raw_path"),
                event_id=p.get("event_id"), published_at=p.get("published_at"))
        if kind in ("prediction", "prediction_add"):
            if not p.get("symbol") or not p.get("direction") or not p.get("expiry"):
                raise ValueError("record(prediction) 需要 symbol、direction、expiry")
            # 通用 record 默认是模型推测，不自动算用户预测；声称用户明确
            # 提交必须带用户原话 statement（v0.7.0-01）
            origin = p.get("origin") or "model"
            if origin == "user" and not str(p.get("statement") or "").strip():
                raise ValueError("record(prediction) origin=user 需要 statement（用户原话），"
                                 "否则按模型推测记录")
            return self.add_prediction(
                p.get("thesis_id") or p.get("thesis"), symbol=p["symbol"], direction=p["direction"],
                expiry=p["expiry"], target_low=p.get("target_low"), target_high=p.get("target_high"),
                baseline_price=p.get("baseline_price"), baseline_at=p.get("baseline_at"),
                interval=p.get("interval", "d"), settlement_rule=p.get("settlement_rule"),
                statement=p.get("statement"), probability=p.get("probability"),
                origin=origin, caliber=p.get("caliber"), topic=p.get("topic"))
        if kind in ("decision", "decision_add"):
            return self.add_decision(
                choice=p.get("choice"), thesis_id=p.get("thesis_id") or p.get("thesis"),
                opportunity_id=p.get("opportunity_id") or p.get("opportunity"),
                role=p.get("role"), stage=p.get("stage"), actor=p.get("actor"),
                reason=p.get("reason"), decided_at=p.get("decided_at"))
        if kind in ("run", "experiment", "experiment_add"):
            if not p.get("name"):
                raise ValueError("record(run/experiment) 需要 name")
            return self.create_experiment(
                p["name"], thesis_id=p.get("thesis_id") or p.get("thesis"), goal=p.get("goal"),
                variant=p.get("variant"), spec=p.get("spec", p.get("spec_json")),
                status=p.get("status", "pending"), command=p.get("command"),
                config_path=p.get("config_path"), data_manifest=p.get("data_manifest"),
                data_fingerprint=p.get("data_fingerprint"), result=p.get("result", p.get("result_json")),
                artifact_path=p.get("artifact_path"))
        if kind in ("experiment_update", "run_update"):
            rid = p.get("id") or p.get("run_id")
            if not rid:
                raise ValueError("record(experiment_update) 需要 id")
            changes = {k: v for k, v in p.items() if k != "id" and v is not None}
            return self.update_experiment(rid, **changes)
        if kind == "outcome":
            if not p.get("prediction_id"):
                raise ValueError("record(outcome) 需要 prediction_id")
            # 通用 record 不能自行标已验证：声称 verified/provenance 也按人工补录保存
            claimed = (p.get("verification_status") == "verified" or p.get("verified")
                       or p.get("provenance"))
            from .verification_guard import MANUAL_REASON
            reason = ("通用 record 不能把 outcome 标为已验证，已按人工补录待核对保存；"
                      + MANUAL_REASON) if claimed else MANUAL_REASON
            return self.record_outcome(
                p["prediction_id"], settled_at=p.get("settled_at"), price=p.get("price"),
                change_pct=p.get("change_pct"), direction_hit=p.get("direction_hit"),
                max_adverse=p.get("max_adverse"), note=p.get("note"),
                verification_status="manual", verification_reason=reason)
        if kind in ("opportunity", "opportunity_add"):
            if not p.get("title"):
                raise ValueError("record(opportunity) 需要 title")
            return self.add_opportunity(
                p["title"], symbol=p.get("symbol"), thesis_id=p.get("thesis_id") or p.get("thesis"),
                status=p.get("status", "open"), note=p.get("note"), meta=p.get("meta"))
        if kind == "link":
            for k in ("from_type", "from_id", "to_type", "to_id", "relation"):
                if not p.get(k):
                    raise ValueError(f"record(link) 缺少 {k}")
            self.add_link(p["from_type"], p["from_id"], p["to_type"], p["to_id"], p["relation"], note=p.get("note"))
            self.conn.commit()
            return {"from_type": p["from_type"], "from_id": p["from_id"], "to_type": p["to_type"],
                    "to_id": p["to_id"], "relation": p["relation"], "note": p.get("note")}
        if kind in ("monitor", "subscribe"):
            return self.add_monitor(p)
        if kind in ("question", "research_question"):
            from .research_record import ResearchRecords
            return ResearchRecords(self).freeze_question(
                p.get("question") or p.get("text") or "", citations=p.get("citations"),
                session_ref=p.get("session_ref"), symbol=p.get("symbol"),
                topic=p.get("topic"), model=p.get("model"))
        if kind in ("judgment", "judgement", "note_judgment"):
            from .research_record import ResearchRecords
            return ResearchRecords(self).save_judgment(
                p.get("text") or p.get("choice") or "",
                question_id=p.get("question_id"), question=p.get("question"),
                author=p.get("author") or "user", symbol=p.get("symbol"),
                topic=p.get("topic"), citations=p.get("citations"),
                session_ref=p.get("session_ref"))
        raise ValueError(f"不支持的 record kind：{kind}；可用：observation/event/event_update/thesis/thesis_revise/"
                         "evidence/prediction/decision/run/experiment/experiment_update/outcome/opportunity/link/monitor/question/judgment")

    def query(self, text: str | None = None, *, kinds: list[str] | str | None = None,
              symbol: str | None = None, topic: str | None = None, status: str | None = None,
              start: Any = None, end: Any = None, limit: int = 50, brief: bool = False) -> dict:
        """统一检索原语：search 模式或 brief 模式（等价于旧 search / context）。"""
        text = (text or "").strip()
        if isinstance(kinds, str):
            kinds = [k.strip().lower() for k in kinds.replace("，", ",").split(",") if k.strip()]
        if brief:
            ctx = self.build_context(text, symbol=symbol, topic=topic, limit=limit)
            return {"mode": "brief", **ctx}
        if kinds and "question" in kinds:
            from .research_record import ResearchRecords
            records = ResearchRecords(self).search_records(
                text, symbol=symbol, topic=topic, start=start, end=end, limit=limit)
            results = [{"kind": "question", "id": r["id"], "title": r["question"],
                        "snippet": "；".join(j["text"] for j in r["judgments"])[:240]}
                       for r in records]
            return {"mode": "search", "query": text, "count": len(results),
                    "results": results, "records": records}
        results = self.search(text, kinds=kinds, symbol=symbol, topic=topic, limit=max(limit * 3, limit) if (status or start or end) else limit)
        if status or start or end:
            start_n = normalize_dt(start) if start else None
            end_n = normalize_dt(end) if end else None
            filtered = []
            for r in results:
                rec = self._filter_record(r["kind"], r["id"])
                if not rec:
                    continue
                if status and str(rec.get("status") or "") != status:
                    continue
                ts = self._filter_ts(r["kind"], rec)
                if start_n and (not ts or ts < start_n):
                    continue
                if end_n and (not ts or ts > end_n):
                    continue
                filtered.append(r)
            results = filtered[:limit]
        return {"mode": "search", "query": text, "count": len(results), "results": results[:limit]}

    def _filter_record(self, kind: str, ref_id: str) -> dict | None:
        table = {"observation": "observation", "event": "event", "thesis": "thesis",
                 "evidence": "evidence", "run": "run", "decision": "decision",
                 "opportunity": "opportunity"}.get(kind)
        if not table:
            return None
        return self._one(f"SELECT * FROM {table} WHERE id=?", (ref_id,))

    @staticmethod
    def _filter_ts(kind: str, rec: dict) -> str | None:
        for col in ("published_at", "decided_at", "first_seen_at", "updated_at", "created_at", "fetched_at"):
            val = rec.get(col)
            if val:
                try:
                    return normalize_dt(val)
                except Exception:
                    return str(val)
        return None

    def stats(self, now: Any = None) -> dict:
        """可解释统计（v0.7.0-03）：只数用户明确提交且已验证的预测。

        每条样本为什么纳入或跳过都可查：samples 逐条带原话/概率/冻结
        分组与结算出处，分组带 prediction_ids 可回原证据；excluded 逐条
        给未纳入类别与原因，missing_reasons 汇总。校准只对明确概率且
        可判定的样本；样本不足只显示原始记录与局限，不生成肯定结论。
        settled/hit_rate/by_* 为兼容旧 UI 的字段名，口径为上述可信样本；
        手填/旧记录单列 pending_review。关闭统计只保留原始记录与结果。
        """
        from .prediction_review import (EXCLUDED_LABELS, assessment,
                                        calibration, decode_prediction)
        now_norm = normalize_dt(now) if now else None
        preds = [decode_prediction(r) for r in self._rows(
            "SELECT * FROM prediction ORDER BY created_at")]
        outcomes = self._rows("SELECT * FROM outcome ORDER BY settled_at, id")
        by_pred: dict[str, list[dict]] = {}
        for o in outcomes:
            o = self._decode_outcome(o)
            by_pred.setdefault(o["prediction_id"], []).append(o)
        samples, excluded, pending_review = [], [], []
        manual_n = legacy_n = 0
        for p in preds:
            rows = by_pred.get(p["id"], [])
            manual_n += sum(1 for o in rows if o["verification_status"] == "manual")
            legacy_n += sum(1 for o in rows if o["verification_status"] == "legacy_unknown")
            verified = [o for o in rows if o["verification_status"] == "verified"
                        and o.get("direction_hit") is not None]
            if p.get("origin") == "user" and verified:
                chosen = verified[-1]  # 数据修订后只数最新一条，旧结果保留回查
                samples.append({
                    "prediction_id": p["id"], "thesis_id": p.get("thesis_id"),
                    "statement": p.get("statement"), "symbol": p.get("symbol"),
                    "direction": p.get("direction"),
                    "probability": p.get("probability"),
                    "baseline_at": p.get("baseline_at"), "expiry": p.get("expiry"),
                    "frozen_topic": p.get("frozen_topic"),
                    "frozen_confidence": p.get("frozen_confidence"),
                    "supersedes_id": p.get("supersedes_id"),
                    "outcome_id": chosen["id"],
                    "settled_at": chosen.get("settled_at"),
                    "outcome_price": chosen.get("price"),
                    "direction_hit": chosen.get("direction_hit"),
                    "change_pct": chosen.get("change_pct"),
                    "max_adverse": chosen.get("max_adverse"),
                    "provenance": chosen.get("provenance"),
                })
                continue
            if p.get("origin") != "user":
                category = "not_user_submitted"
            elif any(o["verification_status"] == "manual" for o in rows):
                category = "manual_outcome"
            elif rows or p.get("status") == "settled":
                category = "legacy_outcome"
            elif now_norm and p.get("expiry") and str(p["expiry"]) <= now_norm:
                category = "expired_unverified"
            elif now_norm and p.get("expiry"):
                category = "not_due"
            else:
                category = "unverified"
            excluded.append({
                "prediction_id": p["id"], "symbol": p.get("symbol"),
                "direction": p.get("direction"), "expiry": p.get("expiry"),
                "origin": p.get("origin"), "category": category,
                "reason": EXCLUDED_LABELS[category],
            })
            if category in ("manual_outcome", "legacy_outcome"):
                chosen = rows[-1] if rows else None
                pending_review.append({
                    "prediction_id": p["id"], "symbol": p.get("symbol"),
                    "direction": p.get("direction"), "expiry": p.get("expiry"),
                    "prediction_status": p.get("status"),
                    "outcome_id": chosen["id"] if chosen else None,
                    "verification_status": (chosen["verification_status"] if chosen
                                            else "legacy_unknown"),
                    "verification_label": (chosen["verification_label"] if chosen
                                           else "旧记录·状态无法判明"),
                    "reason": (chosen.get("verification_reason") if chosen else
                               "预测已标 settled 但无 outcome 记录，状态无法判明"),
                    "direction_hit": chosen.get("direction_hit") if chosen else None,
                })
        hits = sum(1 for x in samples if int(x["direction_hit"]) == 1)

        def group(key_fn):
            out: dict = {}
            for x in samples:
                k = key_fn(x)
                g = out.setdefault(k, {"n": 0, "hits": 0, "prediction_ids": []})
                g["n"] += 1; g["hits"] += int(x["direction_hit"] == 1)
                g["prediction_ids"].append(x["prediction_id"])
            for g in out.values():
                g["hit_rate"] = (g["hits"] / g["n"]) if g["n"] else None
            return out

        def mean_of(key):
            vals = [float(x[key]) for x in samples if x.get(key) is not None]
            return sum(vals) / len(vals) if vals else None

        missing: dict[str, int] = {}
        for e in excluded:
            missing[e["category"]] = missing.get(e["category"], 0) + 1
        return {
            "total_predictions": len(preds),
            "settled": len(samples), "verified": len(samples),
            "open": sum(1 for p in preds if p.get("status") == "open"),
            "hits": hits, "hit_rate": (hits / len(samples)) if samples else None,
            "mean_change_pct": mean_of("change_pct"),
            "mean_max_adverse": mean_of("max_adverse"),
            "samples": samples,
            "excluded": excluded, "excluded_count": len(excluded),
            "missing_reasons": missing,
            "calibration": calibration(samples),
            "assessment": assessment(len(samples), hits, len(excluded)),
            "manual_outcomes": manual_n,
            "legacy_unknown_outcomes": legacy_n,
            "pending_review": pending_review,
            "pending_review_count": len(pending_review),
            "by_symbol": group(lambda x: x.get("symbol") or "unknown"),
            "by_direction": group(lambda x: x.get("direction") or "unknown"),
            # 分组用提交时冻结快照，thesis 后续改判不串组；未冻结单列
            "by_topic": group(lambda x: x.get("frozen_topic") or "unassigned"),
            "by_confidence": group(lambda x: (
                "<50" if (x.get("frozen_confidence") is not None and x["frozen_confidence"] < 50) else
                "50-69" if (x.get("frozen_confidence") is not None and x["frozen_confidence"] < 70) else
                "70-84" if (x.get("frozen_confidence") is not None and x["frozen_confidence"] < 85) else
                ">=85" if x.get("frozen_confidence") is not None else "unassigned")),
            "recent_outcomes": self.list_outcomes(limit=20),
        }

    # ---------------- v0.7.0 复盘建议（用户采纳才写入判断） ----------------
    def add_review_suggestion(self, text: str, *, prediction_id: str | None = None,
                              thesis_id: str | None = None) -> dict:
        """记录一条复盘建议（proposed）。建议本身不写入用户判断、
        不修改研究提示或历史结论，须用户采纳才生效。"""
        if not str(text or "").strip():
            raise ValueError("复盘建议需要 text")
        if prediction_id and not self._one(
                "SELECT id FROM prediction WHERE id=?", (prediction_id,)):
            raise ValueError(f"prediction 不存在：{prediction_id}")
        now = now_iso()
        sid = self._next_id("SUG", "prediction_review_suggestion")
        row = dict(id=sid, prediction_id=prediction_id, thesis_id=thesis_id,
                   text=str(text).strip(), status="proposed", decision_id=None,
                   created_at=now, decided_at=None)
        self.conn.execute(
            "INSERT INTO prediction_review_suggestion(id,prediction_id,thesis_id,text,"
            "status,decision_id,created_at,decided_at) VALUES(:id,:prediction_id,"
            ":thesis_id,:text,:status,:decision_id,:created_at,:decided_at)", row)
        self.conn.commit()
        return row

    def list_review_suggestions(self, status: str | None = None,
                                limit: int = 200) -> list[dict]:
        if status:
            return self._rows(
                "SELECT * FROM prediction_review_suggestion WHERE status=? "
                "ORDER BY created_at DESC LIMIT ?", (status, limit))
        return self._rows(
            "SELECT * FROM prediction_review_suggestion "
            "ORDER BY created_at DESC LIMIT ?", (limit,))

    def adopt_review_suggestion(self, suggestion_id: str, *, actor: str) -> dict:
        """用户采纳复盘建议：写入一条用户判断（decision），原预测/结论不动。"""
        if actor != "user":
            raise ValueError("复盘建议只能由用户采纳（actor=user），模型不能替用户采纳")
        sug = self._one("SELECT * FROM prediction_review_suggestion WHERE id=?",
                        (suggestion_id,))
        if not sug:
            raise ValueError(f"复盘建议不存在：{suggestion_id}")
        if sug["status"] != "proposed":
            raise ValueError(f"复盘建议已处理（{sug['status']}），不重复采纳")
        thesis_id = sug.get("thesis_id")
        if not thesis_id and sug.get("prediction_id"):
            pred = self._one("SELECT thesis_id FROM prediction WHERE id=?",
                             (sug["prediction_id"],))
            thesis_id = (pred or {}).get("thesis_id")
        decision = self.add_decision(
            choice=sug["text"], thesis_id=thesis_id, role="review",
            stage="adopted_suggestion", actor="user",
            reason=f"采纳复盘建议 {suggestion_id}")
        now = now_iso()
        self.conn.execute(
            "UPDATE prediction_review_suggestion SET status='adopted', "
            "decision_id=?, decided_at=? WHERE id=?",
            (decision["id"], now, suggestion_id))
        self.conn.commit()
        return self._one("SELECT * FROM prediction_review_suggestion WHERE id=?",
                         (suggestion_id,))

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
        kinds = kinds or ["observation", "event", "thesis", "evidence", "run", "decision", "opportunity"]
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
        if "run" in kinds:
            cond = " AND ".join(["(name LIKE ? OR goal LIKE ? OR spec_json LIKE ? OR result_json LIKE ?)" for _ in like_terms])
            args = []
            for lt in like_terms: args += [lt, lt, lt, lt]
            add("run", self._rows(f"SELECT * FROM run WHERE {cond} ORDER BY created_at DESC LIMIT ?", tuple(args) + (limit,)), title_col="name", body_col="goal")
        if "decision" in kinds:
            cond = " AND ".join(["(choice LIKE ? OR reason LIKE ? OR role LIKE ? OR actor LIKE ?)" for _ in like_terms])
            args = []
            for lt in like_terms: args += [lt, lt, lt, lt]
            for r in self._rows(f"SELECT * FROM decision WHERE {cond} ORDER BY decided_at DESC LIMIT ?", tuple(args) + (limit,)):
                results.append({"kind": "decision", "id": r["id"], "title": str(r.get("choice") or r.get("role") or ""),
                                "snippet": str(r.get("reason") or "")[:240]})
        if "opportunity" in kinds:
            cond = " AND ".join(["(title LIKE ? OR note LIKE ? OR symbol LIKE ?)" for _ in like_terms])
            args = []
            for lt in like_terms: args += [lt, lt, lt]
            add("opportunity", self._rows(f"SELECT * FROM opportunity WHERE {cond} ORDER BY updated_at DESC LIMIT ?", tuple(args) + (limit,)))
        return results[:limit]

    def search(self, query: str, *, kinds: list[str] | None = None, symbol: str | None = None,
               topic: str | None = None, limit: int = 50) -> list[dict]:
        query = (query or "").strip()
        results: list[dict] = []
        if query and len(query) >= 3:
            results = self._fts(query, kinds, limit)
            extra_kinds = [k for k in (kinds or ["run", "decision", "opportunity"]) if k in ("run", "decision", "opportunity")]
            if extra_kinds:
                seen = {(r["kind"], r["id"]) for r in results}
                for r in self._like_search(query, extra_kinds, limit):
                    if (r["kind"], r["id"]) not in seen:
                        results.append(r)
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
        decisions = []
        for t in theses:
            from .prediction_review import decode_prediction
            preds = [decode_prediction(r) for r in self._rows(
                "SELECT * FROM prediction WHERE thesis_id=? ORDER BY created_at", (t["id"],))]
            for pr in preds:
                pr["outcome"] = self.get_outcome(pr["id"])
            t["predictions"] = preds
            decisions.extend(self.list_decisions(thesis_id=t["id"], limit=limit))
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
            "guidance": "引用旧记录时标注 ID 并区分用户原话、模型推断与原始事实；是否沿用旧判断由问题本身决定。",
            "questions": self._context_questions(question, symbol, topic, limit),
            "theses": theses, "events": events, "observations": observations, "evidence": evidence,
            "conflicts": conflicts, "decisions": decisions,
        }

    def _context_questions(self, question, symbol, topic, limit) -> list[dict]:
        """0.4.8-05：新会话按需找回已保存问题记录（不带私有附件正文）。"""
        try:
            from .research_record import ResearchRecords
            kw = ""
            for term in _question_terms(question or ""):
                if len(term) >= 3:
                    kw = term
                    break
            hits = ResearchRecords(self).recall(
                kw, symbol=symbol, topic=topic, limit=min(limit, 10))
            if not hits and (symbol or topic):
                hits = ResearchRecords(self).recall(
                    "", symbol=symbol, topic=topic, limit=min(limit, 10))
            return hits
        except Exception:
            return []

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
