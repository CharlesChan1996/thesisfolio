"""v0.4.1 工作台：本地资料接口、前端契约与 Pi SDK 验收（unittest，可被 pytest 收集）。"""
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


def _node_exe() -> str | None:
    bundled = ROOT / "runtime" / "node" / ("node.exe" if os.name == "nt" else "bin/node")
    if bundled.exists():
        return str(bundled)
    return shutil.which("node")


class WorkbenchV041Tests(unittest.TestCase):
    def test_seed_demo_and_materials_readonly(self):
        with tempfile.TemporaryDirectory(prefix="thesis-wb-test-") as td:
            tmp = Path(td)
            env = os.environ.copy()
            env.update({
                "THESISFOLIO_DATA_DIR": str(tmp / "data"),
                "THESISFOLIO_RESEARCH_DIR": str(tmp / "research"),
                "PYTHONUTF8": "1", "PYTHONIOENCODING": "utf-8",
            })
            seeded = _run_json(["seed-demo"], env)
            self.assertTrue(seeded.get("ok"))
            self.assertEqual(seeded["bars"]["count"], 5)
            self.assertEqual(seeded["bars"]["adj"], "")
            mats = _run_json(["materials"], env)
            obs = next(x for x in mats["items"] if x["type"] == "observation")
            self.assertEqual(obs["source"], "国家粮油信息中心 / 港口周报")
            self.assertEqual(obs["published_at"], "2026-12-18T15:20:00+08:00")
            self.assertEqual(obs["first_seen_at"], "2026-12-18T15:20:08+08:00")
            self.assertIn("172 万吨", obs["content"])
            self.assertTrue(obs["simulated"])
            self.assertEqual(mats["watchlist"][0]["code"], "M0")
            self.assertEqual(mats["watchlist"][0]["close"], 2864)
            self.assertEqual(mats["dataset_count"], 1)

    def test_empty_materials_is_readonly(self):
        with tempfile.TemporaryDirectory(prefix="thesis-wb-empty-") as td:
            tmp = Path(td)
            env = os.environ.copy()
            env.update({
                "THESISFOLIO_DATA_DIR": str(tmp / "data"),
                "THESISFOLIO_RESEARCH_DIR": str(tmp / "research"),
                "PYTHONUTF8": "1", "PYTHONIOENCODING": "utf-8",
            })
            mats = _run_json(["materials"], env)
            self.assertEqual(mats["items"], [])
            self.assertEqual(mats["datasets"], [])
            self.assertFalse((tmp / "data" / "research.db").exists(), "materials 命令不应创建研究库")

    def test_frontend_and_host_security_contract(self):
        html = (ROOT / "workbench" / "public" / "index.html").read_text(encoding="utf-8")
        js = (ROOT / "workbench" / "public" / "app.js").read_text(encoding="utf-8")
        css = (ROOT / "workbench" / "public" / "style.css").read_text(encoding="utf-8")
        server = (ROOT / "workbench" / "server.mjs").read_text(encoding="utf-8")
        self.assertIn("__THESISFOLIO_TOKEN__", html)
        self.assertIn('id="prompt"', html)
        self.assertTrue(all(t in html for t in ("数据", "新闻", "行情", "研究")))
        self.assertIn("EventSource", js)
        self.assertIn("x-thesisfolio-token", js)
        self.assertIn("停止", js)
        self.assertIn("发送失败", js)
        self.assertNotIn("eval(", js)
        self.assertIn(".composer", css)
        self.assertIn("const host = '127.0.0.1'", server)
        self.assertIn("checkRequest", server)
        self.assertIn("bad_origin", server)
        self.assertIn("bad_token", server)
        self.assertTrue((ROOT / "启动量化工作台.cmd").exists())  # v0.4.9 单入口，试用 cmd 已收束
        self.assertTrue((ROOT / "scripts" / "launch_workbench.py").exists())

    def test_node_snapshot_unit_tests(self):
        node = _node_exe()
        if not node:
            self.skipTest("Node 不可用")
        p = subprocess.run([node, "--test", str(ROOT / "workbench" / "tests" / "unit.test.mjs")],
                           cwd=str(ROOT), capture_output=True, text=True, encoding="utf-8", timeout=60)
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)

    def test_acceptance_with_real_pi_sdk_and_mock_model(self):
        node = _node_exe()
        sdk = _sdk_candidates()
        if not node:
            self.skipTest("Node 不可用")
        if not sdk:
            self.skipTest("未找到 Pi SDK（安装包 runtime 或设置 THESISFOLIO_PI_SDK）")
        with tempfile.TemporaryDirectory(prefix="thesis-wb-acc-") as td:
            report = Path(td) / "report.json"
            p = subprocess.run([
                node, str(ROOT / "workbench" / "acceptance.mjs"),
                "--pi-sdk", str(sdk[0]), "--python", sys.executable, "--report", str(report),
            ], cwd=str(ROOT), capture_output=True, text=True, encoding="utf-8", timeout=240)
            self.assertEqual(p.returncode, 0, (p.stdout + "\n" + p.stderr)[-4000:])
            data = json.loads(report.read_text(encoding="utf-8"))
            self.assertTrue(data.get("passed"), data.get("summary"))
            self.assertGreaterEqual(len(data.get("checks", [])), 36)
            names = {c["name"] for c in data["checks"]}
            self.assertIn("Pi SDK 流式回答样例 A 并引用原件时间与出处", names)
            self.assertIn("第二次回答可停止，界面能收到已停止状态", names)
            self.assertIn("关闭工作台再打开可恢复同一会话", names)


if __name__ == "__main__":
    unittest.main()
