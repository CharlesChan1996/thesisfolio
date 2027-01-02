"""新闻页核心（0.4.6）：两条真实内容路径、转载折叠、事件演变、关注保存。

- 01 路径：AKShare stock_news_global_cls（财联社快讯）+ 原始机构 RSS
  （EIA Today in Energy）。解析只用标准库，不新增依赖；拿不到全文时
  只存摘要与原文链接。两条来源仍是候选，授权与线上试取未核对前如实标注。
- 03 分组：稳定原文 ID / 规范网址 / 内容摘要 / 上游关系才折叠转载；
  标题相似只给建议。更正、撤回追加版本，独立反证不折叠；误合并可撤销。
- 04 时间线：共用材料 ID 与发布时间；发布时间未知保留未知；15:00 后标盘后。
- 05 关注：写入已有研究记录（job/monitor），跟踪整个事件，取消不删材料，
  此阶段仅在手动刷新时检查。
存储复用 research.db 的 observation/event，不扩表。
"""
from __future__ import annotations

import difflib
import hashlib
import html
import json
import re
from datetime import datetime, timedelta, timezone
from email.utils import parsedate_to_datetime
from typing import Any, Callable, Iterable, Mapping
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit
from xml.etree import ElementTree as ET

TZ = timezone(timedelta(hours=8))
RELATIONS = ("original", "reprint", "correction", "retraction", "counter")
RELATION_LABELS = {"original": "原文", "reprint": "转载", "correction": "更正",
                   "retraction": "撤回", "counter": "独立反证"}
CHECK_NOTE = "关注已保存；当前仅在手动刷新时检查新材料（自动更新在 v0.5.1）。"
_LICENSE_PENDING = "授权条件待核对（候选来源，未线上试取）"

SOURCES: dict[str, dict] = {
    "cls": {"key": "cls", "name": "财联社快讯", "publisher": "财联社",
            "dataset_id": "channel-ak-09abe77c", "read_method": "akshare",
            "endpoint": "stock_news_global_cls",
            "url": "https://www.cls.cn/telegraph",
            "license": _LICENSE_PENDING, "status": "candidate"},
    "eia": {"key": "eia", "name": "美国 EIA 能源观察",
            "publisher": "美国 EIA 能源观察",
            "dataset_id": "channel-rss-f274d810", "read_method": "rss",
            "url": "https://www.eia.gov/rss/todayinenergy.xml",
            "license": _LICENSE_PENDING, "status": "candidate"},
    # 0.4.10-03：农业原始发布方 RSS，与 EIA 同一订阅接口，不新增页面/工具
    "usda": {"key": "usda", "name": "USDA",
             "publisher": "USDA",
             "dataset_id": "channel-rss-ab4af1af", "read_method": "rss",
             "url": "https://www.usda.gov/rss/latest-releases.xml",
             "license": _LICENSE_PENDING, "status": "candidate"},
    # 0.4.10-02：巨潮公告需标的/日期参数，不进无差别手动刷新
    "cninfo": {"key": "cninfo", "name": "巨潮资讯公告",
               "publisher": "巨潮资讯",
               "dataset_id": "akshare-cninfo-disclosure",
               "read_method": "akshare",
               "endpoint": "stock_zh_a_disclosure_report_cninfo",
               "url": "https://www.cninfo.com.cn/",
               "license": _LICENSE_PENDING, "status": "candidate",
               "requires_params": ["symbol"]},
}


class NewsFetchError(RuntimeError):
    """取数失败（保留原因，与没有新消息分开提示）。"""


_TRACKING = {"utm_source", "utm_medium", "utm_campaign", "utm_term",
             "utm_content", "spm", "from", "ref"}


def canonical_url(url: str) -> str:
    raw = str(url or "").strip()
    if not raw or "://" not in raw:
        return raw
    parts = urlsplit(raw)
    query = urlencode([(k, v) for k, v in parse_qsl(parts.query)
                       if k.lower() not in _TRACKING])
    path = parts.path.rstrip("/") or "/"
    return urlunsplit((parts.scheme.lower(), parts.netloc.lower(),
                       path, query, ""))


def content_digest(text: str) -> str:
    norm = re.sub(r"\s+", "", str(text or ""))
    return hashlib.sha256(norm.encode("utf-8")).hexdigest() if norm else ""


