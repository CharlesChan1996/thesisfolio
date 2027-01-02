"""0.4.6 新闻：两条真实路径、转载折叠、事件演变、关注保存、引用共用原文（离线）。"""
import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from thesisfolio import news_feed as nf  # noqa: E402
from thesisfolio.research_store import ResearchStore  # noqa: E402

RSS = """<?xml version="1.0" encoding="UTF-8"?>
<rss version="2.0"><channel><title>Today in Energy</title>
<item><title>Crude inventories fall</title>
<link>https://www.eia.gov/todayinenergy/detail.php?id=1&amp;utm_source=rss</link>
<guid isPermaLink="false">eia-2026-001</guid>
<pubDate>Fri, 18 Dec 2026 15:20:00 GMT</pubDate>
<description>Stocks fell by 2 million barrels.</description></item>
<item><title>No date item</title><link>https://www.eia.gov/x/2</link>
<guid>eia-2026-002</guid><description>Undated summary.</description></item>
</channel></rss>"""

ATOM = """<?xml version="1.0" encoding="UTF-8"?>
<feed xmlns="http://www.w3.org/2005/Atom"><title>USDA</title>
<entry><title>WASDE update</title><id>urn:usda:9</id>
<link href="https://www.usda.gov/wasde/9"/>
<published>2026-12-18T10:00:00-05:00</published>
<summary>Soybean estimate revised.</summary></entry></feed>"""


def store(tmp_path):
    return ResearchStore(tmp_path / "research.db", tmp_path / "research")


# ---- 01 两条真实内容路径 ----
def test_cls_rows_parse_title_time_summary_only():
    rows = [{"标题": "财联社快讯：原油库存下降", "内容": "库存下降200万桶。",
             "发布日期": "2026-12-18", "发布时间": "15:20:00"}]
    items = nf.parse_cls_rows(rows, fetched_at="2026-12-18T15:21:00+08:00")
    assert len(items) == 1
    it = items[0]
    assert it["title"].startswith("财联社快讯")
    assert it["published_at"] == "2026-12-18T15:20:00+08:00"
    assert it["first_seen_at"] == "2026-12-18T15:21:00+08:00"
    assert it["publisher"] == "财联社"
    assert it["content_scope"] == "summary"  # 拿不到全文只显示摘要+原文链接
    assert it["url"].startswith("https://www.cls.cn")
    assert it["license"]  # 授权条件保留（待核对也如实写）
    assert it["upstream_id"]
    # 电报页是来源页不是单篇网址：不同快讯不能因共用 URL 折成一行
    rows2 = rows + [{"标题": "另一条快讯", "内容": "完全不同的内容。",
                     "发布日期": "2026-12-18", "发布时间": "15:25:00"}]
    items2 = nf.parse_cls_rows(rows2, fetched_at="2026-12-18T15:26:00+08:00")
    grouped = nf.group_news([
        {"id": f"OB-{i}", "title": x["title"], "content": x["content"],
         "source": x["publisher"], "url": x["url"],
         "published_at": x["published_at"],
         "metadata": {"news": {"relation": "original",
                               "upstream_id": x["upstream_id"],
                               "canonical_url": x.get("canonical_url", "")}}}
        for i, x in enumerate(items2)])
    assert len(grouped) == 2


def test_rss_and_atom_parse_timezone_and_unknown_date():
    items = nf.parse_feed(RSS, feed_url="https://www.eia.gov/rss/todayinenergy.xml",
                          publisher="美国 EIA 能源观察",
                          fetched_at="2026-12-19T00:00:00+08:00")
    assert items[0]["published_at"] == "2026-12-18T23:20:00+08:00"  # GMT 转 +08
    assert items[0]["upstream_id"] == "eia-2026-001"
    assert "utm_source" not in items[0]["url"]  # 规范网址去跟踪参数
    assert items[0]["content_scope"] == "summary"
    # 发布时间未知保留未知，不用抓取时间替代
    assert items[1]["published_at"] == ""
    assert items[1]["first_seen_at"] == "2026-12-19T00:00:00+08:00"
    atom = nf.parse_feed(ATOM, feed_url="https://www.usda.gov/rss/latest-releases.xml",
                         publisher="USDA", fetched_at="2026-12-19T00:00:00+08:00")
    assert atom[0]["published_at"] == "2026-12-18T23:00:00+08:00"
    assert atom[0]["upstream_id"] == "urn:usda:9"


