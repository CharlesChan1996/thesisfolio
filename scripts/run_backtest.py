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


def _record_experiment(cfg, res, args) -> None:
    """把回测结果作为轻结构 experiment 记录到 research.db（模型可自行补充 spec/解读）。"""
    import json
    from thesisfolio import paths
    from thesisfolio.research_store import ResearchStore
    meta = {}
    if res.output_dir:
        meta_path = Path(res.output_dir) / "run_meta.json"
        if meta_path.exists():
            try:
                meta = json.loads(meta_path.read_text(encoding="utf-8"))
            except Exception:
                meta = {}
    spec = {
        "config": str(cfg.source_file or ""), "name": cfg.name, "interval": cfg.interval,
        "vt_symbols": list(cfg.vt_symbols), "start": str(cfg.start), "end": str(cfg.end),
        "setting": cfg.setting, "commission": cfg.commission, "data_source": cfg.data_source,
    }
    stats = getattr(res, "statistics", {}) or {}
    store = ResearchStore(paths.research_db(), paths.research_root())
    try:
        exp = store.create_experiment(
            cfg.name, thesis_id=args.experiment_thesis, goal=args.experiment_goal,
            spec=spec, status="completed", command=" ".join(sys.argv),
            config_path=str(cfg.source_file or ""),
            data_manifest=meta.get("data_manifest"),
            data_fingerprint=meta.get("data_fingerprint"),
            result=stats, artifact_path=str(res.output_dir) if res.output_dir else None,
        )
        print(f"研究实验已记录：{exp['id']}（research.db run 表，可 experiment_show/list/compare）")
    finally:
        store.close()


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
    precheck_data(cfgs, ensure_data=args.ensure_data)

    if len(cfgs) == 1:
        cfg = cfgs[0]
        print(f"配置：{cfg.name} — {cfg.description}")
        res = run_backtest(cfg, setting_override=override, save=not args.no_save, tag=args.tag)
        if args.record_experiment:
            _record_experiment(cfg, res, args)
        if args.chart:
            res.engine.show_chart()
    else:
        if args.record_experiment:
            print("[提示] --record-experiment 目前只记录单个配置回测；批量回测未记录")
        run_batch(cfgs, override=override, tag=args.tag, jobs=args.jobs)


if __name__ == "__main__":  # Windows 多进程必须有这一行
    main()