def _iso(dt: datetime | None) -> str:
    if dt is None:
        return ""
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=TZ)
    return dt.astimezone(TZ).isoformat(timespec="seconds")


def _parse_dt(value: Any) -> str:
    s = str(value or "").strip()
    if not s:
        return ""
    try:
        return _iso(parsedate_to_datetime(s))
    except Exception:
        pass
    try:
        return _iso(datetime.fromisoformat(s.replace("Z", "+00:00")))
    except Exception:
        return ""


def _strip_html(text: str) -> str:
    return html.unescape(re.sub(r"<[^>]+>", " ", str(text or ""))).strip()


def _item(**kw) -> dict:
    base = {"title": "", "content": "", "publisher": "", "url": "",
            "upstream_id": "", "published_at": "", "first_seen_at": "",
            "relation": "original", "content_scope": "summary",
            "license": _LICENSE_PENDING, "timezone": "Asia/Shanghai",
            "related": [], "event_title": "", "event_id": ""}
    base.update(kw)
    base["url"] = canonical_url(base["url"])
    # canonical_url 是单篇规范网址（分组键）；来源页 URL 不作分组键
    if "canonical_url" not in kw:
        base["canonical_url"] = base["url"]
    return base


def parse_cls_rows(rows: Iterable[Mapping], *, fetched_at: str = "") -> list[dict]:
    """AKShare stock_news_global_cls 返回行 → 新闻条目（只有快讯摘要）。"""
    out = []
    for r in rows or []:
        title = str(r.get("标题") or r.get("title") or "").strip()
        content = str(r.get("内容") or r.get("content") or "").strip()
        if not title and not content:
            continue
        date = str(r.get("发布日期") or r.get("date") or "").strip()
        time = str(r.get("发布时间") or r.get("time") or "").strip()
        published = _parse_dt(f"{date}T{time}" if date and time else date or time)
        upstream = "cls-" + hashlib.sha256(
            f"{title}|{published}".encode("utf-8")).hexdigest()[:16]
        out.append(_item(
            title=title or content[:80], content=content,
            publisher=SOURCES["cls"]["publisher"], url=SOURCES["cls"]["url"],
            canonical_url="",
            upstream_id=upstream, published_at=published,
            first_seen_at=fetched_at, license=SOURCES["cls"]["license"]))
    return out


def _local(tag: str) -> str:
    return tag.rsplit("}", 1)[-1]


def _child_text(el, names: tuple[str, ...]) -> str:
    for child in el:
        if _local(child.tag) in names and (child.text or "").strip():
            return child.text.strip()
    return ""


def parse_feed(xml_text: str, *, feed_url: str = "", publisher: str = "",
               fetched_at: str = "", license_text: str = "") -> list[dict]:
    """RSS 2.0 / Atom → 新闻条目。只取订阅给的摘要，不冒充全文。"""
    try:
        root = ET.fromstring(str(xml_text or ""))
    except ET.ParseError as e:
        raise NewsFetchError(f"订阅解析失败：{e}") from e
    entries = [el for el in root.iter() if _local(el.tag) in ("item", "entry")]
    out = []
    for el in entries:
        title = _strip_html(_child_text(el, ("title",)))
        link = _child_text(el, ("link",))
        if not link:
            for child in el:
                if _local(child.tag) == "link" and child.get("href"):
                    if child.get("rel") in (None, "alternate"):
                        link = child.get("href")
                        break
                    link = link or child.get("href")
        summary = _strip_html(_child_text(el, ("description", "summary", "content")))
        guid = _child_text(el, ("guid", "id")) or canonical_url(link)
        published = _parse_dt(_child_text(
            el, ("pubDate", "published", "updated", "date")))
        if not title and not summary:
            continue
        out.append(_item(
            title=title or summary[:80], content=summary, publisher=publisher,
            url=link or feed_url, upstream_id=guid, published_at=published,
            first_seen_at=fetched_at, license=license_text or _LICENSE_PENDING))
    return out


