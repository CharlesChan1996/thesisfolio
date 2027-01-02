"""v0.4.8 研究记录：一次问答留下能复用的记录。

- 冻结引用（0.4.8-02）：提问时把实际使用的标的、来源 ID、原始版本、可见时间、
  数据区间与快照文本存进 research.db + research/raw/citations/；同名资料按版本/
  哈希分开，原文失效时优先展示允许保存的快照，缺少证据明确标注。
- 按问题组织（0.4.8-03）：问题是组织单位；用户判断走现有 decision（追加版本、
  不覆盖）+ link 连接 event/thesis/笔记/会话引用；用户原话、模型推断、原始事实
  分别署名。只说“记下这句话”即可保存，不必先填表或预测。
- 隔离（0.4.8-05）：未发送草稿只在浏览器、对话消息只留会话引用、用户要求保存
  的记录进研究库、模型摘要（session_note）可重建；清理聊天不级联删除已保存证据，
  新会话按需找回已保存记录，未选私有附件与其他问题的材料不自动附带。
- 空回答/取消/失败不产生已完成结论（0.4.8-01）；输入与引用保留可重试。
"""
from __future__ import annotations

import hashlib
import json
import re
from pathlib import Path
from typing import Any

from .research_store import ResearchStore, content_hash, normalize_dt, now_iso

LAYERS = {
    "draft": "未发送草稿（只在本机浏览器，按会话隔离，不进研究库）",
    "conversation": "对话消息（Pi 会话文件；记录里只留会话引用）",
    "saved_record": "用户要求保存的记录（研究库：问题/冻结引用/判断，清理聊天不删除）",
    "model_summary": "可重建的模型摘要（session_note，可清理后重建）",
}
AUTHOR_LABELS = {"user": "用户原话", "model": "模型推断", "fact": "原始事实"}
QUESTION_STATUSES = ("pending", "completed", "failed", "cancelled", "empty")

SCHEMA_V4 = """
CREATE TABLE IF NOT EXISTS research_question (
    id TEXT PRIMARY KEY,
    question TEXT NOT NULL,
    symbol TEXT,
    topic TEXT,
    session_ref TEXT,
    status TEXT NOT NULL DEFAULT 'pending',
    answer_text TEXT,
    answer_author TEXT,
    answer_model TEXT,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    last_opened_at TEXT
);
CREATE INDEX IF NOT EXISTS idx_question_symbol ON research_question(symbol);
CREATE INDEX IF NOT EXISTS idx_question_topic ON research_question(topic);
CREATE TABLE IF NOT EXISTS citation_snapshot (
    id TEXT PRIMARY KEY,
    question_id TEXT NOT NULL,
    ordinal INTEGER NOT NULL,
    kind TEXT NOT NULL DEFAULT 'material',
    source_id TEXT,
    source_version TEXT,
    title TEXT,
    source TEXT,
    symbol TEXT,
    visible_at TEXT,
    data_range_json TEXT,
    snapshot_text TEXT,
    snapshot_path TEXT,
    content_hash TEXT,
    evidence_status TEXT NOT NULL DEFAULT 'ok',
    private INTEGER NOT NULL DEFAULT 0,
    url TEXT,
    raw_path TEXT,
    created_at TEXT NOT NULL,
    FOREIGN KEY (question_id) REFERENCES research_question(id)
);
CREATE INDEX IF NOT EXISTS idx_citation_question ON citation_snapshot(question_id);
"""


def render_block(block: Any) -> dict:
    """富内容渲染回退：未知类型显示可读文本、来源和导出入口（不丢内容）。"""
    if not isinstance(block, dict):
        return {"type": "text", "text": str(block or ""), "source": "", "exportable": True}
    btype = str(block.get("type") or "text")
    text = str(block.get("text") or block.get("content") or "")
    if btype not in ("text", "table", "chart", "news_quote", "image") and not text:
        text = json.dumps(block, ensure_ascii=False, default=str)
    return {"type": btype if btype in ("text", "table", "chart", "news_quote", "image") else "text",
            "original_type": btype, "text": text,
            "source": str(block.get("source") or ""), "exportable": True}


