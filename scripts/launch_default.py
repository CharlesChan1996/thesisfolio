"""v0.4.9 单入口分发：「启动量化工作台.cmd」经此按 config/entry.json 打开
新工作台（默认）或旧版 pi-web（回退）。回退：--set legacy 后再双击启动；
恢复：--set workbench。切换只改配置，不动用户资料。"""
from __future__ import annotations

import argparse
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from thesisfolio import entry  # noqa: E402

SCRIPTS = {"workbench": "launch_workbench.py", "legacy": "launch_web.py"}


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="thesisfolio 默认入口（新工作台 / 旧版回退）")
    ap.add_argument("--set", choices=entry.CHOICES, default=None,
                    help="设置默认入口后退出（legacy=回退旧版，workbench=恢复新版）")
    ap.add_argument("--dry-run", action="store_true", help="只打印将启动的脚本，不启动")
    args, rest = ap.parse_known_args(argv)
    if args.set:
        entry.set_default(None, args.set)
        print(f"默认入口已设为 {args.set}（{SCRIPTS[args.set]}）；下次双击「启动量化工作台」生效。")
        return 0
    choice = entry.read_default()
    script = ROOT / "scripts" / SCRIPTS[choice]
    if args.dry_run:
        print(f"default={choice} script=scripts/{SCRIPTS[choice]}")
        return 0
    if choice == "legacy":
        print("[回退] 当前默认入口为旧版 pi-web；恢复新版：python scripts/launch_default.py --set workbench")
    return subprocess.call([sys.executable, "-X", "utf8", str(script), *rest], cwd=str(ROOT))


if __name__ == "__main__":
    sys.exit(main())
