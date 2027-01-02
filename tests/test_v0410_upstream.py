"""0.4.10 扩充社区数据源（选做）：巨潮公告、USDA RSS、候选试取与清单（离线）。"""
import json
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from thesisfolio import news_feed as nf  # noqa: E402
from thesisfolio import upstream_trial as ut  # noqa: E402
from thesisfolio.dataset_catalog import (  # noqa: E402
    DatasetDefinition, import_channel_candidates)
from thesisfolio.research_store import ResearchStore  # noqa: E402

AT = "2027-01-02T14:00:00+08:00"
RSS = """<?xml version="1.0"?><rss version="2.0"><channel><title>USDA</title>
<item><title>WASDE soybean estimate</title><link>https://www.usda.gov/w/1</link>
<guid>usda-1</guid><pubDate>Fri, 18 Dec 2026 10:00:00 GMT</pubDate>
<description>Soybean ending stocks revised.</description></item>
</channel></rss>"""


def cand(kind="rss", name="USDA", endpoint="https://www.usda.gov/rss/latest-releases.xml",
         category="农业"):
    return DatasetDefinition(
        id=f"channel-{kind}-test0001", name=name, description="候选",
        type="news", read_method={"rss": "rss", "html": "web", "ak": "akshare"}[kind],
        status="candidate", category=category,
        locator={"url": endpoint} if kind != "ak" else {"endpoint": endpoint})


# ---- 02 巨潮公告 ----
def test_cninfo_rows_parse_announcement_identity():
    rows = [{"代码": "600519", "简称": "贵州茅台",
             "公告标题": "贵州茅台2026年度业绩预告",
             "公告时间": "2026-12-18 18:30:00",
             "公告链接": "https://www.cninfo.com.cn/new/disclosure/detail?stockCode=600519&announcementId=123"}]
    items = nf.parse_cninfo_rows(rows, fetched_at=AT)
    assert len(items) == 1
    it = items[0]
    assert it["title"].endswith("业绩预告")
    assert it["published_at"] == "2026-12-18T18:30:00+08:00"
    assert it["publisher"] == "巨潮资讯"
    assert it["related"][0]["symbol"] == "600519"
    assert "announcementId=123" in it["url"]
    assert it["upstream_id"]  # 稳定原文 ID，同源不翻倍靠它
    assert it["content_scope"] == "summary"  # 只拿到标题/链接，不冒充公告全文
    assert it["license"]


def test_cninfo_fetch_injected_and_missing_function(tmp_path):
    seen = {}

    class FakeAK:
        def stock_zh_a_disclosure_report_cninfo(self, **kw):
            seen.update(kw)
            return [{"代码": "000001", "简称": "平安银行", "公告标题": "分红公告",
                     "公告时间": "2026-12-18", "公告链接": "https://x.cn/a/1"}]

    items = nf.fetch_cninfo(FakeAK(), symbol="000001", start_date="20261201",
                            end_date="20261231", fetched_at=AT)
    assert seen["symbol"] == "000001"
    assert items[0]["related"][0]["symbol"] == "000001"
    with pytest.raises(nf.NewsFetchError):
        nf.fetch_cninfo(object(), symbol="000001", fetched_at=AT)
    # 同一公告重复导入不翻倍
    s = ResearchStore(tmp_path / "research.db", tmp_path / "research")
    r1 = nf.ingest_news_items(s, items)
    r2 = nf.ingest_news_items(s, items)
    assert r1["new"] == 1 and r2["new"] == 0 and r2["deduped"] == 1
    s.close()


# ---- 03 USDA 原始机构 RSS 接入既有手动刷新（不新增页面/工具）----
def test_usda_source_wired_with_candidate_id():
    assert nf.SOURCES["usda"]["dataset_id"] == "channel-rss-ab4af1af"
    assert nf.SOURCES["usda"]["status"] == "candidate"  # 未线上试取不标已验证
    assert set(nf.default_fetchers(AT)) == {"cls", "eia", "usda"}
    ids = {c.id for c in import_channel_candidates()}
    assert nf.SOURCES["usda"]["dataset_id"] in ids
    assert nf.SOURCES["cninfo"]["endpoint"] == \
        "stock_zh_a_disclosure_report_cninfo"
    assert "cninfo" not in nf.default_fetchers(AT)  # 公告需标的参数，不无差别全量刷


# ---- 05 候选试取分类 ----
def test_probe_rss_sample_ok_not_verified():
    r = ut.probe_candidate(cand(), opener=lambda url: (200, RSS), at=AT)
    assert r["trial_status"] == "sample_ok"
    assert r["sample"]["title"] == "WASDE soybean estimate"
    assert r["sample"]["published_at"] == "2026-12-18T18:00:00+08:00"
    assert r["access"] == "https://www.usda.gov/rss/latest-releases.xml"
    assert r["verified"] is False  # 试取有样本 != 样本对照通过


