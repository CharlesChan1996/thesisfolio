"""v0.4.2 四屏/全局草稿验收：数据接口、前端原型契约与浏览器端到端（unittest，可被 pytest 收集）。"""
from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "scripts" / "workbench_data.py"


def _env(tmp: Path) -> dict[str, str]:
    env = os.environ.copy()
    env.update({
        "THESISFOLIO_DATA_DIR": str(tmp / "data"),
        "THESISFOLIO_RESEARCH_DIR": str(tmp / "research"),
        "PYTHONUTF8": "1", "PYTHONIOENCODING": "utf-8",
    })
    return env


def _run_json(args: list[str], env: dict[str, str]) -> dict:
    p = subprocess.run([sys.executable, "-X", "utf8", str(SCRIPT), *args], cwd=str(ROOT), env=env,
                       capture_output=True, text=True, encoding="utf-8", timeout=120)
    if p.returncode != 0:
        raise AssertionError(f"script failed: {p.stdout}\n{p.stderr}")
    return json.loads(p.stdout)


def _sdk_candidates() -> list[Path]:
    vals = [
        os.environ.get("THESISFOLIO_PI_SDK", ""),
        str(ROOT / "runtime" / "pi-web" / "node_modules" / "@earendil-works" / "pi-coding-agent" / "dist" / "index.js"),
        str(Path.home() / "Documents" / "Pi-Web-windows-x64" / "Pi Web" / "payload" / "app" / "node_modules" / "@earendil-works" / "pi-coding-agent" / "dist" / "index.js"),
    ]
    return [Path(v) for v in vals if v and Path(v).exists()]


def _browser_candidates() -> list[Path]:
    vals = [
        os.environ.get("CHROME_PATH", ""),
        r"C:\Program Files\Google\Chrome\Application\chrome.exe",
        r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
    ]
    return [Path(v) for v in vals if v and Path(v).exists()]


def _node_exe() -> str | None:
    bundled = ROOT / "runtime" / "node" / ("node.exe" if os.name == "nt" else "bin/node")
    if bundled.exists():
        return str(bundled)
    return shutil.which("node")