def test_canonical_url_strips_tracking():
    assert nf.canonical_url("HTTPS://Example.com/a/?utm_source=x&b=1#frag") == \
        "https://example.com/a?b=1"


def test_refresh_failure_vs_no_new_and_repeat_dedup(tmp_path):
    s = store(tmp_path)
    good = nf.parse_feed(RSS, feed_url="https://www.eia.gov/rss/todayinenergy.xml",
                         publisher="EIA", fetched_at="2026-12-19T00:00:00+08:00")

    def boom():
        raise RuntimeError("HTTP 503")

    out = nf.refresh_sources(s, {"cls": boom, "eia": lambda: good},
                             runtime_root=tmp_path, at="2026-12-19T00:01:00+08:00")
    by = {r["source"]: r for r in out["results"]}
    assert by["cls"]["ok"] is False and "503" in by["cls"]["error"]
    assert by["eia"]["ok"] is True and by["eia"]["new"] == 2
    # 重复响应：不新增、不报错，与“没有新消息”分开提示
    out2 = nf.refresh_sources(s, {"eia": lambda: good},
                              runtime_root=tmp_path, at="2026-12-19T01:00:00+08:00")
    r = out2["results"][0]
    assert r["ok"] is True and r["new"] == 0 and r["deduped"] == 2
    assert r["state"] == "no_new"
    assert r["last_success_at"] == "2026-12-19T01:00:00+08:00"
    # 失败保留最后成功时间
    out3 = nf.refresh_sources(s, {"eia": boom}, runtime_root=tmp_path,
                              at="2026-12-19T02:00:00+08:00")
    assert out3["results"][0]["state"] == "error"
    assert out3["results"][0]["last_success_at"] == "2026-12-19T01:00:00+08:00"
    s.close()


# ---- 03 折叠转载 / 更正 / 反证 / 撤销误合并（验收：一次导入）----
def _acceptance_items():
    base = {"event_title": "大豆到港预估", "published_at": "2026-12-18T15:20:00+08:00",
            "first_seen_at": "2026-12-18T15:21:00+08:00",
            "related": [{"symbol": "M0", "reason": "到港量影响豆粕原料"}]}
    return [
        {**base, "title": "本周大豆到港预估下调", "content": "预估172万吨。",
         "publisher": "国家粮油信息中心", "url": "https://example.org/orig",
         "upstream_id": "orig-1", "relation": "original"},
        *[{**base, "title": f"转载{i}：大豆到港预估下调", "content": "预估172万吨。",
           "publisher": f"转载站{i}", "url": f"https://mirror{i}.example/a",
           "upstream_id": f"rep-{i}", "relation": "reprint",
           "original_upstream_id": "orig-1"} for i in (1, 2, 3)],
        {**base, "title": "独立调查：到港量并未下调", "content": "港口实测180万吨。",
         "publisher": "独立机构", "url": "https://example.org/counter",
         "upstream_id": "counter-1", "relation": "counter",
         "published_at": "2026-12-18T16:00:00+08:00"},
        {**base, "title": "本周大豆到港预估下调（更正）", "content": "更正：预估175万吨。",
         "publisher": "国家粮油信息中心", "url": "https://example.org/orig",
         "upstream_id": "orig-1", "relation": "correction",
         "published_at": "2026-12-18T17:00:00+08:00"},
    ]