def fetch_cls(ak=None, *, fetched_at: str = "") -> list[dict]:
    if ak is None:
        try:
            import akshare as ak  # type: ignore
        except Exception as e:
            raise NewsFetchError(f"AKShare 不可用：{e}") from e
    try:
        df = ak.stock_news_global_cls()
    except Exception as e:
        raise NewsFetchError(f"财联社快讯取数失败：{e}") from e
    rows = df.to_dict("records") if hasattr(df, "to_dict") else list(df or [])
    return parse_cls_rows(rows, fetched_at=fetched_at)


def fetch_feed(source: Mapping, *, opener: Callable | None = None,
               fetched_at: str = "") -> list[dict]:
    url = str(source.get("url") or "")
    try:
        if opener is not None:
            raw = opener(url)
        else:
            import urllib.request
            req = urllib.request.Request(
                url, headers={"User-Agent": "thesisfolio/0.4.6 (local research)"})
            with urllib.request.urlopen(req, timeout=20) as resp:
                raw = resp.read()
    except NewsFetchError:
        raise
    except Exception as e:
        raise NewsFetchError(f"{source.get('name') or url} 取数失败：{e}") from e
    text = raw.decode("utf-8", "replace") if isinstance(raw, bytes) else str(raw)
    return parse_feed(text, feed_url=url,
                      publisher=str(source.get("publisher") or ""),
                      fetched_at=fetched_at,
                      license_text=str(source.get("license") or ""))


def parse_cninfo_rows(rows: Iterable[Mapping], *,
                      fetched_at: str = "") -> list[dict]:
    """AKShare 巨潮公告行 → 新闻条目（只拿到标题/链接，不冒充公告全文）。"""
    out = []
    for r in rows or []:
        title = str(r.get("公告标题") or r.get("标题") or
                    r.get("title") or "").strip()
        if not title:
            continue
        code = str(r.get("代码") or r.get("股票代码") or
                   r.get("symbol") or "").strip()
        name = str(r.get("简称") or r.get("股票简称") or "").strip()
        link = str(r.get("公告链接") or r.get("链接") or
                   r.get("url") or "").strip()
        published = _parse_dt(r.get("公告时间") or r.get("发布时间") or
                              r.get("日期") or "")
        upstream = "cninfo-" + hashlib.sha256(
            (link or f"{code}|{title}|{published}").encode("utf-8")
        ).hexdigest()[:16]
        out.append(_item(
            title=title,
            content=f"{name} {code} 公告：{title}".strip(),
            publisher=SOURCES["cninfo"]["publisher"],
            url=link or SOURCES["cninfo"]["url"],
            canonical_url=canonical_url(link),
            upstream_id=upstream, published_at=published,
            first_seen_at=fetched_at, license=SOURCES["cninfo"]["license"],
            related=[{"symbol": code, "reason": "公告标的"}] if code else []))
    return out


def fetch_cninfo(ak=None, *, symbol: str, start_date: str = "",
                 end_date: str = "", fetched_at: str = "") -> list[dict]:
    """按标的取巨潮公告。真实参数名/返回列待线上试取核对（候选状态）。"""
    if ak is None:
        try:
            import akshare as ak  # type: ignore
        except Exception as e:
            raise NewsFetchError(f"AKShare 不可用：{e}") from e
    fn = getattr(ak, "stock_zh_a_disclosure_report_cninfo", None)
    if fn is None:
        raise NewsFetchError(
            "AKShare 无 stock_zh_a_disclosure_report_cninfo 入口")
    kw: dict[str, Any] = {"symbol": symbol}
    if start_date:
        kw["start_date"] = start_date
    if end_date:
        kw["end_date"] = end_date
    try:
        df = fn(**kw)
    except Exception as e:
        raise NewsFetchError(f"巨潮公告取数失败：{e}") from e
    rows = df.to_dict("records") if hasattr(df, "to_dict") else list(df or [])
    return parse_cninfo_rows(rows, fetched_at=fetched_at)


def default_fetchers(at: str) -> dict[str, Callable[[], list[dict]]]:
    return {"cls": lambda: fetch_cls(fetched_at=at),
            "eia": lambda: fetch_feed(SOURCES["eia"], fetched_at=at),
            "usda": lambda: fetch_feed(SOURCES["usda"], fetched_at=at)}


def _news_meta(item: Mapping) -> dict:
    meta = item.get("metadata") if isinstance(item.get("metadata"), Mapping) else {}
    news = meta.get("news") if isinstance(meta.get("news"), Mapping) else {}
    return dict(news)


