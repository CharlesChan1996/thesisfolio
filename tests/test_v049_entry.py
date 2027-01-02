"""v0.5.0 单入口切换与可回退发布：离线可验部分（Windows 真机/真实模型另标待核对）。"""
from __future__ import annotations

import importlib.util
import json
import os
import re
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))


def _load(name: str, rel: str):
    spec = importlib.util.spec_from_file_location(name, ROOT / rel)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


# 0.5.0-05 版本同步清单（AGENTS.md）+ README/llms
def test_version_synced_current():
    assert (ROOT / "VERSION").read_text().strip() == "1.0.0"
    assert 'version = "1.0.0"' in (ROOT / "pyproject.toml").read_text(encoding="utf-8")
    assert '__version__ = "1.0.0"' in (ROOT / "thesisfolio/__init__.py").read_text(encoding="utf-8")
    assert json.loads((ROOT / "pi/thesisfolio/package.json").read_text(encoding="utf-8"))["version"] == "1.0.0"
    assert "version: 1.0.0" in (ROOT / "CITATION.cff").read_text(encoding="utf-8")
    assert '#define MyAppVersion "1.0.0"' in (ROOT / "installer/thesisfolio.iss").read_text(encoding="utf-8-sig")
    assert "## [1.0.0]" in (ROOT / "CHANGELOG.md").read_text(encoding="utf-8")
    assert "version-1.0.0" in (ROOT / "README.md").read_text(encoding="utf-8")
    assert "Version: 1.0.0" in (ROOT / "llms.txt").read_text(encoding="utf-8")


# 0.5.0-01/05 入口开关可回退、幂等、坏配置不丢原件
def test_entry_switch_rollback_idempotent(tmp_path):
    from thesisfolio import entry

    cfg = tmp_path / "中文路径" / "entry.json"
    assert entry.read_default(cfg) == "workbench"  # 缺文件默认新工作台
    entry.set_default(cfg, "legacy")
    assert entry.read_default(cfg) == "legacy"
    entry.set_default(cfg, "legacy")  # 幂等
    entry.set_default(cfg, "workbench")
    assert entry.read_default(cfg) == "workbench"
    with pytest.raises(ValueError):
        entry.set_default(cfg, "bogus")
    cfg.write_text("{坏 json", encoding="utf-8")
    assert entry.read_default(cfg) == "workbench"  # 坏配置回退默认且不改原件
    assert cfg.read_text(encoding="utf-8") == "{坏 json"
    # 仓库随包默认配置指向新工作台
    assert entry.read_default(ROOT / "config/entry.json") == "workbench"


def test_launch_default_dispatcher_dry_run(tmp_path):
    cfg = tmp_path / "entry.json"
    env = {**os.environ, "THESISFOLIO_ENTRY_CONFIG": str(cfg), "PYTHONUTF8": "1"}
    def run(*a):
        return subprocess.run([sys.executable, "-X", "utf8", str(ROOT / "scripts/launch_default.py"), *a],
                              capture_output=True, text=True, encoding="utf-8", env=env, timeout=60)
    r = run("--dry-run"); assert r.returncode == 0 and "launch_workbench.py" in r.stdout
    r = run("--set", "legacy"); assert r.returncode == 0
    r = run("--dry-run"); assert "launch_web.py" in r.stdout
    r = run("--set", "workbench"); assert r.returncode == 0
    r = run("--dry-run"); assert "launch_workbench.py" in r.stdout


def test_cmd_entries_single_default_and_legacy_fallback():
    main = (ROOT / "启动量化工作台.cmd").read_text(encoding="utf-8", errors="replace")
    assert "launch_default.py" in main
    legacy = (ROOT / "启动旧版工作台（回退）.cmd").read_text(encoding="utf-8", errors="replace")
    assert "launch_web.py" in legacy
    stop = (ROOT / "停止量化工作台.cmd").read_text(encoding="utf-8", errors="replace")
    assert "stop_web.py" in stop


def test_stop_collects_both_backends_own_pids_only(tmp_path):
    stop = _load("stop_web_v049", "scripts/stop_web.py")
    root = tmp_path / "app"; data = tmp_path / "data"
    (root / "pi-agent/pi-web-run").mkdir(parents=True)
    (data / "workbench").mkdir(parents=True)
    (root / "pi-agent/pi-web-run/a.json").write_text(json.dumps({"pid": 111, "nextPid": 222}), encoding="utf-8")
    (data / "workbench/server.json").write_text(json.dumps({"pid": 333, "port": 30161}), encoding="utf-8")
    (data / "workbench/server.json").exists()
    pids = stop.collect_pids(root=root, data_dir=data)
    assert sorted(pids) == [111, 222, 333]
    assert os.getpid() not in pids