def test_acceptance_import_groups_original_reprints_counter_correction(tmp_path):
    s = store(tmp_path)
    res = nf.ingest_news_items(s, _acceptance_items())
    assert res["new"] == 6
    items = nf.load_news_items(s)
    rows = nf.group_news(items)
    # 原文+三转载只占一组；反证与更正各一行可见
    assert len(rows) == 3
    orig = next(r for r in rows if r["relation"] == "original")
    assert orig["reprint_count"] == 3
    assert len(orig["reprints"]) == 3  # 都能展开
    assert {r["relation"] for r in rows} == {"original", "counter", "correction"}
    corr = next(r for r in rows if r["relation"] == "correction")
    assert corr["version"] == 2 and corr["supersedes"] == orig["id"]
    # 旧证据链接仍指向原版本：原版本仍可按 ID 取到
    assert nf.get_material(s, orig["id"])["content"] == "预估172万吨。"
    # 撤销误合并：一条转载拆出独立成行
    rep_id = orig["reprints"][0]["id"]
    nf.unmerge(s, rep_id)
    rows2 = nf.group_news(nf.load_news_items(s))
    assert len(rows2) == 4
    assert any(r["id"] == rep_id for r in rows2)
    s.close()


def test_title_similarity_only_suggestion_not_merged():
    items = [
        {"id": "OB-1", "title": "大豆到港预估下调至172万吨", "content": "甲",
         "source": "A", "url": "https://a.example/1", "published_at": "2026-12-18T15:20:00+08:00",
         "metadata": {"news": {"relation": "original", "upstream_id": "a1"}}},
        {"id": "OB-2", "title": "大豆到港预估下调至172万吨！", "content": "乙",
         "source": "B", "url": "https://b.example/2", "published_at": "2026-12-18T15:25:00+08:00",
         "metadata": {"news": {"relation": "original", "upstream_id": "b1"}}},
    ]
    rows = nf.group_news(items)
    assert len(rows) == 2  # 标题相似不自动合并
    assert rows[0]["similar_suggestions"] or rows[1]["similar_suggestions"]


# ---- 04 事件演变与共用时间 ----
def test_timeline_estimates_pending_and_after_close():
    items = [
        {"id": "OB-1", "title": "预估下调", "source": "港口周报",
         "published_at": "2026-12-18T15:20:00+08:00", "first_seen_at": "2026-12-18T15:21:00+08:00",
         "metadata": {"news": {"relation": "original", "upstream_id": "o1",
                               "related": [{"symbol": "M0", "reason": "原料"},
                                           {"symbol": "Y0", "reason": "油脂"}]}}},
        {"id": "OB-2", "title": "时间未知快讯", "source": "X", "published_at": "",
         "first_seen_at": "2026-12-19T09:00:00+08:00",
         "metadata": {"news": {"relation": "original", "upstream_id": "o2"}}},
    ]
    tl = nf.build_timeline(
        items,
        revisions=[{"published_at": "2026-12-11T15:20:00+08:00", "value": 180, "unit": "万吨"},
                   {"published_at": "2026-12-18T15:20:00+08:00", "value": 172, "unit": "万吨", "delta": -8}],
        actual={"status": "pending", "value": 168, "unit": "万吨", "publish_date": "2026-12-21"})
    texts = " ".join(e["text"] for e in tl)
    assert "180" in texts and "172" in texts
    assert "待公布" in texts and "168" not in texts  # 未公布不显示未来值
    first = next(e for e in tl if e.get("material_id") == "OB-1")
    assert first["after_close"] is True  # 15:00 价格之后的 15:20 标盘后
    unknown = next(e for e in tl if e.get("material_id") == "OB-2")
    assert unknown["published_at"] == "" and "未知" in unknown["time_label"]
    # 统一来源 ID：时间线条目带 material_id，可点回同一原文
    assert all(e.get("source_id") for e in tl if e.get("material_id"))