class WorkbenchV042Tests(unittest.TestCase):
    def test_workspace_and_kline_data(self):
        with tempfile.TemporaryDirectory(prefix="thesis-wb42-data-") as td:
            tmp = Path(td)
            env = _env(tmp)
            seeded = _run_json(["seed-demo"], env)
            self.assertTrue(seeded.get("ok"))
            ws = _run_json(["workspace"], env)
            latest = ws["overview"]["latest_change"]
            self.assertEqual(latest["title"], "本周大豆到港预估下调 8 万吨")
            self.assertTrue(latest["summary"].startswith("据国家粮油信息中心"))
            self.assertNotIn("发布时间：", latest["summary"])
            self.assertNotIn("首次获取：", latest["summary"])
            # 首条变化与重要新闻按原件去重
            self.assertEqual(ws["overview"]["news"], [])
            self.assertEqual(len(ws["catalog"]), 73)  # 0.4.4-02: 本地2 + 71候选
            self.assertFalse(any(r["verified"] for r in ws["catalog"] if r.get("definition_status") == "candidate"))
            self.assertEqual(ws["catalog"][0]["name"], "豆粕主连日线")
            self.assertEqual(ws["catalog"][0]["source"], "本地样例（模拟）")
            self.assertFalse(ws["catalog"][0]["verified"])
            self.assertTrue(ws["catalog"][1]["mine"])
            m0 = next(r for r in ws["market"]["rows"] if r["code"] == "M0")
            self.assertEqual(m0["name"], "豆粕主连")
            self.assertEqual(m0["price"], 2864)
            self.assertEqual(m0["date"], "2026-12-18")
            self.assertEqual(m0["unit"], "元/吨")
            self.assertEqual(m0["exchange_name"], "大连商品交易所")
            self.assertEqual(m0["source_label"], "本地样例（模拟）")
            self.assertEqual(m0["intervals"], ["d"])
            self.assertTrue(m0["simulated"])
            k = _run_json(["kline", "M0", "--interval", "d"], env)
            self.assertEqual(k["count"], 5)
            self.assertEqual(k["bars"][-1]["close"], 2864)
            self.assertEqual(k["available_intervals"], ["d"])
            self.assertEqual(k["adjust"], "")
            self.assertEqual(k["unit"], "元/吨")
            self.assertEqual(k["name"], "豆粕主连")

    def test_v042_frontend_contract(self):
        html = (ROOT / "workbench" / "public" / "index.html").read_text(encoding="utf-8")
        js = (ROOT / "workbench" / "public" / "app.js").read_text(encoding="utf-8")
        css = (ROOT / "workbench" / "public" / "style.css").read_text(encoding="utf-8")
        for tab in ("data", "news", "market", "research"):
            self.assertIn(f'data-tab="{tab}"', html)
            self.assertIn(f'id="screen-{tab}"', html)
        self.assertIn("id=\"prompt\"", html)
        self.assertIn("id=\"ref-chips\"", html)
        self.assertIn("id=\"research-drawer\"", html)
        self.assertIn("dusk-mountains.png", html)
        self.assertTrue((ROOT / "workbench" / "public" / "assets" / "dusk-mountains.png").exists())
        # 原型 token 与离线自包含
        self.assertIn("#A5B0FF", css)
        self.assertIn("#0F1017", css)
        self.assertIn("Alata", css)
        self.assertNotIn("fonts.googleapis.com", html + css + js)
        self.assertNotIn("cdn.tailwindcss.com", html + css + js)
        self.assertNotIn("material-symbols-outlined", html)
        # 四屏联动/草稿/引用保护关键逻辑
        for needle in ("localStorage", "thesisfolio-v042-draft-", "suppressed", "citation-link", "data-open-material",
                       "data-open-symbol", "wheel", "isComposing", "returnFromCitation", "ensureKlineForMarket"):
            self.assertIn(needle, js)
        self.assertIn("style-src 'self' 'unsafe-inline'", (ROOT / "workbench" / "server.mjs").read_text(encoding="utf-8"))

    def test_v042_browser_acceptance(self):
        node = _node_exe()
        sdk = _sdk_candidates()
        browser = _browser_candidates()
        if not node:
            self.skipTest("Node 不可用")
        if not sdk:
            self.skipTest("未找到 Pi SDK")
        if not browser:
            self.skipTest("未找到 Chrome/Edge，跳过浏览器端到端")
        with tempfile.TemporaryDirectory(prefix="thesis-wb42-acc-") as td:
            report = Path(td) / "report.json"
            p = subprocess.run([
                node, str(ROOT / "workbench" / "acceptance_v042.mjs"),
                "--pi-sdk", str(sdk[0]), "--python", sys.executable,
                "--chrome", str(browser[0]), "--report", str(report),
            ], cwd=str(ROOT), capture_output=True, text=True, encoding="utf-8", timeout=300)
            self.assertEqual(p.returncode, 0, (p.stdout + "\n" + p.stderr)[-5000:])
            data = json.loads(report.read_text(encoding="utf-8"))
            self.assertTrue(data.get("passed"), data.get("summary"))
            self.assertGreaterEqual(len(data.get("checks", [])), 41)
            names = {c["name"] for c in data["checks"]}
            for expected in (
                "统一外框：顶部 56px、四 Tab、默认研究页、底部 860px 输入区",
                "新闻页：列表/正文/来源/发布与首次获取/事件时间线",
                "行情页：真实 K 线/成交量/坐标/日期/口径/来源，切换后引用同时更新",
                "新闻引用与图表引用同时保留，写了一半的草稿跨页不丢",
                "从行情页发送后进入研究对话，仅发送一次且同时发送新闻+图表引用",
                "移除一项引用后发送另一问：只发送剩余引用",
                "刷新后 B 问题只恢复 B 草稿，不把 A 草稿带入 B",
            ):
                self.assertIn(expected, names)


if __name__ == "__main__":
    unittest.main()