def test_installer_single_desktop_entry_and_release_includes_workbench():
    iss = (ROOT / "installer/thesisfolio.iss").read_text(encoding="utf-8-sig")
    desktop = [ln for ln in iss.splitlines() if "{autodesktop}" in ln]
    assert len(desktop) == 1 and "启动量化工作台.cmd" in desktop[0]
    assert "启动旧版工作台（回退）.cmd" in iss  # 回退入口只在开始菜单
    assert "uninsneveruninstall" in iss  # 升级/卸载不删 data
    rel = (ROOT / "scripts/release.ps1").read_text(encoding="utf-8-sig", errors="replace")
    assert "'workbench'" in rel  # 新工作台前端/宿主随包（此前缺失）
    assert "pi-agent\\auth.json" in rel and "pi-agent\\sessions" in rel  # 不打包凭据/会话


# 0.5.0-02 旧资料清单/备份/对照，幂等、不泄密、失败保留原件
def test_upgrade_inventory_backup_verify(tmp_path):
    from thesisfolio import upgrade

    app = tmp_path / "旧版 thesisfolio"; data = app / "data"; research = app / "research"
    (app / "pi-agent/sessions").mkdir(parents=True)
    (app / "pi-agent/sessions/s1.jsonl").write_text('{"id":"sess-1"}\n', encoding="utf-8")
    (app / "pi-agent/settings.json").write_text('{"defaultModel":"deepseek-flash"}', encoding="utf-8")
    (app / "pi-agent/auth.json").write_text('{"deepseek":{"type":"api_key","key":"sk-SECRET-VALUE"}}', encoding="utf-8")
    (data / "bars/d").mkdir(parents=True)
    (data / "bars/d/M0_DCE.parquet").write_bytes(b"PAR1fake")
    (data / "watchlist.json").write_text('[{"code":"M0","name":"豆粕"}]', encoding="utf-8")
    (data / "research.db").write_bytes(b"SQLite format 3\x00fake")
    (research / "raw").mkdir(parents=True)
    (research / "raw/report.md").write_text("周报原件", encoding="utf-8")

    inv = upgrade.inventory(app_root=app, data_dir=data, research_dir=research)
    assert inv["counts"]["sessions"] == 1 and inv["counts"]["parquet"] == 1
    assert inv["counts"]["watchlist"] == 1 and inv["counts"]["snapshots"] == 1
    assert inv["credentials"] == {"auth_present": True, "providers": ["deepseek"]}  # 只记引用不记值
    assert "sk-SECRET-VALUE" not in json.dumps(inv)
    assert "M0" in inv["representative_ids"]["watchlist"]

    backup = tmp_path / "backup"
    m1 = upgrade.backup(app_root=app, data_dir=data, research_dir=research, dest=backup)
    assert (backup / "manifest.json").exists()
    assert "sk-SECRET-VALUE" not in (backup / "manifest.json").read_text(encoding="utf-8")
    m2 = upgrade.backup(app_root=app, data_dir=data, research_dir=research, dest=backup)  # 重跑幂等
    assert m1["files"] == m2["files"]
    check = upgrade.verify(app_root=app, data_dir=data, research_dir=research, backup=backup)
    assert check["ok"] and check["mismatches"] == []
    # 原件被改动后对照能发现
    (data / "watchlist.json").write_text("[]", encoding="utf-8")
    check2 = upgrade.verify(app_root=app, data_dir=data, research_dir=research, backup=backup)
    assert not check2["ok"] and check2["mismatches"]
    # 缺文件不崩、清单如实记缺失
    inv2 = upgrade.inventory(app_root=tmp_path / "不存在", data_dir=tmp_path / "无data",
                             research_dir=tmp_path / "无research")
    assert inv2["counts"]["sessions"] == 0 and inv2["missing"]


