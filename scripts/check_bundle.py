"""v0.4.9-03：核对安装范围内的前端资源、运行时、Pi、技能与第三方声明。

--mode source 查仓库源码齐全性；--mode installer 查 dist-src/安装目录
（含便携 python、runtime/node、pi-agent）。缺什么报什么，不冒报通过；
断网阅读依赖的本地资源（workbench/public 无 CDN）一并核对。
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]

SOURCE_REQUIRED = [
    "VERSION", "CHANGELOG.md", "THIRD_PARTY_NOTICES.md", "LICENSE",
    "config/entry.json", "thesisfolio/entry.py", "thesisfolio/upgrade.py",
    "scripts/launch_default.py", "scripts/launch_workbench.py", "scripts/launch_web.py",
    "scripts/stop_web.py", "scripts/first_run.py", "scripts/workbench_data.py",
    "workbench/server.mjs", "workbench/public/index.html", "workbench/public/app.js",
    "workbench/public/style.css", "pi/thesisfolio/package.json",
    "pi/settings.template.json", "installer/thesisfolio.iss",
    "启动量化工作台.cmd", "启动旧版工作台（回退）.cmd", "停止量化工作台.cmd",
]
INSTALLER_REQUIRED = [
    "VERSION", "THIRD_PARTY_NOTICES.md", "config/entry.json",
    "scripts/launch_default.py", "scripts/launch_workbench.py", "scripts/launch_web.py",
    "workbench/server.mjs", "workbench/public/index.html", "workbench/public/app.js",
    "python/python.exe", "runtime/node/node.exe",
    "runtime/pi-web/node_modules/@earendil-works/pi-coding-agent/dist/index.js",
    "pi-agent/settings.json", "pi-agent/packages/thesisfolio/package.json",
    "启动量化工作台.cmd", "启动旧版工作台（回退）.cmd", "停止量化工作台.cmd",
]


def check_bundle(root: Path, mode: str = "source") -> dict:
    root = Path(root)
    required = SOURCE_REQUIRED if mode == "source" else INSTALLER_REQUIRED
    missing = [rel for rel in required if not (root / rel).exists()]
    index = root / "workbench/public/index.html"
    if index.exists() and re.search(r'(src|href)="https?://',
                                    index.read_text(encoding="utf-8", errors="replace")):
        missing.append("workbench/public/index.html:external-cdn")
    skills = root / ("pi/thesisfolio/skills" if mode == "source"
                     else "pi-agent/packages/thesisfolio/skills")
    if not skills.exists() or not any(skills.iterdir()):
        missing.append(f"{skills.relative_to(root).as_posix()}:empty")
    return {"ok": not missing, "mode": mode, "root": str(root), "missing": missing}


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="核对 thesisfolio 随包内容齐全性")
    ap.add_argument("--root", default=str(ROOT))
    ap.add_argument("--mode", choices=["source", "installer"], default="source")
    args = ap.parse_args(argv)
    result = check_bundle(Path(args.root), mode=args.mode)
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0 if result["ok"] else 1


if __name__ == "__main__":
    sys.exit(main())
