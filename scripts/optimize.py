"""参数优化

用法：
  python scripts/optimize.py turtle_v50_latest              # 遗传算法（默认）
  python scripts/optimize.py turtle_v50_latest --method bf  # 穷举
  set BACKTEST_MAX_WORKERS=6 & python scripts/optimize.py turtle_v50_latest

优化范围写在配置文件的 [optimization.parameters] 段。
提示：样本内优化容易过拟合，建议用 start/end 切出训练期，再用另一份配置跑样本外。
"""
import argparse
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from thesisfolio.config import ensure_vt_setting, load_backtest_config  # noqa: E402

os.chdir(ROOT)
ensure_vt_setting()

from thesisfolio.backtest import run_optimization  # noqa: E402


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("config")
    ap.add_argument("--method", choices=["ga", "bf"], default="ga")
    ap.add_argument("--workers", type=int, default=None)
    args = ap.parse_args()
    run_optimization(load_backtest_config(args.config), method=args.method, max_workers=args.workers)


if __name__ == "__main__":  # Windows 多进程必须有这一行
    main()
