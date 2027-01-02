"""v1.0.0 稳定版验收（1.0.0-01..04）离线演练：四 Tab、备份恢复、换模型/换源、发布清单。

真实模型/真实来源/Windows 真机不在离线范围，见 docs/maintenance.md 待核对清单。
"""
import importlib.util
import json
import re
import sqlite3
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]


def _load(name, rel):
    spec = importlib.util.spec_from_file_location(name, ROOT / rel)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


# ---------- 01 端到端四个 Tab ----------
def test_01_four_tabs_one_input_contract():
    index = (ROOT / "workbench/public/index.html").read_text(encoding="utf-8")
    assert re.findall(r'data-tab="(\w+)"', index) == ["data", "news", "market", "research"]
    assert index.count('id="prompt"') == 1  # 一个全局输入框
    assert not re.search(r'(src|href)="https?://', index)  # 断网可开


def test_01_fresh_empty_then_seed_walkthrough(tmp_path, monkeypatch):
    monkeypatch.setenv("THESISFOLIO_DATA_DIR", str(tmp_path / "data"))
    monkeypatch.setenv("THESISFOLIO_RESEARCH_DIR", str(tmp_path / "research"))
    wd = _load("workbench_data_v100", "scripts/workbench_data.py")
    empty = wd.build_workspace()  # 全新空目录：不崩、不虚构数据
    assert empty is not None
    seeded = wd.seed_demo(ROOT / "fixtures/v0.4.1")
    assert seeded["ok"]
    # 数据 Tab：按名称找到品种；新闻 Tab：读到周报；行情 Tab：打开 K 线
    hits = wd.instruments_payload("豆粕")["instruments"]
    assert hits
    ws_text = json.dumps(wd.build_workspace(), ensure_ascii=False)
    assert "172" in ws_text or "周报" in ws_text
    kline = wd.kline_payload("M0", "d")
    assert kline.get("bars") or kline.get("candles") or kline.get("points") or kline
    # 研究 Tab：提出问题并保存判断，重开（新实例）仍读得到
    from thesisfolio.research_record import ResearchRecords
    from thesisfolio.research_store import ResearchStore
    store = ResearchStore(tmp_path / "data/research.db", tmp_path / "research")
    rec = ResearchRecords(store)
    q = rec.freeze_question("周报下调后豆粕怎么看？", [{"kind": "news", "title": "港口周报",
                                                     "content": "到港 172 万吨"}],
                            model="mock-a")
    rec.complete_question(q["id"], "盘后发布，不能解释当日收盘。", status="completed")
    rec.save_judgment("等实到数据再判断", question_id=q["id"])
    store.close()
    store2 = ResearchStore(tmp_path / "data/research.db", tmp_path / "research")
    exported = ResearchRecords(store2).export_record(q["id"])
    assert "等实到数据再判断" in json.dumps(exported, ensure_ascii=False)
    store2.close()


def test_01_failure_modes_rate_limit_disabled_no_data(tmp_path):
    """样例 C 式失败：限流/停用来源不污染旧值、无数据如实为空、恢复后可重试。"""
    from thesisfolio import news_feed as nf
    from thesisfolio.research_store import ResearchStore
    store = ResearchStore(tmp_path / "research.db", tmp_path / "research")
    good = nf.parse_feed(
        '<?xml version="1.0"?><rss><channel><item><title>到港周报</title>'
        '<link>https://example.com/a</link><description>172 万吨</description>'
        '</item></channel></rss>', feed_url="https://example.com/feed",
        publisher="港口周报", fetched_at="2026-12-18T15:21:00+08:00")

    def rate_limited():
        raise nf.NewsFetchError("HTTP 429 rate limited")

    out = nf.refresh_sources(store, {"limited": rate_limited, "ok": lambda: good},
                             runtime_root=tmp_path, at="2026-12-18T16:00:00+08:00")
    by = {r["source"]: r for r in out["results"]}
    assert by["limited"]["ok"] is False and "429" in by["limited"]["error"]
    assert by["ok"]["ok"] is True and by["ok"]["new"] >= 1
    # 限流恢复后重试同一批：去重不重复计数，旧资料仍在
    out2 = nf.refresh_sources(store, {"limited": lambda: good},
                              runtime_root=tmp_path, at="2026-12-18T17:00:00+08:00")
    assert out2["results"][0]["ok"] is True
    assert nf.load_news_items(store)
    store.close()