def _existing_versions(store, canonical: str, upstream: str) -> list[dict]:
    out = []
    for row in store._rows("SELECT id, metadata_json FROM observation"):
        try:
            meta = json.loads(row.get("metadata_json") or "{}")
        except Exception:
            meta = {}
        news = meta.get("news") or {}
        if (canonical and news.get("canonical_url") == canonical) or \
                (upstream and news.get("upstream_id") == upstream):
            out.append({"id": row["id"],
                        "version": int(news.get("version") or 1)})
    return out


def ingest_news_items(store, items: Iterable[Mapping]) -> dict:
    """写入 research.db；重复响应去重，更正/撤回追加版本。"""
    new = deduped = 0
    ids: list[str] = []
    for raw in items or []:
        it = dict(raw)
        relation = it.get("relation") or "original"
        if relation not in RELATIONS:
            relation = "original"
        canonical = (str(it["canonical_url"]) if "canonical_url" in it
                     else canonical_url(str(it.get("url") or "")))
        upstream = str(it.get("upstream_id") or "")
        prior = _existing_versions(store, canonical, upstream)
        version = int(it.get("version") or 0) or (
            max((p["version"] for p in prior), default=0) + 1
            if relation in ("correction", "retraction") and prior else 1)
        supersedes = it.get("supersedes") or (
            max(prior, key=lambda p: p["version"])["id"]
            if relation in ("correction", "retraction") and prior else "")
        metadata = dict(it.get("metadata") or {})
        metadata["news"] = {
            "relation": relation, "upstream_id": upstream,
            "canonical_url": canonical,
            "digest": content_digest(str(it.get("content") or "")),
            "original_upstream_id": str(it.get("original_upstream_id") or ""),
            "original_id": str(it.get("original_id") or ""),
            "version": version, "supersedes": supersedes,
            "content_scope": it.get("content_scope") or "summary",
            "license": it.get("license") or _LICENSE_PENDING,
            "publisher": it.get("publisher") or it.get("source") or "",
            "timezone": it.get("timezone") or "Asia/Shanghai",
            "related": list(it.get("related") or []),
            "unmerged": bool(it.get("unmerged")),
        }
        if it.get("related") and "market" not in metadata:
            first = (it.get("related") or [{}])[0]
            if first.get("symbol"):
                metadata["market"] = {"symbol": first["symbol"]}
        res = store.ingest_observation(
            title=str(it.get("title") or ""),
            content=str(it.get("content") or ""),
            kind=str(it.get("kind") or "news"),
            source=str(it.get("publisher") or it.get("source") or ""),
            url=canonical or str(it.get("url") or ""),
            published_at=it.get("published_at") or None,
            first_seen_at=it.get("first_seen_at") or None,
            metadata=metadata,
            event_id=it.get("event_id") or None,
            event_title=it.get("event_title") or None)
        obs_id = (res.get("observation") or {}).get("id") or ""
        if obs_id:
            ids.append(obs_id)
        if res.get("deduped"):
            deduped += 1
            continue
        new += 1
        event_id = (res.get("event") or {}).get("id") or it.get("event_id") or ""
        if event_id and obs_id:
            store.attach_observation(event_id, obs_id, role=relation)
    return {"new": new, "deduped": deduped, "ids": ids}


def load_news_items(store, limit: int = 200) -> list[dict]:
    rows = store._rows(
        "SELECT o.*, eo.event_id AS ev_id, eo.role AS ev_role "
        "FROM observation o LEFT JOIN event_observation eo "
        "ON eo.observation_id=o.id "
        "ORDER BY COALESCE(o.published_at, o.first_seen_at) DESC, o.id DESC "
        "LIMIT ?", (limit,))
    out = []
    for r in rows:
        try:
            meta = json.loads(r.get("metadata_json") or "{}")
        except Exception:
            meta = {}
        out.append({
            "id": r["id"], "type": "observation",
            "kind": r.get("kind") or "news",
            "title": r.get("title") or "", "source": r.get("source") or "",
            "published_at": r.get("published_at") or "",
            "first_seen_at": r.get("first_seen_at") or "",
            "url": r.get("url") or "", "content": r.get("content") or "",
            "metadata": meta, "event_id": r.get("ev_id") or "",
            "event_role": r.get("ev_role") or "",
            "simulated": bool(meta.get("simulated")),
            "sort_time": r.get("published_at") or r.get("first_seen_at") or "",
        })
    return out