class ResearchRecords:
    """在现有 ResearchStore 之上组织问题记录；判断/连接复用 decision/link。"""

    def __init__(self, store: ResearchStore):
        self.store = store
        self.conn = store.conn
        self.conn.executescript(SCHEMA_V4)
        self.conn.commit()

    # ---------------- 冻结引用（02） ----------------
    def freeze_question(self, question: str, citations: list[dict] | None = None, *,
                        session_ref: str | None = None, symbol: str | None = None,
                        topic: str | None = None, model: str | None = None) -> dict:
        question = (question or "").strip()
        if not question:
            raise ValueError("研究问题不能为空")
        now = now_iso()
        qid = self.store._next_id("Q", "research_question")
        # 标的/主题可从图表引用推断，用户不必填表
        for c in citations or []:
            symbol = symbol or c.get("symbol")
            topic = topic or c.get("topic")
        self.conn.execute(
            "INSERT INTO research_question(id,question,symbol,topic,session_ref,status,"
            "answer_model,created_at,updated_at) VALUES(?,?,?,?,?,'pending',?,?,?)",
            (qid, question, symbol, topic, session_ref, model, now, now))
        for i, raw in enumerate(citations or []):
            self._insert_citation(qid, i, raw or {})
        if session_ref:
            self.store.add_link("question", qid, "session", str(session_ref), "asked_in")
        self.store._index("question", qid, question, f"{symbol or ''} {topic or ''}")
        self.conn.commit()
        return self._question_view(qid)

    def _insert_citation(self, qid: str, ordinal: int, raw: dict) -> dict:
        kind = str(raw.get("kind") or raw.get("material_type") or "material")
        source_id = str(raw.get("source_id") or raw.get("id") or "") or None
        title = str(raw.get("title") or raw.get("name") or source_id or "未命名资料")
        content = str(raw.get("content") or raw.get("snapshot_text") or raw.get("text") or "")
        snap = raw.get("snapshot")
        if snap and not content:
            content = json.dumps(snap, ensure_ascii=False, default=str)
        elif snap:
            content = content + "\n快照：" + json.dumps(snap, ensure_ascii=False, default=str)
        version = raw.get("source_version", raw.get("data_version", raw.get("version")))
        version = str(version) if version is not None and version != "" else None
        visible = raw.get("visible_at") or raw.get("published_at") or raw.get("first_seen_at")
        try:
            visible_at = normalize_dt(visible) if visible else None
        except ValueError:
            visible_at = str(visible)  # 如「2027-01-02 收盘」保留原口径
        data_range = raw.get("data_range") or {
            k: raw[k] for k in ("visible_range", "period", "interval", "unit",
                                "adjust", "timezone", "start", "end")
            if raw.get(k) not in (None, "")}
        # 缺少证据：无正文/快照，或网址未抓取——标注，不冒充已核对
        missing = not content.strip() or (kind == "url" and "未" in str(raw.get("source") or "")
                                          and not raw.get("fetched"))
        h = content_hash(kind, source_id or "", version or "", title, content)
        snapshot_path = None
        if content.strip():
            rel = Path("raw") / "citations" / f"{h[:16]}.md"
            path = self.store.research_dir / rel
            path.parent.mkdir(parents=True, exist_ok=True)
            if not path.exists():
                path.write_text(
                    f"---\ntitle: {title}\nsource_id: {source_id or ''}\n"
                    f"source_version: {version or ''}\nvisible_at: {visible_at or ''}\n"
                    f"sha256: {h}\n---\n\n{content}\n", encoding="utf-8")
            snapshot_path = rel.as_posix()
        cid = self.store._next_id("CIT", "citation_snapshot")
        private = 1 if (raw.get("private") or kind == "attachment") else 0
        self.conn.execute(
            "INSERT INTO citation_snapshot(id,question_id,ordinal,kind,source_id,"
            "source_version,title,source,symbol,visible_at,data_range_json,snapshot_text,"
            "snapshot_path,content_hash,evidence_status,private,url,raw_path,created_at) "
            "VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (cid, qid, ordinal, kind, source_id, version, title,
             str(raw.get("source") or ""), raw.get("symbol"), visible_at,
             json.dumps(data_range, ensure_ascii=False), content or None,
             snapshot_path, h, "missing" if missing else "ok", private,
             raw.get("url") or None, raw.get("raw_path") or None, now_iso()))
        if source_id and kind in ("story", "material", "news", "observation",
                                  "evidence", "event", "dataset"):
            self.store.add_link("question", qid, kind, source_id, "cites")
        return {"id": cid}

    def _citation_view(self, row: dict) -> dict:
        out = dict(row)
        out["data_range"] = json.loads(out.pop("data_range_json") or "{}")
        out["private"] = bool(out.get("private"))
        out["author"] = "fact"
        out["author_label"] = AUTHOR_LABELS["fact"]
        out["evidence_label"] = ("缺少证据（未取到正文/快照，不能据此下结论）"
                                 if out["evidence_status"] == "missing" else "证据已冻结")
        out["original_missing"] = self._original_missing(out)
        if out["original_missing"] and out.get("snapshot_text"):
            out["display"] = "snapshot"
            out["display_text"] = out["snapshot_text"]
        elif out.get("snapshot_text"):
            out["display"] = "original"
            out["display_text"] = out["snapshot_text"]
        else:
            out["display"] = "missing"
            out["display_text"] = ""
        # 点击数字回到对应图表/原文/导出记录的定位信息
        out["target"] = ({"tab": "market", "symbol": out.get("symbol"),
                          "interval": out["data_range"].get("interval", "d")}
                         if out["kind"] in ("chart", "dataset")
                         else {"tab": "news", "material_id": out.get("source_id"),
                               "url": out.get("url"), "raw_path": out.get("raw_path"),
                               "snapshot_path": out.get("snapshot_path")})
        return out

    def _original_missing(self, cit: dict) -> bool:
        sid = cit.get("source_id") or ""
        table = {"OB": "observation", "EVD": "evidence", "EV": "event"}.get(sid.split("-")[0])
        if table and not self.store._one(f"SELECT id FROM {table} WHERE id=?", (sid,)):
            return True
        raw = cit.get("raw_path")
        if raw:
            p = Path(str(raw))
            if not p.is_absolute():
                p = self.store.research_dir / p
            if not p.exists():
                return True
        return False

    def timing_check(self, question_id: str) -> dict:
        """核对发布时间与收盘：报告在收盘后发布则不能解释收盘前走势。"""
        view = self._question_view(question_id)
        closes = []
        for c in view["citations"]:
            if c["kind"] in ("chart", "dataset"):
                rng = str(c["data_range"].get("visible_range") or "")
                m = re.search(r"(\d{4}-\d{2}-\d{2})\s*$", rng)
                if m:
                    closes.append(m.group(1))
                elif c.get("visible_at"):
                    m = re.search(r"\d{4}-\d{2}-\d{2}", str(c["visible_at"]))
                    if m:
                        closes.append(m.group(0))
        checks = []
        for c in view["citations"]:
            if c["kind"] in ("chart", "dataset") or not c.get("visible_at"):
                continue
            for close_date in closes:
                # 日线收盘按当日 15:00（Asia/Shanghai）核对；发布时间晚于此即收盘后
                published = str(c["visible_at"])
                after = published > f"{close_date}T15:00:00"
                checks.append({"citation_id": c["id"], "title": c["title"],
                               "published_at": published, "close_date": close_date,
                               "published_after_close": after})
        summary = ("有引用在收盘后发布，不能解释收盘前的上涨/下跌。"
                   if any(c["published_after_close"] for c in checks)
                   else "引用发布时间不晚于所核对的收盘，可继续核对内容。" if checks
                   else "缺少可核对的发布时间或收盘日期，已标注缺少证据。")
        return {"question_id": question_id, "checks": checks, "summary": summary}

    # ---------------- 完成状态（01） ----------------
    def complete_question(self, question_id: str, answer: str = "", *,
                          status: str = "completed", model: str | None = None) -> dict:
        row = self.store._one("SELECT * FROM research_question WHERE id=?", (question_id,))
        if not row:
            raise ValueError(f"研究问题不存在：{question_id}")
        answer = (answer or "").strip()
        if status not in QUESTION_STATUSES or status == "pending":
            raise ValueError(f"非法完成状态：{status}")
        if status == "completed" and not answer:
            status = "empty"  # 空回答不产生已完成结论
        conclusion = answer if status == "completed" else None
        self.conn.execute(
            "UPDATE research_question SET status=?, answer_text=?, answer_author=?,"
            "answer_model=COALESCE(?,answer_model), updated_at=? WHERE id=?",
            (status, conclusion, "model" if conclusion else None, model,
             now_iso(), question_id))
        self.conn.commit()
        return self._question_view(question_id)

    # ---------------- 保存判断（03） ----------------
    def save_judgment(self, text: str, *, question_id: str | None = None,
                      question: str | None = None, author: str = "user",
                      symbol: str | None = None, topic: str | None = None,
                      citations: list[dict] | None = None,
                      session_ref: str | None = None) -> dict:
        """“记下这句话”：不必填表/预测；修改判断追加新版本，旧版保留。"""
        text = (text or "").strip()
        if not text:
            raise ValueError("判断不能为空")
        if author not in AUTHOR_LABELS:
            raise ValueError(f"署名应为 {tuple(AUTHOR_LABELS)}")
        if not question_id:
            q = self.freeze_question(question or text, citations=citations,
                                     session_ref=session_ref, symbol=symbol, topic=topic)
            question_id = q["id"]
        elif not self.store._one("SELECT id FROM research_question WHERE id=?", (question_id,)):
            raise ValueError(f"研究问题不存在：{question_id}")
        dec = self.store.add_decision(choice=text, role="judgment", actor=author,
                                      reason=f"question:{question_id}")
        self.store.add_link("question", question_id, "decision", dec["id"], "judgment")
        self.conn.execute("UPDATE research_question SET updated_at=? WHERE id=?",
                          (now_iso(), question_id))
        self.conn.commit()
        judgments = self._judgments(question_id)
        return {**judgments[-1], "question_id": question_id}

    def _judgments(self, question_id: str) -> list[dict]:
        rows = self.store._rows(
            "SELECT d.* FROM link l JOIN decision d ON d.id=l.to_id "
            "WHERE l.from_type='question' AND l.from_id=? AND l.to_type='decision' "
            "AND l.relation='judgment' ORDER BY d.created_at, d.id", (question_id,))
        return [{"id": r["id"], "text": r.get("choice") or "", "author": r.get("actor") or "user",
                 "author_label": AUTHOR_LABELS.get(r.get("actor") or "user", "用户原话"),
                 "version": i + 1, "created_at": r.get("created_at")}
                for i, r in enumerate(rows)]

    def link_material(self, question_id: str, to_type: str, to_id: str,
                      relation: str = "about") -> dict:
        if not self.store._one("SELECT id FROM research_question WHERE id=?", (question_id,)):
            raise ValueError(f"研究问题不存在：{question_id}")
        table = {"thesis": "thesis", "event": "event", "observation": "observation",
                 "evidence": "evidence", "decision": "decision", "note": "observation"}.get(to_type)
        if table and not self.store._one(f"SELECT id FROM {table} WHERE id=?", (to_id,)):
            raise ValueError(f"{to_type} 不存在：{to_id}")
        self.store.add_link("question", question_id, to_type, to_id, relation)
        self.conn.commit()
        return {"question_id": question_id, "to_type": to_type, "to_id": to_id,
                "relation": relation}

    # ---------------- 查找 / 打开 / 导出（03） ----------------
    def _question_view(self, question_id: str) -> dict:
        row = self.store._one("SELECT * FROM research_question WHERE id=?", (question_id,))
        if not row:
            raise ValueError(f"研究问题不存在：{question_id}")
        cits = [self._citation_view(r) for r in self.store._rows(
            "SELECT * FROM citation_snapshot WHERE question_id=? ORDER BY ordinal, id",
            (question_id,))]
        conclusion = None
        if row["status"] == "completed" and row.get("answer_text"):
            conclusion = {"text": row["answer_text"], "author": "model",
                          "author_label": AUTHOR_LABELS["model"],
                          "model": row.get("answer_model")}
        return {**row, "citations": cits, "judgments": self._judgments(question_id),
                "conclusion": conclusion,
                "links": self.store.list_links(from_type="question", from_id=question_id),
                "materials": [{"id": c["id"], "title": c["title"], "kind": c["kind"],
                               "source_id": c["source_id"]} for c in cits]}

    def open_record(self, question_id: str) -> dict:
        if not self.store._one("SELECT id FROM research_question WHERE id=?", (question_id,)):
            raise ValueError(f"研究问题不存在：{question_id}")
        self.conn.execute("UPDATE research_question SET last_opened_at=? WHERE id=?",
                          (now_iso(), question_id))
        self.conn.commit()
        return self._question_view(question_id)

    def search_records(self, keyword: str = "", *, symbol: str | None = None,
                       topic: str | None = None, start: Any = None, end: Any = None,
                       limit: int = 50) -> list[dict]:
        where, params = ["1=1"], []
        if symbol:
            where.append("upper(COALESCE(q.symbol,''))=upper(?)"); params.append(symbol)
        if topic:
            where.append("q.topic=?"); params.append(topic)
        if start:
            where.append("q.created_at>=?"); params.append(normalize_dt(start))
        if end:
            where.append("q.created_at<=?"); params.append(normalize_dt(end))
        rows = self.store._rows(
            f"SELECT q.* FROM research_question q WHERE {' AND '.join(where)} "
            "ORDER BY COALESCE(q.last_opened_at,q.updated_at) DESC, q.id DESC LIMIT ?",
            tuple(params) + (max(limit * 4, limit),))
        kw = (keyword or "").strip()
        out = []
        for r in rows:
            view = self._question_view(r["id"])
            if kw:
                blob = " ".join([view["question"], view.get("symbol") or "",
                                 view.get("topic") or "",
                                 *[j["text"] for j in view["judgments"]],
                                 *[c["title"] + " " + (c.get("snapshot_text") or "")
                                   for c in view["citations"]]])
                if kw not in blob:
                    continue
            out.append({k: view[k] for k in
                        ("id", "question", "symbol", "topic", "status", "session_ref",
                         "created_at", "updated_at", "last_opened_at", "materials",
                         "judgments", "conclusion")})
            if len(out) >= limit:
                break
        return out

    def export_record(self, question_id: str) -> dict:
        view = self.open_record(question_id)
        lines = [f"# {view['id']} {view['question']}", "",
                 f"- 状态：{view['status']}",
                 f"- 标的：{view.get('symbol') or ''}　主题：{view.get('topic') or ''}",
                 f"- 会话引用：{view.get('session_ref') or ''}", "",
                 "## 原始事实（冻结引用）", ""]
        for c in view["citations"]:
            rng = c["data_range"].get("visible_range") or c["data_range"].get("period") or ""
            lines += [f"### {c['title']}（{c['author_label']}）", "",
                      f"- 来源 ID：{c.get('source_id') or ''}　原始版本：{c.get('source_version') or ''}",
                      f"- 来源：{c.get('source') or ''}　可见时间：{c.get('visible_at') or ''}",
                      f"- 数据区间：{rng}　证据：{c['evidence_label']}",
                      f"- 原件：{c.get('url') or c.get('raw_path') or ''}"
                      f"　快照：{c.get('snapshot_path') or ''}", "",
                      c.get("display_text") or "（缺少证据，无正文）", ""]
        if view["conclusion"]:
            lines += ["## 模型推断", "", view["conclusion"]["text"], ""]
        lines += ["## 用户原话（判断版本）", ""]
        lines += [f"- v{j['version']} {j['created_at']}：{j['text']}"
                  for j in view["judgments"]] or ["- （暂无）"]
        md = "\n".join(lines) + "\n"
        out_dir = self.store.research_dir / "exports" / "questions"
        out_dir.mkdir(parents=True, exist_ok=True)
        path = out_dir / f"{question_id}.md"
        path.write_text(md, encoding="utf-8")
        return {"id": question_id, "markdown": md, "path": str(path)}

    # ---------------- 隔离与找回（05） ----------------
    def recall(self, keyword: str = "", *, symbol: str | None = None,
               topic: str | None = None, selected_citation_ids: list[str] | None = None,
               limit: int = 10) -> list[dict]:
        """换会话/模型按需找回已保存记录；未选私有附件不自动附带。"""
        selected = set(selected_citation_ids or [])
        out = []
        for r in self.search_records(keyword, symbol=symbol, topic=topic, limit=limit):
            view = self._question_view(r["id"])
            cits = []
            for c in view["citations"]:
                if c["private"] and c["id"] not in selected:
                    cits.append({**{k: c[k] for k in ("id", "kind", "title", "source_id",
                                                       "visible_at", "evidence_status")},
                                 "private": True, "withheld": True,
                                 "note": "私有附件未选中，不自动附带"})
                else:
                    cits.append(c)
            out.append({**r, "citations": cits})
        return out

    def clear_conversation(self, session_ref: str) -> dict:
        """清理聊天/模型摘要；已保存的问题、引用、判断不级联删除。"""
        cur = self.conn.execute("DELETE FROM session_note WHERE session_id=?", (session_ref,))
        preserved = self.store._one(
            "SELECT COUNT(*) AS n FROM research_question WHERE session_ref=?",
            (session_ref,))["n"]
        self.conn.commit()
        return {"session_ref": session_ref, "cleared_summaries": cur.rowcount,
                "preserved_questions": preserved,
                "note": "已保存证据与判断保留；草稿只在浏览器本地清理"}