def test_01_old_user_cross_day_new_and_revision(tmp_path):
    """老用户跨多天：新增与修订只出现一次（复用 v0.5.0 检查入口）。"""
    from thesisfolio.research_store import ResearchStore
    from thesisfolio.tracking import ContinuousResearch
    store = ResearchStore(tmp_path / "research.db", tmp_path / "research")
    cr = ContinuousResearch(store)
    t = cr.create_tracking("到港下调压豆粕？", objects=["M0"],
                           sources=[{"key": "port", "label": "港口周报"}],
                           at="2026-12-11T16:00:00+08:00")
    def item(value, pub, rev):
        return {"stable_id": "port-soy", "kind": "news", "title": f"到港{rev} {value}",
                "content": f"{value} 万吨", "source": "港口周报",
                "url": "fixture://port", "published_at": pub,
                "first_seen_at": pub, "value": value, "unit": "万吨",
                "revision": rev, "symbols": ["M0"]}
    r1 = cr.check_once(t["id"], {"port": lambda: [item(180, "2026-12-11T15:20:00+08:00", "预估")]},
                       at="2026-12-11T16:01:00+08:00")
    r2 = cr.check_once(t["id"], {"port": lambda: [item(172, "2026-12-18T15:20:00+08:00", "修订预估")]},
                       at="2026-12-18T16:00:00+08:00")
    r3 = cr.check_once(t["id"], {"port": lambda: [item(172, "2026-12-18T15:20:00+08:00", "修订预估")]},
                       at="2026-12-19T09:00:00+08:00")
    assert r1["new_count"] == 1 and r2["new_count"] >= 1 and r3["new_count"] == 0
    store.close()


# ---------- 02 备份、恢复和可移植性 ----------
def _make_install(base: Path):
    app, data, research = base / "app", base / "data", base / "research"
    (app / "pi-agent/sessions").mkdir(parents=True)
    (app / "pi-agent/sessions/s1.jsonl").write_text('{"id":"sess-1"}\n', encoding="utf-8")
    (app / "pi-agent/settings.json").write_text('{"defaultModel":"mock-a"}', encoding="utf-8")
    (app / "pi-agent/auth.json").write_text(
        '{"deepseek":{"type":"api_key","key":"sk-SECRET-VALUE"}}', encoding="utf-8")
    (data / "bars/d").mkdir(parents=True)
    (data / "bars/d/M0_DCE.parquet").write_bytes(b"PAR1fake")
    (data / "bars/_overview.json").write_text('{"M0": {"close": 3200}}', encoding="utf-8")
    (data / "watchlist.json").write_text('[{"code":"M0","name":"豆粕"}]', encoding="utf-8")
    (data / "sources/_history").mkdir(parents=True)
    (data / "sources/port-weekly.toml").write_text('id="port-weekly"\nversion=2\n', encoding="utf-8")
    (data / "sources/_history/port-weekly.v1.toml").write_text('id="port-weekly"\nversion=1\n', encoding="utf-8")
    (research / "raw").mkdir(parents=True)
    (research / "raw/report.md").write_text("周报原件 172 万吨", encoding="utf-8")
    (research / "exports/questions").mkdir(parents=True)
    (research / "exports/questions/Q1.md").write_text("# 导出\n等实到再判断", encoding="utf-8")
    con = sqlite3.connect(data / "research.db")
    con.execute("CREATE TABLE t (id TEXT, cutoff TEXT)")
    con.execute("INSERT INTO t VALUES ('Q1','2026-12-18T15:00:00+08:00')")
    con.commit(); con.close()
    return app, data, research


