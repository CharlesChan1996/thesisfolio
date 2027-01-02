"""v0.6.0 从相似事件回看当时的判断和后续演变。

- 01 按问题找相似案例：先用现有全文检索（store.search）+ 时间/标的/主题/
  关系检索；匹配只看旧案例当时时点（anchor）之前可见的材料，不按后来涨跌
  反向筛。候选列表、比较时点与当时可见材料先冻结，再读后续；没有适合案例
  返回空。模型可换关键词（search_candidates）、找反例、说明为何可比；
  用户可排除或补充案例（补充只在展开后续之前，避免后见污染）。
- 02 分开两条时间线：当时时间线按冻结版本展开事件/价格/观点/反证；
  用户主动展开（reveal）后才显示后续新材料、修订及结果。发布时间、
  交易时段、日线结束分开；未上市/到期换月/交易暂停/缺失历史明确不可比，
  不拿其他合约直接补收益，所选时点无可交易合约时不出现虚构收益。
- 03 可复核研究记录：主题摘要保留来源、原判断、生成时间与适用条件，
  旧摘要保留原版本，可从证据重建；Markdown/表格导出带出处、数据日期与
  缺口。工具只提供材料，比较维度与呈现形式由用户或模型决定；不建新索引
  （仅在有可复现漏查样本时才评审），不建独立知识库编辑器。
关闭对照功能后原文、记录、图表和普通检索仍可使用。
"""
from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import Any

from .research_store import ResearchStore, normalize_dt, now_iso
from .tracking import apply_cutoff

CASE_TYPES = ("tracking", "question", "thesis", "event")
CONTRACT_STATUS_LABELS = {
    "not_listed": "未上市合约",
    "halted": "交易暂停",
    "expired_roll": "到期换月",
    "missing": "缺失历史",
}
ENABLED_KEY = "history_review_enabled"

SCHEMA_V8 = """
CREATE TABLE IF NOT EXISTS history_review (
    id TEXT PRIMARY KEY,
    question TEXT NOT NULL,
    question_id TEXT,
    tracking_id TEXT,
    comparison_at TEXT NOT NULL,
    keywords_json TEXT,
    symbols_json TEXT,
    topics_json TEXT,
    status TEXT NOT NULL DEFAULT 'frozen',
    frozen_at TEXT NOT NULL,
    revealed_at TEXT,
    created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS history_candidate (
    id TEXT PRIMARY KEY,
    review_id TEXT NOT NULL,
    case_type TEXT NOT NULL,
    case_id TEXT NOT NULL,
    title TEXT,
    anchor_at TEXT,
    score REAL NOT NULL DEFAULT 0,
    reasons_json TEXT,
    comparability TEXT,
    counterexample INTEGER NOT NULL DEFAULT 0,
    excluded INTEGER NOT NULL DEFAULT 0,
    added_by TEXT NOT NULL DEFAULT 'search',
    frozen_then_json TEXT,
    gaps_json TEXT,
    created_at TEXT NOT NULL,
    UNIQUE(review_id, case_type, case_id)
);
CREATE INDEX IF NOT EXISTS idx_history_candidate_review
    ON history_candidate(review_id);
CREATE TABLE IF NOT EXISTS history_summary (
    id TEXT PRIMARY KEY,
    review_id TEXT NOT NULL,
    version INTEGER NOT NULL,
    topic TEXT,
    text TEXT NOT NULL,
    author TEXT NOT NULL DEFAULT 'user',
    model TEXT,
    generated_at TEXT NOT NULL,
    applicability TEXT,
    dimensions_json TEXT,
    evidence_ids_json TEXT,
    sources_json TEXT,
    original_judgments_json TEXT,
    gaps_json TEXT,
    created_at TEXT NOT NULL,
    UNIQUE(review_id, version)
);
"""


def _norm(value: Any) -> str | None:
    if value is None or str(value).strip() == "":
        return None
    return normalize_dt(value)


def _is_price(m: dict) -> bool:
    return (m.get("value") is not None and (
        m.get("kind") == "market" or m.get("contract")
        or "收盘" in str(m.get("indicator") or "")
        or "价格" in str(m.get("indicator") or "")))