def get_material(store, material_id: str) -> dict | None:
    for it in load_news_items(store, limit=1000):
        if it["id"] == material_id:
            return it
    return None


def unmerge(store, material_id: str) -> dict:
    """撤销误合并：拆出折叠组独立成行，不删任何记录。"""
    row = store._one("SELECT metadata_json FROM observation WHERE id=?",
                     (material_id,))
    if not row:
        raise ValueError(f"材料不存在：{material_id}")
    try:
        meta = json.loads(row.get("metadata_json") or "{}")
    except Exception:
        meta = {}
    meta.setdefault("news", {})["unmerged"] = True
    store.conn.execute("UPDATE observation SET metadata_json=? WHERE id=?",
                       (json.dumps(meta, ensure_ascii=False), material_id))
    store.conn.commit()
    return {"ok": True, "id": material_id, "unmerged": True}


def _norm_title(title: str) -> str:
    return re.sub(r"[\s：:，,。.;；!！?？\-—_|/\\()（）【】\[\]“”\"']+", "",
                  str(title or "")).lower()


def group_news(items: Iterable[Mapping]) -> list[dict]:
    """折叠同源转载为一行；更正/撤回/反证独立成行；标题相似只建议。"""
    rows_in = [dict(it) for it in items or []]
    for it in rows_in:
        news = _news_meta(it)
        it["_relation"] = news.get("relation") or it.get("event_role") or "original"
        if it["_relation"] not in RELATIONS:
            it["_relation"] = "original"
        it["_upstream"] = news.get("upstream_id") or ""
        it["_canonical"] = (news["canonical_url"] if "canonical_url" in news
                            else canonical_url(it.get("url") or ""))
        it["_digest"] = news.get("digest") or content_digest(it.get("content") or "")
        it["_unmerged"] = bool(news.get("unmerged"))
        it["_news"] = news
    parent = list(range(len(rows_in)))

    def find(i):
        while parent[i] != i:
            parent[i] = parent[parent[i]]
            i = parent[i]
        return i

    def foldable(it):
        return it["_relation"] in ("original", "reprint") and not it["_unmerged"]

    for i, a in enumerate(rows_in):
        if not foldable(a):
            continue
        for j in range(i + 1, len(rows_in)):
            b = rows_in[j]
            if not foldable(b):
                continue
            same = (
                (a["_upstream"] and a["_upstream"] == b["_upstream"])
                or (a["_canonical"] and a["_canonical"] == b["_canonical"])
                or (a["_digest"] and a["_digest"] == b["_digest"])
                or (a["_news"].get("original_upstream_id")
                    and a["_news"]["original_upstream_id"] == b["_upstream"])
                or (b["_news"].get("original_upstream_id")
                    and b["_news"]["original_upstream_id"] == a["_upstream"])
                or (a["_news"].get("original_id") and a["_news"]["original_id"] == b.get("id"))
                or (b["_news"].get("original_id") and b["_news"]["original_id"] == a.get("id")))
            if same:
                parent[find(i)] = find(j)
    groups: dict[int, list[dict]] = {}
    for i, it in enumerate(rows_in):
        groups.setdefault(find(i), []).append(it)

    def rep_key(it):
        return (0 if it["_relation"] == "original" else 1,
                str(it.get("published_at") or it.get("first_seen_at") or "9999"),
                str(it.get("id") or ""))

    out = []
    for members in groups.values():
        members.sort(key=rep_key)
        rep = members[0]
        news = rep["_news"]
        row = {k: v for k, v in rep.items() if not k.startswith("_")}
        reprints = [{k: v for k, v in m.items() if not k.startswith("_")}
                    for m in members[1:]]
        row.update({
            "relation": rep["_relation"],
            "relation_label": RELATION_LABELS[rep["_relation"]],
            "reprints": reprints, "reprint_count": len(reprints),
            "version": int(news.get("version") or 1),
            "supersedes": news.get("supersedes") or "",
            "upstream_id": rep["_upstream"],
            "canonical_url": rep["_canonical"],
            "content_scope": news.get("content_scope") or "",
            "license": news.get("license") or "",
            "related": list(news.get("related") or []),
            "event_id": rep.get("event_id") or "",
            "followed": False, "follow_id": "", "similar_suggestions": [],
        })
        out.append(row)
    for i, a in enumerate(out):
        for b in out[i + 1:]:
            ta, tb = _norm_title(a.get("title")), _norm_title(b.get("title"))
            if ta and tb and difflib.SequenceMatcher(None, ta, tb).ratio() >= 0.85:
                a["similar_suggestions"].append(b["id"])
                b["similar_suggestions"].append(a["id"])
    out.sort(key=lambda r: str(r.get("sort_time") or r.get("published_at")
                               or r.get("first_seen_at") or ""), reverse=True)
    return out