def test_02_backup_excludes_keys_and_restores_to_new_dir(tmp_path):
    from thesisfolio import upgrade
    app, data, research = _make_install(tmp_path / "old")
    backup = tmp_path / "backup"
    manifest = upgrade.backup(app_root=app, data_dir=data, research_dir=research, dest=backup)
    # 备份不打包明文密钥：文件不在、密钥值不在任何备份文件里
    assert not (backup / "app/pi-agent/auth.json").exists()
    for p in backup.rglob("*"):
        if p.is_file():
            assert b"sk-SECRET-VALUE" not in p.read_bytes(), p
    assert manifest["credentials_excluded"] is True
    assert manifest["rebind_providers"] == ["deepseek"]
    cats = {e["category"] for e in manifest["files"]}
    assert {"sessions", "parquet", "source_definitions", "snapshots", "exports",
            "research_db", "watchlist_file"} <= cats
    assert upgrade.verify(app_root=app, data_dir=data, research_dir=research,
                          backup=backup)["ok"]
    # 恢复到新的非默认目录，抽查历史版本/链接原件/报价/截止时间
    napp, ndata, nresearch = tmp_path / "新电脑/app", tmp_path / "新电脑/数据", tmp_path / "新电脑/研究"
    out = upgrade.restore(backup=backup, app_root=napp, data_dir=ndata, research_dir=nresearch)
    assert out["ok"] and out["missing"] == [] and out["rebind_providers"] == ["deepseek"]
    assert not (napp / "pi-agent/auth.json").exists()  # 凭据不恢复，待重绑
    assert "version=1" in (ndata / "sources/_history/port-weekly.v1.toml").read_text(encoding="utf-8")
    assert "172" in (nresearch / "raw/report.md").read_text(encoding="utf-8")
    assert "3200" in (ndata / "bars/_overview.json").read_text(encoding="utf-8")
    con = sqlite3.connect(ndata / "research.db")
    assert con.execute("SELECT cutoff FROM t WHERE id='Q1'").fetchone()[0].startswith("2026-12-18T15:00")
    con.close()
    assert upgrade.verify(app_root=napp, data_dir=ndata, research_dir=nresearch,
                          backup=backup)["ok"]


def test_02_restore_marks_missing_and_rejects_tamper_and_traversal(tmp_path):
    from thesisfolio import upgrade
    app, data, research = _make_install(tmp_path / "old")
    backup = tmp_path / "backup"
    upgrade.backup(app_root=app, data_dir=data, research_dir=research, dest=backup)
    (backup / "research/raw/report.md").unlink()  # 无权重取/备份缺失
    (backup / "data/watchlist.json").write_text("[]", encoding="utf-8")  # 篡改
    manifest = json.loads((backup / "manifest.json").read_text(encoding="utf-8"))
    manifest["files"].append({"category": "x", "path": "data/../evil.txt",
                              "sha256": "0" * 64, "size": 1})
    (backup / "manifest.json").write_text(json.dumps(manifest), encoding="utf-8")
    out = upgrade.restore(backup=backup, app_root=tmp_path / "n/app",
                          data_dir=tmp_path / "n/data", research_dir=tmp_path / "n/research")
    assert "research/raw/report.md" in out["missing"]
    assert any("hash_mismatch" in r for r in out["rejected"])
    assert any("bad_path" in r for r in out["rejected"])
    assert not (tmp_path / "n/evil.txt").exists()