def test_upgrade_backup_failure_preserves_originals(tmp_path):
    from thesisfolio import upgrade
    app = tmp_path / "app"; data = app / "data"; research = app / "research"
    data.mkdir(parents=True); research.mkdir(parents=True)
    (data / "watchlist.json").write_text('[{"code":"M0"}]', encoding="utf-8")
    blocker = tmp_path / "blocker"; blocker.write_text("x", encoding="utf-8")
    with pytest.raises(Exception):
        upgrade.backup(app_root=app, data_dir=data, research_dir=research, dest=blocker / "sub")
    assert (data / "watchlist.json").read_text(encoding="utf-8") == '[{"code":"M0"}]'


# 0.5.0-03 无密钥首次使用：自动建最小 pi-agent、不覆盖已有配置；空数据可点击示例不写演示值
def test_ensure_agent_dir_no_key_first_run(tmp_path):
    lw = _load("launch_workbench_v049", "scripts/launch_workbench.py")
    agent = tmp_path / "pi-agent"
    created = lw.ensure_agent_dir(agent, template=ROOT / "pi/settings.template.json")
    assert created == agent and (agent / "settings.json").exists()
    assert not (agent / "auth.json").exists()  # 无密钥不伪造凭据
    (agent / "auth.json").write_text('{"deepseek":{"key":"keep"}}', encoding="utf-8")
    (agent / "settings.json").write_text('{"mine":1}', encoding="utf-8")
    lw.ensure_agent_dir(agent, template=ROOT / "pi/settings.template.json")
    assert json.loads((agent / "settings.json").read_text(encoding="utf-8")) == {"mine": 1}
    assert "keep" in (agent / "auth.json").read_text(encoding="utf-8")


def test_empty_state_clickable_example_and_offline_assets():
    app_js = (ROOT / "workbench/public/app.js").read_text(encoding="utf-8")
    assert 'data-example-search="豆粕"' in app_js  # 空数据可点击示例（只填搜索，不写库）
    index = (ROOT / "workbench/public/index.html").read_text(encoding="utf-8")
    assert not re.search(r'(src|href)="https?://', index)  # 断网可开：无 CDN
    assert "0.4.2-trial" not in (ROOT / "workbench/server.mjs").read_text(encoding="utf-8")
    assert "内部试用" not in (ROOT / "scripts/launch_workbench.py").read_text(encoding="utf-8")


def test_bundle_check_source_mode(tmp_path):
    bc = _load("check_bundle_v049", "scripts/check_bundle.py")
    ok = bc.check_bundle(ROOT, mode="source")
    assert ok["ok"], ok["missing"]
    empty = bc.check_bundle(tmp_path, mode="source")
    assert not empty["ok"] and empty["missing"]
    inst = bc.check_bundle(ROOT, mode="installer")
    # 本机无 Windows 运行时：installer 模式应如实报缺 python/runtime/pi-agent，不冒报
    assert not inst["ok"] and any("runtime" in m or "python" in m for m in inst["missing"])


# 0.5.0-04 离线走通：搜豆粕→看周报→关联图→保存→重开（取数命令不冒报成功）
def test_offline_walkthrough_search_report_chart_save_reopen(tmp_path, monkeypatch):
    monkeypatch.setenv("THESISFOLIO_DATA_DIR", str(tmp_path / "data"))
    monkeypatch.setenv("THESISFOLIO_RESEARCH_DIR", str(tmp_path / "research"))
    wd = _load("workbench_data_v049", "scripts/workbench_data.py")
    seeded = wd.seed_demo(ROOT / "fixtures/v0.4.1")
    assert seeded["ok"] and seeded["bars"]["symbol"] == "M0"
    hits = wd.instruments_payload("豆粕")["instruments"]
    assert any(h.get("symbol") in ("M", "M0") or "豆粕" in str(h.get("name", "")) for h in hits), hits
    ws = wd.build_workspace()
    text = json.dumps(ws, ensure_ascii=False)
    assert "周报" in text  # 看周报（本地资料）
    k = wd.kline_payload("M0", "d", 60)
    assert k["bars"]  # 关联图数据
    q = wd.research_op({"action": "freeze", "question": "从上次查看后发生了什么（豆粕）",
                        "citations": []})
    qid = q.get("id") or (q.get("question") or {}).get("id")
    assert qid, q
    wd.research_op({"action": "save_judgment", "id": qid, "text": "等实到数据再判断"})
    reopened = wd.research_op({"action": "open", "id": qid})  # 重开
    assert "等实到数据再判断" in json.dumps(reopened, ensure_ascii=False)