def _after_close(published_at: str) -> bool:
    s = str(published_at or "")
    return len(s) >= 16 and "T" in s and s[11:16] > "15:00"


def build_timeline(items: Iterable[Mapping], *, revisions=None,
                   actual=None) -> list[dict]:
    """事件演变：材料 + 预估修订 + 待公布实到，共用材料 ID 与发布时间。"""
    entries: list[dict] = []
    for it in items or []:
        news = _news_meta(it)
        relation = news.get("relation") or it.get("event_role") or "original"
        published = str(it.get("published_at") or "")
        entries.append({
            "material_id": it.get("id") or "",
            "source_id": news.get("upstream_id") or it.get("id") or "",
            "relation": relation,
            "relation_label": RELATION_LABELS.get(relation, relation),
            "title": it.get("title") or "", "source": it.get("source") or "",
            "published_at": published,
            "time_label": published[:16].replace("T", " ") if published
            else "发布时间未知",
            "after_close": _after_close(published),
            "text": f"{RELATION_LABELS.get(relation, relation)}：{it.get('title') or ''}",
            "related": list(news.get("related") or []),
        })
    for r in revisions or []:
        published = str(r.get("published_at") or "")
        text = f"{r.get('label') or '预估'} {r.get('value')}{r.get('unit') or ''}".strip()
        if r.get("delta") is not None:
            text += f"（{float(r['delta']):+g}{r.get('unit') or ''}）"
        entries.append({
            "material_id": "", "source_id": "", "relation": "estimate",
            "relation_label": "预估", "title": text, "source": "",
            "published_at": published,
            "time_label": published[:16].replace("T", " ") if published
            else "发布时间未知",
            "after_close": _after_close(published), "text": text,
            "value": r.get("value"), "unit": r.get("unit") or "",
            "related": []})
    if isinstance(actual, Mapping) and actual:
        if str(actual.get("status") or "").lower() == "pending":
            when = str(actual.get("publish_date") or "")
            entries.append({
                "material_id": "", "source_id": "", "relation": "actual",
                "relation_label": "实到", "title": "待公布", "source": "",
                "published_at": "",
                "time_label": f"{when} 待公布" if when else "待公布",
                "after_close": False, "pending": True,
                "text": "待公布：等待实际数据公布（不显示未来值）",
                "related": []})
        elif actual.get("value") is not None:
            published = str(actual.get("published_at")
                            or actual.get("publish_date") or "")
            entries.append({
                "material_id": "", "source_id": "", "relation": "actual",
                "relation_label": "实到", "source": "",
                "title": f"实到 {actual['value']}{actual.get('unit') or ''}",
                "published_at": published,
                "time_label": published[:16].replace("T", " "),
                "after_close": _after_close(published),
                "text": f"{actual.get('label') or '实到'} "
                        f"{actual['value']}{actual.get('unit') or ''}",
                "related": []})
    entries.sort(key=lambda e: (0, e["published_at"]) if e["published_at"]
                 else (1, ""))
    return entries


def _event_for_material(store, material_id: str) -> str:
    row = store._one(
        "SELECT event_id FROM event_observation WHERE observation_id=?",
        (material_id,))
    return row["event_id"] if row else ""