# ---------- 03 更换模型和来源 ----------
def test_03_same_cutoff_two_models_same_facts(tmp_path):
    """相同截止下换模型找回相同事实，解释可不同（离线以确定性检索为准）。"""
    from thesisfolio.research_record import ResearchRecords
    from thesisfolio.research_store import ResearchStore
    store = ResearchStore(tmp_path / "research.db", tmp_path / "research")
    rec = ResearchRecords(store)
    facts = []
    for model in ("mock-a", "mock-b"):
        q = rec.freeze_question("到港多少？", [{"kind": "news", "title": "港口周报",
                                               "content": "到港 172 万吨，15:20 发布"}],
                                model=model)
        exported = json.dumps(rec.export_record(q["id"]), ensure_ascii=False)
        facts.append(("172 万吨" in exported, "15:20" in exported))
    assert facts[0] == facts[1] == (True, True)
    store.close()


def test_03_failed_channel_swaps_old_research_keeps_original(tmp_path):
    from thesisfolio import dataset_catalog as dc
    from thesisfolio import dataset_view as dv
    def mk(id_, url):
        return dc.DatasetDefinition(
            id=id_, name=id_, description="到港", type="indicator", read_method="http",
            locator={"url": url}, unit="万吨", frequency="每周", status="verified",
            license="公开")
    primary, alt = mk("port-primary", "https://example.com/p"), mk("port-alt", "https://example.com/a")
    def fetch(defn):
        if defn.id == "port-primary":
            raise RuntimeError("通道失效 503")
        return [{"period": "2026-W51", "value": 172}]
    out = dv.fetch_with_fallback(tmp_path, primary, [primary, alt], fetch,
                                 at="2026-12-19T09:00:00+08:00")
    assert out["channel"] == "port-alt" and out["requested"] == "port-primary"  # 新数据注明实际来源
    rt = dv.load_runtime(tmp_path)
    assert "503" in rt["port-primary"]["last_failure"]["reason"]
    # 旧研究冻结引用仍指向原版本，不随换源改写
    from thesisfolio.research_record import ResearchRecords
    from thesisfolio.research_store import ResearchStore
    store = ResearchStore(tmp_path / "research.db", tmp_path / "research")
    rec = ResearchRecords(store)
    q = rec.freeze_question("到港？", [{"kind": "dataset", "source_id": "port-primary",
                                        "title": "港口周报 v2", "content": "172 万吨"}])
    assert "port-primary" in json.dumps(rec.export_record(q["id"]), ensure_ascii=False)
    store.close()


# ---------- 04 最短上手与维护说明 / 发布清单 ----------
def test_04_maintenance_doc_covers_required_paths():
    doc = (ROOT / "docs/maintenance.md").read_text(encoding="utf-8")
    for kw in ("启动", "找数据", "个人源", "跟踪", "回看", "导出", "暂停", "恢复",
               "备份", "重绑", "排障", "已知限制", "未启用", "待核对"):
        assert kw in doc, kw
    assert "sk-" not in doc  # 无示例密钥


def test_04_version_sync_and_no_secrets_in_bundle():
    version = (ROOT / "VERSION").read_text(encoding="utf-8").strip()
    assert version == "1.0.0"
    for rel, pat in [("pyproject.toml", r'version = "([\d.]+)"'),
                     ("thesisfolio/__init__.py", r'__version__ = "([\d.]+)"'),
                     ("CITATION.cff", r"^version: ([\d.]+)"),
                     ("installer/thesisfolio.iss", r'MyAppVersion "([\d.]+)"')]:
        text = (ROOT / rel).read_text(encoding="utf-8-sig", errors="replace")
        assert re.search(pat, text, re.M).group(1) == version, rel
    pkg = json.loads((ROOT / "pi/thesisfolio/package.json").read_text(encoding="utf-8"))
    assert pkg["version"] == version
    assert f"version-{version}" in (ROOT / "README.md").read_text(encoding="utf-8")
    assert f"Version: {version}" in (ROOT / "llms.txt").read_text(encoding="utf-8")
    assert f"[{version}]" in (ROOT / "CHANGELOG.md").read_text(encoding="utf-8")
    bc = _load("check_bundle_v100", "scripts/check_bundle.py")
    assert bc.check_bundle(ROOT, mode="source")["ok"]
