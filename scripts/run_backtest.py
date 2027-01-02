"""运行回测

用法：
  python scripts/run_backtest.py configs/examples/sma_daily.toml  # 最小可运行示例
  python scripts/run_backtest.py turtle_v51_realistic             # legacy 配置（需自带历史数据）
  python scripts/run_backtest.py turtle_v50_latest --chart        # 弹出资金曲线
  python scripts/run_backtest.py turtle_v50_latest --set entry_window=30 exit_window=10 --tag e30

  # 多个配置并行跑（每个配置一个进程，进程数按内存自动决定，也可 --jobs 指定）
  python scripts/run_backtest.py --all                           # configs/examples + backtests 顶层可运行配置
  python scripts/run_backtest.py configs/examples/sma_1m.toml --ensure-data  # 缺数据自动补齐
  python scripts/run_backtest.py configs/examples/sma_1m.toml --record-experiment [--experiment-thesis TH-0001]  # 记录到研究库 run 表

结果：results/<配置名>/<时间戳>/ 以及 results/summary.csv（每次一行，便于横向比较）
"""
import argparse
import ast
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from thesisfolio.config import BACKTEST_CONFIG_DIR, ensure_vt_setting, load_backtest_config  # noqa: E402

os.chdir(ROOT)
ensure_vt_setting()

from thesisfolio import dataflow, datalake  # noqa: E402
from thesisfolio.backtest import run_backtest, run_batch  # noqa: E402

EXAMPLES_DIR = ROOT / "configs" / "examples"


def precheck_data(cfgs, ensure_data: bool = False) -> None:
    """启动前检查配置所需数据覆盖；缺数据默认报错，ensure_data=True 时自动补齐。"""
    failed = False
    for cfg in cfgs:
        if cfg.data_source != "db":
            if ensure_data:
                print(f"[失败] {cfg.name}: data.source={cfg.data_source} 无法通过 AKShare 自动补齐，请自行准备数据")
                failed = True
            continue
        entries = datalake.load_overview()
        reqs = dataflow.config_requirements(cfg, entries)
        assessed = [(req, dataflow.assess_requirement(req, entries)) for req in reqs]
        # 覆盖待核对（日历未知）只警告不阻断旧回测，但不声称覆盖完整
        for req, st in assessed:
            if st["status"] == "unknown":
                print(f"[覆盖待核对] {req['vt_symbol']} {req['interval']}："
                      f"{'; '.join(st['reasons'])}")
        issues = [(req, st) for req, st in assessed
                  if st["status"] not in ("ok", "unknown")]
        if not issues:
            continue
        if ensure_data:
            from scripts.data_import import ensure_config
            print(f"[补齐] 配置 {cfg.name} 数据未覆盖，开始检查/下载 ...")
            results = ensure_config(cfg.source_file, update=False, log=print)
            if any(not r.get("ok") for r in results):
                failed = True
                continue
            entries = datalake.load_overview()
            issues = [(req, st) for req in reqs
                      for st in [dataflow.assess_requirement(req, entries)]
                      if st["status"] not in ("ok", "unknown")]
        if issues:
            print(f"[缺数据] 配置 {cfg.name}：")
            for req, st in issues:
                print(f"  - {req['vt_symbol']} {req['interval']}: {st['status']} — {'; '.join(st['reasons'])}")
            print(f"  补齐命令: python scripts/data_import.py ensure --config {cfg.source_file}")
            print(f"  或直接:   python scripts/run_backtest.py {cfg.source_file} --ensure-data")
            failed = True
    if failed:
        raise SystemExit(2)


def parse_set(items):
    out = {}
    for it in items or []:
        k, _, v = it.partition("=")
        try:
            out[k] = ast.literal_eval(v)
        except Exception:
            out[k] = v
    return out