def follow_material(store, material_id: str) -> dict:
    """关注材料所属事件（无事件则以材料标题建事件）；返回持久 ID。"""
    mat = get_material(store, material_id)
    if mat is None:
        raise ValueError(f"材料不存在：{material_id}")
    event_id = _event_for_material(store, material_id)
    if not event_id:
        ev = store.record("event", {"title": mat.get("title") or material_id})
        event_id = ev["id"]
        store.attach_observation(event_id, material_id, role="report")
    for mon in store.list_monitors(limit=500):
        payload = mon.get("payload") or {}
        if isinstance(payload, Mapping) and \
                payload.get("follow_event_id") == event_id:
            if mon.get("status") != "active":
                store.set_job_status(mon["id"], "active")
            return {"ok": True, "followed": True, "follow_id": mon["id"],
                    "event_id": event_id, "check_note": CHECK_NOTE}
    ev = store.get_event(event_id) or {}
    mon = store.add_monitor({
        "title": ev.get("title") or mat.get("title") or event_id,
        "follow_event_id": event_id, "check_mode": "manual_refresh",
        "topics": [ev.get("title") or mat.get("title") or ""]})
    return {"ok": True, "followed": True, "follow_id": mon["id"],
            "event_id": event_id, "check_note": CHECK_NOTE}


def unfollow_event(store, event_id: str) -> dict:
    """取消关注只停用跟踪记录，不删除材料或事件。"""
    for mon in store.list_monitors(limit=500):
        payload = mon.get("payload") or {}
        if isinstance(payload, Mapping) and \
                payload.get("follow_event_id") == event_id:
            store.set_job_status(mon["id"], "cancelled")
            return {"ok": True, "followed": False, "follow_id": mon["id"],
                    "event_id": event_id}
    return {"ok": True, "followed": False, "follow_id": "",
            "event_id": event_id}


def list_follows(store) -> list[dict]:
    out = []
    for mon in store.list_monitors(status="active", limit=500):
        payload = mon.get("payload") or {}
        if isinstance(payload, Mapping) and payload.get("follow_event_id"):
            out.append({"follow_id": mon["id"],
                        "event_id": payload["follow_event_id"],
                        "title": payload.get("title") or "",
                        "check_mode": payload.get("check_mode") or "manual_refresh",
                        "check_note": CHECK_NOTE})
    return out


def refresh_sources(store, fetchers: Mapping[str, Callable[[], list[dict]]],
                    *, runtime_root=None, at: str = "") -> dict:
    """手动刷新：逐源隔离失败，保留最后成功时间与已存原文。"""
    from . import dataset_view as dv
    results = []
    for key, fetch in fetchers.items():
        src = SOURCES.get(key, {"key": key, "name": key, "dataset_id": key})
        runtime = dv.load_runtime(runtime_root)
        last_success = str((runtime.get(src["dataset_id"]) or {})
                           .get("last_success_at") or "")
        try:
            res = ingest_news_items(store, fetch())
        except Exception as e:
            reason = str(e) or type(e).__name__
            dv.record_fetch_result(runtime_root, src["dataset_id"], ok=False,
                                   at=at, channel=key, reason=reason)
            results.append({"source": key, "name": src.get("name") or key,
                            "ok": False, "state": "error", "error": reason,
                            "new": 0, "deduped": 0,
                            "last_success_at": last_success,
                            "license": src.get("license") or "",
                            "status": src.get("status") or "candidate"})
            continue
        dv.record_fetch_result(runtime_root, src["dataset_id"], ok=True,
                               at=at, channel=key)
        results.append({"source": key, "name": src.get("name") or key,
                        "ok": True,
                        "state": "updated" if res["new"] else "no_new",
                        "error": "", "new": res["new"],
                        "deduped": res["deduped"], "last_success_at": at,
                        "license": src.get("license") or "",
                        "status": src.get("status") or "candidate"})
    return {"ok": all(r["ok"] for r in results), "results": results,
            "check_note": CHECK_NOTE}


def source_status(runtime_root=None) -> list[dict]:
    """各路径的候选/最后成功/失败状态（供新闻页如实展示）。"""
    from . import dataset_view as dv
    runtime = dv.load_runtime(runtime_root)
    out = []
    for src in SOURCES.values():
        rt = runtime.get(src["dataset_id"]) or {}
        out.append({**src,
                    "last_success_at": str(rt.get("last_success_at") or ""),
                    "last_failure": rt.get("last_failure") or None})
    return out
