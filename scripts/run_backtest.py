"""运行回测

用法：
  python scripts/run_backtest.py configs/examples/sma_daily.toml  # 最小可运行示例
  python scripts/run_backtest.py turtle_v51_realistic             # legacy 配置（需自带历史数据）
  python scripts/run_backtest.py turtle_v50_latest --chart        # 弹出资金曲线
  python scripts/run_backtest.py turtle_v50_latest --set entry_window=30 exit_window=10 --tag e30

  # 多个配置并行跑（每个配置一个进程，进程数按内存自动决定，也可 --jobs 指定）
  python scripts/run_backtest.py --all                           # configs/examples + backtests 顶层可运行配置

结果：results/<配置名>/<时间戳>/ 以及 results/summary.csv（每次一行，便于横向比较）
"""
import argparse
import ast
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from quantstudio.config import BACKTEST_CONFIG_DIR, ensure_vt_setting, load_backtest_config  # noqa: E402

os.chdir(ROOT)
ensure_vt_setting()

from quantstudio.backtest import run_backtest, run_batch  # noqa: E402

EXAMPLES_DIR = ROOT / "configs" / "examples"


def parse_set(items):
    out = {}
    for it in items or []:
        k, _, v = it.partition("=")
        try:
            out[k] = ast.literal_eval(v)
        except Exception:
            out[k] = v
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("configs", nargs="*", help="配置名（含 legacy）或 toml 路径，可多个")
    ap.add_argument("--all", action="store_true", help="跑可运行示例配置（configs/examples + configs/backtests 顶层）")
    ap.add_argument("--set", nargs="*", help="临时覆盖策略参数 key=value")
    ap.add_argument("--tag", default="", help="结果目录后缀")
    ap.add_argument("--chart", action="store_true", help="显示资金曲线图（仅单个配置）")
    ap.add_argument("--jobs", type=int, default=0, help="并行进程数，0=自动")
    ap.add_argument("--no-save", action="store_true")
    args = ap.parse_args()

    if args.all:
        paths = sorted([*EXAMPLES_DIR.glob("*.toml"), *BACKTEST_CONFIG_DIR.glob("*.toml")])
        names = [str(p) for p in paths]
    else:
        names = args.configs
    if not names:
        ap.error("请给出配置名或 toml 路径，或用 --all")
    override = parse_set(args.set)
    cfgs = [load_backtest_config(n) for n in names]

    if len(cfgs) == 1:
        cfg = cfgs[0]
        print(f"配置：{cfg.name} — {cfg.description}")
        res = run_backtest(cfg, setting_override=override, save=not args.no_save, tag=args.tag)
        if args.chart:
            res.engine.show_chart()
    else:
        run_batch(cfgs, override=override, tag=args.tag, jobs=args.jobs)


if __name__ == "__main__":  # Windows 多进程必须有这一行
    main()