def _run_recorded(cfg, override, args) -> int:
    """0.6.1-03：复用现有回测并把成功/失败/终止/缺数据都留研究记录。

    缺数据中止（aborted_missing_data）不运行引擎、不临时联网取数；
    --ensure-data 是显式补齐，先 ensure 再预检。结果打印到终端，
    研究对话可经 experiment_show/list/compare 找回同一条记录。
    """
    from thesisfolio import paths
    from thesisfolio.backtest_run import run_experiment
    from thesisfolio.research_store import ResearchStore
    if args.ensure_data:
        # 显式补齐（统一取数入口校验），不是引擎临时访问未验证网络
        precheck_data([cfg], ensure_data=True)
    entries = datalake.load_overview()

    def runner(c):
        return run_backtest(c, setting_override=override,
                            save=not args.no_save, tag=args.tag)

    store = ResearchStore(paths.research_db(), paths.research_root())
    try:
        exp = run_experiment(
            store, cfg, runner=runner, entries=entries,
            goal=args.experiment_goal or "",
            thesis_id=args.experiment_thesis,
            question_id=args.experiment_question or "",
            command=" ".join(sys.argv))
    finally:
        store.close()
    print(f"研究实验已记录：{exp['id']} status={exp['status']} "
          f"data_fingerprint={exp.get('data_fingerprint') or ''}"
          "（research.db run 表，可 experiment_show/list/compare）")
    if exp["status"] == "aborted_missing_data":
        result = exp.get("result") or {}
        for gap in result.get("gaps") or []:
            print(f"  [缺数据] {gap.get('vt_symbol')} {gap.get('interval')}: "
                  f"{gap.get('status')} — {'; '.join(gap.get('reasons') or [])}")
        print(f"  {result.get('remedy') or ''}")
        return 2
    if exp["status"] == "failed":
        print(f"[失败] {(exp.get('result') or {}).get('error') or '回测失败'}")
        return 1
    return 0


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("configs", nargs="*", help="配置名（含 legacy）或 toml 路径，可多个")
    ap.add_argument("--all", action="store_true", help="跑可运行示例配置（configs/examples + configs/backtests 顶层）")
    ap.add_argument("--set", nargs="*", help="临时覆盖策略参数 key=value")
    ap.add_argument("--tag", default="", help="结果目录后缀")
    ap.add_argument("--chart", action="store_true", help="显示资金曲线图（仅单个配置）")
    ap.add_argument("--jobs", type=int, default=0, help="并行进程数，0=自动")
    ap.add_argument("--no-save", action="store_true")
    ap.add_argument("--ensure-data", action="store_true", help="按配置检查并自动补齐缺失数据")
    ap.add_argument("--record-experiment", action="store_true", help="把本次回测记录为 research.db 的 experiment/run（轻结构审计）")
    ap.add_argument("--experiment-thesis", default=None, help="关联的 thesis ID（可选）")
    ap.add_argument("--experiment-goal", default=None, help="本次实验目标/问题（自由文本）")
    ap.add_argument("--experiment-question", default=None,
                    help="关联的研究问题 ID（可选，写入实验 spec 并建 link）")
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

    if len(cfgs) == 1 and args.record_experiment:
        cfg = cfgs[0]
        print(f"配置：{cfg.name} — {cfg.description}")
        code = _run_recorded(cfg, override, args)
        if code:
            raise SystemExit(code)
        return
    precheck_data(cfgs, ensure_data=args.ensure_data)

    if len(cfgs) == 1:
        cfg = cfgs[0]
        print(f"配置：{cfg.name} — {cfg.description}")
        res = run_backtest(cfg, setting_override=override, save=not args.no_save, tag=args.tag)
        if args.chart:
            res.engine.show_chart()
    else:
        if args.record_experiment:
            print("[提示] --record-experiment 目前只记录单个配置回测；批量回测未记录")
        run_batch(cfgs, override=override, tag=args.tag, jobs=args.jobs)


if __name__ == "__main__":  # Windows 多进程必须有这一行
    main()
