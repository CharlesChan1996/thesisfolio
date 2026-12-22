"""交互式回测入口：无参数时列出配置并提示用法；有参数则透传 run_backtest.py。"""
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
BACK = ROOT / "scripts" / "run_backtest.py"


def main():
    args = sys.argv[1:]
    if not args:
        cfgs = sorted(p.stem for p in (ROOT / "configs" / "backtests").glob("*.toml"))
        print("可用回测配置（推荐 turtle_v51_realistic）：")
        for c in cfgs:
            print("  -", c)
        print()
        print("用法：运行回测.cmd <配置名> [--set 参数=值 ...] [--jobs N]")
        print("例如：运行回测.cmd turtle_v51_realistic")
        print("例如：运行回测.cmd turtle_v50_latest --set entry_window=30 --tag e30")
        return 0
    return subprocess.call([sys.executable, "-X", "utf8", str(BACK), *args], cwd=str(ROOT))


if __name__ == "__main__":
    sys.exit(main())