# ---- 05 关注真正保存 ----
def test_follow_event_persists_and_unfollow_keeps_material(tmp_path):
    s = store(tmp_path)
    nf.ingest_news_items(s, _acceptance_items())
    orig = next(r for r in nf.group_news(nf.load_news_items(s))
                if r["relation"] == "original")
    out = nf.follow_material(s, orig["id"])
    assert out["followed"] is True and out["follow_id"].startswith("MON-")
    assert out["event_id"]  # 跟踪整个事件，不绑定单篇
    assert "手动刷新" in out["check_note"]
    s.close()
    # 关窗重开保留
    s2 = store(tmp_path)
    follows = nf.list_follows(s2)
    assert [f["event_id"] for f in follows] == [out["event_id"]]
    # 取消关注不删除材料；再次关注复用同一持久 ID
    nf.unfollow_event(s2, out["event_id"])
    assert nf.list_follows(s2) == []
    assert nf.get_material(s2, orig["id"]) is not None
    again = nf.follow_material(s2, orig["id"])
    assert again["follow_id"] == out["follow_id"]
    s2.close()


# ---- 02/06 工作区载荷：按材料 ID、研究首页少量关注更新 ----
def test_workspace_grouped_news_and_overview_follow_only(tmp_path, monkeypatch):
    monkeypatch.setenv("THESISFOLIO_DATA_DIR", str(tmp_path / "data"))
    monkeypatch.setenv("THESISFOLIO_RESEARCH_DIR", str(tmp_path / "research"))
    s = ResearchStore(tmp_path / "data" / "research.db", tmp_path / "research")
    nf.ingest_news_items(s, _acceptance_items())
    orig = next(r for r in nf.group_news(nf.load_news_items(s))
                if r["relation"] == "original")
    nf.follow_material(s, orig["id"])
    s.close()
    sys.path.insert(0, str(ROOT / "scripts"))
    import workbench_data as wd
    ws = wd.build_workspace()
    rows = ws["news"]["items"]
    assert len(rows) == 3  # 折叠后三行
    row = next(r for r in rows if r["id"] == orig["id"])
    assert row["reprint_count"] == 3 and row["followed"] is True
    assert row["related"][0]["symbol"] == "M0" and row["related"][0]["reason"]
    assert row["timeline"]  # 事件演变随行返回
    # 全部材料仍可按 ID 找到（转载/更正引用点回同一版本）
    all_ids = {m["id"] for m in ws["news"]["materials"]}
    assert len(all_ids) == 6
    # 研究首页只放关注相关少量更新，不重复 latest
    ov_news = ws["overview"]["news"]
    assert len(ov_news) <= 3
    assert all(n["id"] != ws["overview"]["latest_change"]["id"] for n in ov_news)
    assert ws["news"]["sources"]  # 两条路径状态（含候选/待核对如实标注）


def test_cli_news_follow_roundtrip(tmp_path):
    env = {**os.environ, "THESISFOLIO_DATA_DIR": str(tmp_path / "data"),
           "THESISFOLIO_RESEARCH_DIR": str(tmp_path / "research"),
           "PYTHONUTF8": "1"}
    s = ResearchStore(tmp_path / "data" / "research.db", tmp_path / "research")
    nf.ingest_news_items(s, _acceptance_items()[:1])
    mat = nf.load_news_items(s)[0]["id"]
    s.close()
    script = str(ROOT / "scripts" / "workbench_data.py")
    p = subprocess.run([sys.executable, "-X", "utf8", script, "news-follow",
                        "follow", mat], capture_output=True, text=True,
                       encoding="utf-8", env=env, cwd=str(ROOT))
    assert p.returncode == 0, p.stdout + p.stderr
    out = json.loads(p.stdout)
    assert out["followed"] is True and out["follow_id"]


# ---- 前端接线契约 ----
def test_frontend_news_wiring():
    js = (ROOT / "workbench" / "public" / "app.js").read_text(encoding="utf-8")
    html = (ROOT / "workbench" / "public" / "index.html").read_text(encoding="utf-8")
    server = (ROOT / "workbench" / "server.mjs").read_text(encoding="utf-8")
    for needle in ("/api/news-refresh", "/api/news-follow", "reprint_count",
                   "关注事件", "手动刷新", "data-open-news", "related"):
        assert needle in js, needle
    assert "持续跟踪在 v0.4.6 接入" not in js  # 假按钮已接通
    assert "news-refresh" in html or "news-refresh" in js
    assert "/api/news-refresh" in server and "/api/news-follow" in server