class HistoryReview:
    """在 ResearchStore 之上组织历史案例对照；判断/材料复用现有记录。"""

    def __init__(self, store: ResearchStore):
        self.store = store
        self.conn = store.conn
        from .research_record import SCHEMA_V4
        from .tracking import SCHEMA_V5
        self.conn.executescript(SCHEMA_V4)
        self.conn.executescript(SCHEMA_V5)
        self.conn.executescript(SCHEMA_V8)
        self.conn.commit()

    # ---------------- 开关（回退边界） ----------------
    def enabled(self) -> bool:
        row = self.store._one("SELECT value FROM meta WHERE key=?",
                              (ENABLED_KEY,))
        return not row or str(row["value"]) != "0"

    def set_enabled(self, on: bool) -> dict:
        self.conn.execute(
            "INSERT INTO meta(key,value) VALUES(?,?) "
            "ON CONFLICT(key) DO UPDATE SET value=excluded.value",
            (ENABLED_KEY, "1" if on else "0"))
        self.conn.commit()
        return {"enabled": bool(on),
                "note": "关闭后原文、记录、图表和普通检索仍可使用"}

    def _require_enabled(self) -> None:
        if not self.enabled():
            raise ValueError("历史案例对照已关闭（原文与普通检索仍可用）")

    # ---------------- 案例快照（当时 / 后续分开） ----------------
    def _case_snapshot(self, case_type: str, case_id: str,
                       anchor_at: str = "") -> dict:
        if case_type == "tracking":
            return self._tracking_snapshot(case_id, anchor_at)
        if case_type == "question":
            return self._question_snapshot(case_id, anchor_at)
        if case_type == "thesis":
            return self._thesis_snapshot(case_id, anchor_at)
        if case_type == "event":
            return self._event_snapshot(case_id, anchor_at)
        raise ValueError(f"案例类型须为 {CASE_TYPES}")

    def _tracking_snapshot(self, tid: str, anchor_at: str = "") -> dict:
        from .tracking import ContinuousResearch
        view = ContinuousResearch(self.store).get_tracking(tid)
        judgments = view["judgments"]
        anchor = _norm(anchor_at) or (
            judgments[0]["created_at"] if judgments else view["started_at"])
        mats = [m for m in view["material_history"]
                if m.get("association") != "unlinked"]
        cut = apply_cutoff(mats, anchor)
        then_mats = [m for m in cut if m.get("state") == "received"]
        gaps = [f"{m.get('source') or '来源'} 已公开但当时本机尚未收到，"
                "内容不展示" for m in cut
                if m.get("state") == "published_not_received"]
        later = [m for m in mats
                 if (m.get("received_at") or "") > anchor]
        symbols = [o["id"] for o in view["object_history"]
                   if o["type"] == "symbol"]
        topics = [o["id"] for o in view["object_history"]
                  if o["type"] == "topic"]
        return self._pack(
            "tracking", tid, view["question"], anchor, symbols, topics,
            then_mats, [j for j in judgments
                        if (j["created_at"] or "") <= anchor],
            [d for d in view["model_drafts"]
             if (d["created_at"] or "") <= anchor],
            later, [j for j in judgments
                    if (j["created_at"] or "") > anchor], gaps)

    def _question_snapshot(self, qid: str, anchor_at: str = "") -> dict:
        from .research_record import ResearchRecords
        view = ResearchRecords(self.store)._question_view(qid)
        judgments = view["judgments"]
        anchor = _norm(anchor_at) or (
            judgments[0]["created_at"] if judgments else view["created_at"])
        mats, later, gaps = [], [], []
        for c in view["citations"]:
            m = {"id": c["id"], "kind": c["kind"], "title": c["title"],
                 "content": c.get("display_text") or "",
                 "source": c.get("source") or "",
                 "published_at": c.get("visible_at"),
                 "received_at": c.get("visible_at"),
                 "relation": "original", "value": None,
                 "symbols": [c["symbol"]] if c.get("symbol") else []}
            if c["evidence_status"] == "missing":
                gaps.append(f"引用《{c['title']}》缺少证据")
            (later if (c.get("visible_at") or "") > anchor else mats).append(m)
        views = ([{"text": view["conclusion"]["text"], "author": "model",
                   "created_at": view["updated_at"]}]
                 if view.get("conclusion")
                 and (view["updated_at"] or "") <= anchor else [])
        later_views = ([{"text": view["conclusion"]["text"],
                         "author": "model",
                         "created_at": view["updated_at"]}]
                       if view.get("conclusion")
                       and (view["updated_at"] or "") > anchor else [])
        return self._pack(
            "question", qid, view["question"], anchor,
            [view["symbol"]] if view.get("symbol") else [],
            [view["topic"]] if view.get("topic") else [],
            mats, [j for j in judgments
                   if (j["created_at"] or "") <= anchor], views,
            later, [j for j in judgments
                    if (j["created_at"] or "") > anchor], gaps,
            later_views=later_views)

    def _thesis_snapshot(self, thid: str, anchor_at: str = "") -> dict:
        view = self.store.get_thesis(thid)
        if not view:
            raise ValueError(f"thesis 不存在：{thid}")
        anchor = _norm(anchor_at) or view["created_at"]
        mats, later, gaps = [], [], []
        for e in view["evidence"]:
            when = e.get("published_at") or e.get("fetched_at")
            m = {"id": e["id"], "kind": "evidence", "title": e["title"],
                 "content": e.get("excerpt") or "",
                 "source": e.get("url") or "",
                 "published_at": e.get("published_at"),
                 "received_at": when,
                 "relation": "counter" if e["stance"] in
                 ("oppose", "alternative") else "original",
                 "stance": e["stance"], "value": None, "symbols": []}
            (later if (when or "") > anchor else mats).append(m)
        judgments = [{"id": thid, "text": view["title"], "author": "user",
                      "created_at": view["created_at"],
                      "direction": view.get("direction")}]
        views = [{"text": f"v{v['version']} {v.get('title') or ''}",
                  "author": "user", "created_at": v["created_at"]}
                 for v in view["versions"]
                 if (v["created_at"] or "") <= anchor]
        later_views = [{"text": f"v{v['version']} {v.get('title') or ''}："
                                 f"{v.get('reason') or ''}",
                        "author": "user", "created_at": v["created_at"]}
                       for v in view["versions"]
                       if (v["created_at"] or "") > anchor]
        results = [{"prediction_id": p["id"], "symbol": p.get("symbol"),
                    "outcome": p.get("outcome")}
                   for p in view["predictions"] if p.get("outcome")]
        return self._pack(
            "thesis", thid, view["title"], anchor,
            [view["symbol"]] if view.get("symbol") else [],
            [view["topic"]] if view.get("topic") else [],
            mats, judgments, views, later, [], gaps,
            later_views=later_views, results=results)

    def _event_snapshot(self, evid: str, anchor_at: str = "") -> dict:
        view = self.store.get_event(evid)
        if not view:
            raise ValueError(f"event 不存在：{evid}")
        anchor = _norm(anchor_at) or view.get("occurred_at") \
            or view["first_seen_at"]
        mats, later = [], []
        for o in view["observations"]:
            m = {"id": o["id"], "kind": o.get("kind") or "news",
                 "title": o["title"], "content": o.get("content") or "",
                 "source": o.get("source") or "",
                 "published_at": o.get("published_at"),
                 "received_at": o.get("first_seen_at"),
                 "relation": o.get("role") or "original",
                 "value": None, "symbols": []}
            (later if (o.get("first_seen_at") or "") > anchor
             else mats).append(m)
        views = [{"text": f"{h['status']}：{h.get('summary') or ''}",
                  "author": "fact", "created_at": h["changed_at"]}
                 for h in view["history"]
                 if (h["changed_at"] or "") <= anchor]
        later_views = [{"text": f"{h['status']}：{h.get('summary') or ''}",
                        "author": "fact", "created_at": h["changed_at"]}
                       for h in view["history"]
                       if (h["changed_at"] or "") > anchor]
        return self._pack("event", evid, view["title"], anchor, [], [],
                          mats, [], views, later, [], [],
                          later_views=later_views)

    @staticmethod
    def _pack(case_type, case_id, title, anchor, symbols, topics,
              then_mats, judgments, views, later_mats, later_judgments,
              gaps, later_views=None, results=None) -> dict:
        counter = [m for m in then_mats
                   if m.get("relation") in ("counter", "retraction")]
        then = {"anchor_at": anchor, "materials": then_mats,
                "events": [m for m in then_mats
                           if m.get("kind") in ("news", "announcement")],
                "prices": [m for m in then_mats if _is_price(m)],
                "judgments": judgments, "views": views,
                "counterevidence": counter}
        subsequent = {"materials": later_mats,
                      "revisions": [m for m in later_mats
                                    if m.get("relation") in
                                    ("correction", "retraction", "counter")],
                      "prices": [m for m in later_mats if _is_price(m)],
                      "judgments": later_judgments,
                      "views": later_views or [],
                      "results": results or []}
        blob = " ".join([title or "", " ".join(symbols), " ".join(topics),
                         *[f"{m.get('title', '')} {m.get('content', '')}"
                           for m in then_mats],
                         *[j.get("text", "") for j in judgments]])
        return {"case_type": case_type, "case_id": case_id, "title": title,
                "anchor_at": anchor, "symbols": symbols, "topics": topics,
                "then": then, "subsequent": subsequent, "gaps": gaps,
                "counterexample": bool(counter), "blob": blob}

    def _all_cases(self, exclude: set) -> list[dict]:
        cases = []
        for row in self.store._rows("SELECT id FROM tracking ORDER BY id"):
            if ("tracking", row["id"]) not in exclude:
                cases.append(self._tracking_snapshot(row["id"]))
        for row in self.store._rows(
                "SELECT id FROM research_question ORDER BY id"):
            if ("question", row["id"]) not in exclude:
                cases.append(self._question_snapshot(row["id"]))
        for row in self.store._rows("SELECT id FROM thesis ORDER BY id"):
            if ("thesis", row["id"]) not in exclude:
                cases.append(self._thesis_snapshot(row["id"]))
        for row in self.store._rows("SELECT id FROM event ORDER BY id"):
            if ("event", row["id"]) not in exclude:
                cases.append(self._event_snapshot(row["id"]))
        return cases

    def _relations(self, case_type: str, case_id: str) -> set:
        out = set()
        for link in self.store.list_links(from_type=case_type,
                                          from_id=case_id):
            out.add((link["to_type"], link["to_id"]))
        for link in self.store.list_links(to_type=case_type, to_id=case_id):
            out.add((link["from_type"], link["from_id"]))
        return out

    # ---------------- 01 找相似案例并冻结 ----------------
    def start(self, question: str, *, comparison_at: str = "",
              keywords=None, symbols=None, topics=None, related=None,
              question_id: str | None = None,
              tracking_id: str | None = None, at: str = "",
              counterexample: bool = False, limit: int = 10) -> dict:
        self._require_enabled()
        question = (question or "").strip()
        if not question:
            raise ValueError("对照问题不能为空")
        now = _norm(at) or now_iso()
        comparison = _norm(comparison_at) or now
        kws = [str(k).strip() for k in (keywords or []) if str(k).strip()]
        if not kws:
            kws = [question]
        rid = self.store._next_id("HIST", "history_review")
        self.conn.execute(
            "INSERT INTO history_review(id,question,question_id,tracking_id,"
            "comparison_at,keywords_json,symbols_json,topics_json,status,"
            "frozen_at,created_at) VALUES(?,?,?,?,?,?,?,?,'frozen',?,?)",
            (rid, question, question_id, tracking_id, comparison,
             json.dumps(kws, ensure_ascii=False),
             json.dumps(list(symbols or []), ensure_ascii=False),
             json.dumps(list(topics or []), ensure_ascii=False), now, now))
        self.conn.commit()
        exclude = set()
        if tracking_id:
            exclude.add(("tracking", tracking_id))
        if question_id:
            exclude.add(("question", question_id))
        self._search_into(rid, kws, list(symbols or []), list(topics or []),
                          related or [], comparison, exclude,
                          counterexample=counterexample, limit=limit)
        return self.get_review(rid)

    def _search_into(self, rid, keywords, symbols, topics, related,
                     comparison, exclude, *, counterexample=False,
                     limit=10) -> list[dict]:
        # 先用现有全文检索；命中只计当时可见材料，避免后续污染
        fts_hits: set = set()
        for kw in keywords:
            for hit in self.store.search(kw, limit=50):
                fts_hits.add((hit["kind"], hit["id"]))
        related_set = {(str(a), str(b)) for a, b in (related or [])}
        scored = []
        for case in self._all_cases(exclude):
            if (case["anchor_at"] or "") > comparison:
                continue  # 旧案例须在比较时点之前
            if counterexample and not case["counterexample"]:
                continue
            reasons, score = [], 0.0
            for kw in keywords:
                if kw and kw in case["blob"]:
                    score += 2
                    reasons.append(f"当时材料命中关键词「{kw}」")
                    then_ids = {m["id"] for m in case["then"]["materials"]}
                    if (case["case_type"], case["case_id"]) in fts_hits or \
                            any(("observation", i) in fts_hits
                                for i in then_ids):
                        reasons.append("现有全文检索命中当时材料")
            for sym in symbols:
                if str(sym).upper() in {s.upper() for s in case["symbols"]} \
                        or any(str(sym).upper() in
                               {x.upper() for x in (m.get("symbols") or [])}
                               for m in case["then"]["materials"]):
                    score += 3
                    reasons.append(f"同一标的 {sym}")
            for topic in topics:
                if topic in case["topics"] or topic in case["blob"]:
                    score += 3
                    reasons.append(f"同一主题「{topic}」")
            shared = self._relations(case["case_type"], case["case_id"]) \
                & related_set
            if shared:
                score += 4
                reasons.append("关系检索：与当前问题同挂 "
                               + "、".join(f"{a}:{b}" for a, b in
                                           sorted(shared)))
            if case["counterexample"]:
                reasons.append("含当时反证，可作反例对照")
            if score > 0:
                scored.append((score, case, reasons))
        scored.sort(key=lambda x: (-x[0], x[1]["anchor_at"] or ""),
                    reverse=False)
        added = []
        for score, case, reasons in scored[:limit]:
            cand = self._insert_candidate(rid, case, score, reasons,
                                          added_by="search")
            if cand:
                added.append(cand)
        return added

    def _insert_candidate(self, rid, case, score, reasons, *,
                          added_by="search", note="") -> dict | None:
        existing = self.store._one(
            "SELECT id FROM history_candidate WHERE review_id=? "
            "AND case_type=? AND case_id=?",
            (rid, case["case_type"], case["case_id"]))
        if existing:
            return None
        gaps = list(case["gaps"])
        if not case["then"]["prices"]:
            gaps.append("当时时点缺失价格历史")
        if not case["then"]["judgments"]:
            gaps.append("当时没有保存的判断")
        comparability = "可比：" + ("；".join(reasons) if reasons
                                   else note or "用户补充")
        if note:
            comparability += f"；{note}"
        comparability += "。不适用/缺口：" + (
            "；".join(gaps) if gaps else "暂未发现，仍需用户判断")
        cid = self.store._next_id("HC", "history_candidate")
        self.conn.execute(
            "INSERT INTO history_candidate(id,review_id,case_type,case_id,"
            "title,anchor_at,score,reasons_json,comparability,"
            "counterexample,excluded,added_by,frozen_then_json,gaps_json,"
            "created_at) VALUES(?,?,?,?,?,?,?,?,?,?,0,?,?,?,?)",
            (cid, rid, case["case_type"], case["case_id"], case["title"],
             case["anchor_at"], score,
             json.dumps(reasons, ensure_ascii=False), comparability,
             1 if case["counterexample"] else 0, added_by,
             json.dumps(case["then"], ensure_ascii=False, default=str),
             json.dumps(gaps, ensure_ascii=False), now_iso()))
        self.conn.commit()
        return self._candidate_view(
            self.store._one("SELECT * FROM history_candidate WHERE id=?",
                            (cid,)), reveal=False)

    def _require_review(self, rid: str) -> dict:
        row = self.store._one("SELECT * FROM history_review WHERE id=?",
                              (rid,))
        if not row:
            raise ValueError(f"历史对照不存在：{rid}")
        return row

    def search_candidates(self, rid: str, *, keywords=None, symbols=None,
                          topics=None, related=None,
                          counterexample: bool = False) -> list[dict]:
        """模型换关键词/找反例（展开后续之前）。"""
        self._require_enabled()
        review = self._require_review(rid)
        if review.get("revealed_at"):
            raise ValueError("已展开后续，不能再补充候选（避免后见污染）")
        exclude = set()
        if review.get("tracking_id"):
            exclude.add(("tracking", review["tracking_id"]))
        if review.get("question_id"):
            exclude.add(("question", review["question_id"]))
        return self._search_into(
            rid, list(keywords or []), list(symbols or []),
            list(topics or []), related or [], review["comparison_at"],
            exclude, counterexample=counterexample)

    def add_candidate(self, rid: str, case_type: str, case_id: str, *,
                      anchor_at: str = "", note: str = "",
                      counterexample: bool = False,
                      added_by: str = "user") -> dict:
        self._require_enabled()
        review = self._require_review(rid)
        if review.get("revealed_at"):
            raise ValueError("已展开后续，不能再补充候选（避免后见污染）")
        case = self._case_snapshot(case_type, case_id, anchor_at)
        if counterexample:
            case["counterexample"] = True
        cand = self._insert_candidate(
            rid, case, 0, ["用户补充案例"] if added_by == "user"
            else ["模型补充案例"], added_by=added_by, note=note)
        if cand is None:
            raise ValueError("该案例已在候选列表中")
        return cand

    def exclude_candidate(self, rid: str, candidate_id: str, *,
                          excluded: bool = True) -> dict:
        self._require_review(rid)
        cur = self.conn.execute(
            "UPDATE history_candidate SET excluded=? WHERE id=? "
            "AND review_id=?", (1 if excluded else 0, candidate_id, rid))
        if cur.rowcount == 0:
            raise ValueError(f"候选不存在：{candidate_id}")
        self.conn.commit()
        return self._candidate_view(self.store._one(
            "SELECT * FROM history_candidate WHERE id=?", (candidate_id,)),
            reveal=False)

    # ---------------- 02 两条时间线 ----------------
    def _price_outcome(self, then: dict, subsequent: dict,
                       anchor: str) -> dict:
        prices = sorted(then.get("prices") or [],
                        key=lambda m: (m.get("close_at")
                                       or m.get("published_at") or ""))
        if not prices:
            return {"comparable": False, "return_pct": None,
                    "incomparable_reason":
                    "缺失历史：所选时点没有可交易合约价格，不虚构收益"}
        base = prices[-1]
        status = str(base.get("contract_status") or "")
        if status in CONTRACT_STATUS_LABELS:
            return {"comparable": False, "return_pct": None,
                    "contract": base.get("contract") or "",
                    "incomparable_reason":
                    f"{CONTRACT_STATUS_LABELS[status]}：所选时点合约 "
                    f"{base.get('contract') or '未知'} 不可比，"
                    "不拿其他合约直接补收益"}
        if base.get("tradable_at") and base["tradable_at"] > anchor:
            return {"comparable": False, "return_pct": None,
                    "contract": base.get("contract") or "",
                    "incomparable_reason":
                    "未上市合约：所选时点尚不可交易，不虚构收益"}
        later = sorted(subsequent.get("prices") or [],
                       key=lambda m: (m.get("close_at")
                                      or m.get("published_at") or ""))
        same = [m for m in later
                if (m.get("contract") or "") == (base.get("contract") or "")
                and str(m.get("contract_status") or "")
                not in CONTRACT_STATUS_LABELS]
        if not same:
            if later:
                return {"comparable": False, "return_pct": None,
                        "contract": base.get("contract") or "",
                        "incomparable_reason":
                        "到期换月：后续只有其他合约价格，不可比，"
                        "不拿其他合约直接补收益"}
            return {"comparable": False, "return_pct": None,
                    "contract": base.get("contract") or "",
                    "incomparable_reason":
                    "缺失历史：后续没有同合约价格，不虚构收益"}
        last = same[-1]
        return {"comparable": True, "contract": base.get("contract") or "",
                "base_price": base["value"], "base_at":
                base.get("close_at") or base.get("published_at"),
                "last_price": last["value"], "last_at":
                last.get("close_at") or last.get("published_at"),
                "return_pct": round(
                    (last["value"] - base["value"]) / base["value"] * 100, 6),
                "incomparable_reason": ""}

    def _candidate_view(self, row: dict, *, reveal: bool) -> dict:
        then = json.loads(row.get("frozen_then_json") or "{}")
        out = {"id": row["id"], "review_id": row["review_id"],
               "case_type": row["case_type"], "case_id": row["case_id"],
               "title": row.get("title") or "",
               "anchor_at": row.get("anchor_at"),
               "score": row.get("score"),
               "reasons": json.loads(row.get("reasons_json") or "[]"),
               "comparability": row.get("comparability") or "",
               "counterexample": bool(row.get("counterexample")),
               "excluded": bool(row.get("excluded")),
               "added_by": row.get("added_by"),
               "gaps": json.loads(row.get("gaps_json") or "[]"),
               "then": then, "subsequent": None}
        if reveal:
            case = self._case_snapshot(row["case_type"], row["case_id"],
                                       row.get("anchor_at") or "")
            sub = case["subsequent"]
            sub["price_outcome"] = self._price_outcome(
                then, sub, row.get("anchor_at") or "")
            out["subsequent"] = sub
        return out

    def candidate_timeline(self, rid: str, candidate_id: str, *,
                           reveal: bool = False,
                           at: str = "") -> dict:
        review = self._require_review(rid)
        row = self.store._one(
            "SELECT * FROM history_candidate WHERE id=? AND review_id=?",
            (candidate_id, rid))
        if not row:
            raise ValueError(f"候选不存在：{candidate_id}")
        if reveal and not review.get("revealed_at"):
            self.conn.execute(
                "UPDATE history_review SET revealed_at=?, status='revealed' "
                "WHERE id=?", (_norm(at) or now_iso(), rid))
            self.conn.commit()
        return self._candidate_view(row, reveal=reveal)

    def get_review(self, rid: str, *, reveal: bool = False,
                   at: str = "") -> dict:
        review = self._require_review(rid)
        if reveal and not review.get("revealed_at"):
            self.conn.execute(
                "UPDATE history_review SET revealed_at=?, status='revealed' "
                "WHERE id=?", (_norm(at) or now_iso(), rid))
            self.conn.commit()
            review = self._require_review(rid)
        rows = self.store._rows(
            "SELECT * FROM history_candidate WHERE review_id=? "
            "ORDER BY score DESC, anchor_at DESC, id", (rid,))
        return {"id": rid, "question": review["question"],
                "question_id": review.get("question_id"),
                "tracking_id": review.get("tracking_id"),
                "comparison_at": review["comparison_at"],
                "keywords": json.loads(review.get("keywords_json") or "[]"),
                "symbols": json.loads(review.get("symbols_json") or "[]"),
                "topics": json.loads(review.get("topics_json") or "[]"),
                "status": review["status"],
                "frozen_at": review["frozen_at"],
                "revealed_at": review.get("revealed_at"),
                "candidates": [self._candidate_view(r, reveal=reveal)
                               for r in rows],
                "summaries": self.list_summaries(rid)}

    def replay(self, rid: str) -> dict:
        """两次回放所见证据一致：指纹只由冻结的当时证据决定。"""
        review = self.get_review(rid, reveal=False)
        payload = json.dumps(
            [{"case": c["case_id"], "anchor": c["anchor_at"],
              "then": c["then"]} for c in review["candidates"]
             if not c["excluded"]],
            ensure_ascii=False, sort_keys=True, default=str)
        return {"review_id": rid,
                "comparison_at": review["comparison_at"],
                "evidence_fingerprint":
                hashlib.sha256(payload.encode("utf-8")).hexdigest(),
                "candidate_ids": [c["id"] for c in review["candidates"]
                                  if not c["excluded"]]}

    # ---------------- 03 可复核摘要与导出 ----------------
    def save_summary(self, rid: str, text: str, *, author: str = "user",
                     model: str = "", topic: str = "",
                     applicability: str = "", dimensions=None,
                     evidence_ids=None, at: str = "") -> dict:
        review = self._require_review(rid)
        text = (text or "").strip()
        if not text:
            raise ValueError("摘要不能为空")
        if author not in ("user", "model"):
            raise ValueError("摘要署名应为 user/model")
        view = self.get_review(rid, reveal=bool(review.get("revealed_at")))
        ev_ids, sources, judgments, gaps = [], [], [], []
        for cand in view["candidates"]:
            if cand["excluded"]:
                continue
            mats = list(cand["then"].get("materials") or [])
            if cand["subsequent"]:
                mats += cand["subsequent"].get("materials") or []
            for m in mats:
                if m["id"] not in ev_ids:
                    ev_ids.append(m["id"])
                src = m.get("source") or ""
                if src and src not in sources:
                    sources.append(src)
            judgments += [{"case_id": cand["case_id"], **j}
                          for j in cand["then"].get("judgments") or []]
            gaps += cand["gaps"]
        if evidence_ids is not None:
            ev_ids = list(evidence_ids)
        version = int(self.store._one(
            "SELECT COALESCE(MAX(version),0)+1 AS v FROM history_summary "
            "WHERE review_id=?", (rid,))["v"])
        sid = self.store._next_id("HS", "history_summary")
        generated = _norm(at) or now_iso()
        self.conn.execute(
            "INSERT INTO history_summary(id,review_id,version,topic,text,"
            "author,model,generated_at,applicability,dimensions_json,"
            "evidence_ids_json,sources_json,original_judgments_json,"
            "gaps_json,created_at) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (sid, rid, version, topic or None, text, author, model or None,
             generated, applicability or None,
             json.dumps(list(dimensions or []), ensure_ascii=False),
             json.dumps(ev_ids, ensure_ascii=False),
             json.dumps(sources, ensure_ascii=False),
             json.dumps(judgments, ensure_ascii=False, default=str),
             json.dumps(sorted(set(gaps)), ensure_ascii=False), generated))
        self.conn.commit()
        return self._summary_view(self.store._one(
            "SELECT * FROM history_summary WHERE id=?", (sid,)))

    @staticmethod
    def _summary_view(row: dict) -> dict:
        return {"id": row["id"], "review_id": row["review_id"],
                "version": row["version"], "topic": row.get("topic") or "",
                "text": row["text"], "author": row["author"],
                "model": row.get("model") or "",
                "generated_at": row["generated_at"],
                "applicability": row.get("applicability") or "",
                "dimensions": json.loads(row.get("dimensions_json")
                                         or "[]"),
                "evidence_ids": json.loads(row.get("evidence_ids_json")
                                           or "[]"),
                "sources": json.loads(row.get("sources_json") or "[]"),
                "original_judgments": json.loads(
                    row.get("original_judgments_json") or "[]"),
                "gaps": json.loads(row.get("gaps_json") or "[]")}

    def list_summaries(self, rid: str) -> list[dict]:
        return [self._summary_view(r) for r in self.store._rows(
            "SELECT * FROM history_summary WHERE review_id=? "
            "ORDER BY version", (rid,))]

    def rebuild_summary(self, rid: str, *, version: int | None = None) -> dict:
        """从证据重建：逐条找回证据原文，缺失明确标缺口。"""
        summaries = self.list_summaries(rid)
        if not summaries:
            raise ValueError("尚无摘要可重建")
        summary = next((s for s in summaries if s["version"] == version),
                       summaries[-1] if version is None else None)
        if summary is None:
            raise ValueError(f"摘要版本不存在：v{version}")
        evidence, gaps = [], list(summary["gaps"])
        for eid in summary["evidence_ids"]:
            row = self.store._one("SELECT * FROM observation WHERE id=?",
                                  (eid,)) or self.store._one(
                "SELECT * FROM citation_snapshot WHERE id=?", (eid,)) \
                or self.store._one("SELECT * FROM evidence WHERE id=?",
                                   (eid,))
            if row is None:
                gaps.append(f"证据 {eid} 已缺失，无法复原")
                continue
            evidence.append({
                "id": eid, "title": row.get("title") or "",
                "source": row.get("source") or row.get("url") or "",
                "published_at": row.get("published_at")
                or row.get("visible_at"),
                "received_at": row.get("first_seen_at")
                or row.get("fetched_at") or row.get("visible_at"),
                "content": row.get("content")
                or row.get("snapshot_text") or row.get("excerpt") or ""})
        return {"summary": summary, "evidence": evidence,
                "gaps": sorted(set(gaps)),
                "note": "摘要可由所列证据重建；维度与呈现由用户/模型决定"}

    def export_review(self, rid: str, *, fmt: str = "markdown",
                      reveal: bool = False) -> dict:
        if fmt not in ("markdown", "table"):
            raise ValueError("导出格式应为 markdown/table")
        view = self.get_review(rid, reveal=reveal)
        if fmt == "table":
            lines = ["| 案例 | 当时时点 | 当时判断 | 后续 | 收益 | 出处 | "
                     "数据日期 | 缺口 |",
                     "|---|---|---|---|---|---|---|---|"]
            for c in view["candidates"]:
                if c["excluded"]:
                    continue
                judg = "；".join(j.get("text", "") for j in
                                 c["then"].get("judgments") or [])
                sub = c["subsequent"] or {}
                out = sub.get("price_outcome") or {}
                ret = (f"{out['return_pct']}%" if out.get("comparable")
                       else out.get("incomparable_reason")
                       or "未展开后续")
                mats = list(c["then"].get("materials") or []) + \
                    list(sub.get("materials") or [])
                src = "；".join(sorted({m.get("source") or ""
                                        for m in mats} - {""}))
                dates = "；".join(sorted({
                    str(m.get("published_at") or "")[:10] for m in mats}
                    - {""}))
                later = "；".join(m.get("title", "") for m in
                                  sub.get("materials") or []) or "未展开"
                cell = lambda s: str(s).replace("|", "／").replace("\n", " ")
                lines.append(
                    f"| {cell(c['title'])} | {cell(c['anchor_at'])} | "
                    f"{cell(judg)} | {cell(later)} | {cell(ret)} | "
                    f"{cell(src)} | {cell(dates)} | "
                    f"{cell('；'.join(c['gaps']) or '无')} |")
            lines += ["", f"比较时点：{view['comparison_at']}　"
                          f"冻结：{view['frozen_at']}"]
            md = "\n".join(lines) + "\n"
        else:
            lines = [f"# 历史案例对照 {rid}：{view['question']}", "",
                     f"- 比较时点：{view['comparison_at']}　"
                     f"候选冻结：{view['frozen_at']}　"
                     f"展开后续：{view['revealed_at'] or '未展开'}",
                     f"- 关键词：{'、'.join(view['keywords'])}　"
                     f"标的：{'、'.join(view['symbols'])}　"
                     f"主题：{'、'.join(view['topics'])}", ""]
            for c in view["candidates"]:
                if c["excluded"]:
                    continue
                lines += [f"## {c['title']}（{c['case_type']}:{c['case_id']}）",
                          "", f"- 当时时点：{c['anchor_at']}　{c['comparability']}",
                          "", "### 当时可见", ""]
                for m in c["then"].get("materials") or []:
                    lines += [f"- 《{m.get('title', '')}》出处 "
                              f"{m.get('source') or '未知'}，公开 "
                              f"{m.get('published_at') or '未知'}，本机收到 "
                              f"{m.get('received_at') or '未知'}"
                              + (f"，交易时段 {m['session_label']}"
                                 if m.get("session_label") else "")
                              + (f"，日线结束 {m['close_at']}"
                                 if m.get("close_at") else "")]
                for j in c["then"].get("judgments") or []:
                    lines.append(f"- 当时判断（{j.get('created_at')}）："
                                 f"{j.get('text', '')}")
                if c["subsequent"]:
                    lines += ["", "### 后续演变", ""]
                    for m in c["subsequent"].get("materials") or []:
                        lines.append(
                            f"- 《{m.get('title', '')}》出处 "
                            f"{m.get('source') or '未知'}，公开 "
                            f"{m.get('published_at') or '未知'}")
                    out = c["subsequent"].get("price_outcome") or {}
                    lines.append(
                        f"- 价格结果：{out.get('return_pct')}%"
                        f"（{out.get('contract')}）" if out.get("comparable")
                        else f"- 价格结果：不可比。{out.get('incomparable_reason', '')}")
                lines += ["", f"- 缺口：{'；'.join(c['gaps']) or '无'}", ""]
            for s in view["summaries"]:
                lines += [f"## 摘要 v{s['version']}（{s['author']}"
                          f"{'/' + s['model'] if s['model'] else ''}，"
                          f"生成 {s['generated_at']}）", "", s["text"], "",
                          f"- 主题：{s['topic']}　适用条件：{s['applicability']}",
                          f"- 比较维度：{'、'.join(s['dimensions'])}",
                          f"- 来源：{'、'.join(s['sources'])}",
                          f"- 证据：{'、'.join(s['evidence_ids'])}",
                          f"- 缺口：{'；'.join(s['gaps']) or '无'}", ""]
            md = "\n".join(lines) + "\n"
        out_dir = self.store.research_dir / "exports" / "history"
        out_dir.mkdir(parents=True, exist_ok=True)
        path = out_dir / f"{rid}.md"
        path.write_text(md, encoding="utf-8")
        return {"id": rid, "format": fmt, "markdown": md,
                "path": str(path)}