@pytest.mark.parametrize("opener,status", [
    (lambda url: (403, "Forbidden"), "needs_auth"),
    (lambda url: (401, ""), "needs_auth"),
    (lambda url: (200, "<html><title>登录</title>请登录后查看</html>"), "needs_auth"),
    (lambda url: (500, "err"), "unavailable"),
    (lambda url: (200, "<rss><channel></channel></rss>"), "unavailable"),
])
def test_probe_classifies_auth_and_unavailable(opener, status):
    r = ut.probe_candidate(cand(), opener=opener, at=AT)
    assert r["trial_status"] == status and r["reason"]


def test_probe_timeout_and_ak_pending():
    def boom(url):
        raise TimeoutError("timed out")
    r = ut.probe_candidate(cand(), opener=boom, at=AT)
    assert r["trial_status"] == "unavailable" and "timed out" in r["reason"]
    ak = cand(kind="ak", name="财联社", endpoint="stock_news_global_cls")
    r2 = ut.probe_candidate(ak, at=AT)  # 无注入调用器：待核对，不假装试过
    assert r2["trial_status"] == "pending"
    r3 = ut.probe_candidate(
        ak, ak_call=lambda ep: [{"标题": "快讯", "内容": "x",
                                 "发布日期": "2026-12-18", "发布时间": "15:20:00"}],
        at=AT)
    assert r3["trial_status"] == "sample_ok" and r3["sample"]["title"] == "快讯"


def test_trial_batch_isolation_runtime_and_inventory(tmp_path):
    good = cand()
    bad = DatasetDefinition(
        id="channel-rss-bad00001", name="坏源", description="候选", type="news",
        read_method="rss", status="candidate", category="市场",
        locator={"url": "https://bad.example/feed"})
    never = DatasetDefinition(
        id="channel-rss-never001", name="未试", description="候选", type="news",
        read_method="rss", status="candidate", category="市场",
        locator={"url": "https://never.example/feed"})

    def opener(url):
        if "bad" in url:
            raise ConnectionError("dns fail")
        return 200, RSS

    out = ut.trial_candidates(tmp_path, [good, bad], opener=opener, at=AT)
    by = {r["id"]: r for r in out}
    assert by[good.id]["trial_status"] == "sample_ok"
    assert by[bad.id]["trial_status"] == "unavailable"  # 一条失效不拖垮其他
    inv = ut.upstream_inventory([good, bad, never], root=tmp_path)
    assert inv["counts"] == {"verified": 0, "needs_auth": 0,
                             "unavailable": 1, "pending": 2}
    # sample_ok 仍归待核对（待样本对照），并带样本/时间/访问方式
    row = next(r for r in inv["rows"] if r["id"] == good.id)
    assert row["bucket"] == "pending" and row["sample"]["title"]
    assert row["trial_at"] == AT and row["access"].startswith("https://")


def test_disable_candidate_excluded_and_restore(tmp_path):
    d = cand()
    ut.set_candidate_enabled(tmp_path, d, enabled=False)
    out = ut.trial_candidates(tmp_path, [d], opener=lambda u: (200, RSS), at=AT)
    assert out[0]["trial_status"] == "disabled"
    inv = ut.upstream_inventory([d], root=tmp_path)
    assert inv["rows"][0]["disabled"] is True
    ut.set_candidate_enabled(tmp_path, d, enabled=True)
    out2 = ut.trial_candidates(tmp_path, [d], opener=lambda u: (200, RSS), at=AT)
    assert out2[0]["trial_status"] == "sample_ok"


def test_replay_drift_detection():
    old = {"title": "WASDE", "published_at": "2026-12-18T18:00:00+08:00",
           "count": 20}
    assert ut.replay_drift(old, dict(old)) == []
    drift = ut.replay_drift(old, {"title": "", "published_at": "", "count": 0})
    assert drift  # 升级回放：空结果/字段消失必须报漂移
    assert ut.replay_drift(old, None)


def test_inventory_cli_offline_lists_71_pending(tmp_path):
    env = dict(**__import__("os").environ)
    out = subprocess.run(
        [sys.executable, str(ROOT / "scripts" / "upstream_trial.py"),
         "--list", "--root", str(tmp_path)],
        capture_output=True, text=True, cwd=ROOT, env=env, timeout=60)
    assert out.returncode == 0, out.stderr
    data = json.loads(out.stdout)
    assert sum(data["counts"].values()) == 71
    assert data["counts"]["pending"] == 71  # 未试取如实全待核对
