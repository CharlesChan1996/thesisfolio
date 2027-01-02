"""复用现有实验和回测（0.6.1-03）：研究记录编排层。

不新建回测引擎：配置仍是已有 TOML（scripts/run_backtest.py 选择），
数据预检复用 dataflow.config_requirements/assess_requirement（ensure 口径），
运行复用调用方注入的现有 runner（thesisfolio.backtest.run_backtest），
记录复用 research.db 的 experiment/run 表。

约束：
- 缺数据（missing/partial/unsupported）先报告缺口与补齐路径并中止，
  不让引擎带缺口跑，更不临时访问未验证网络数据（补齐是显式 ensure 的事）。
- 覆盖待核对（unknown，日历未知）如实记入局限，不声称覆盖完整，沿用
  旧回测“只警告不阻断”的口径。
- 成功、失败、终止（KeyboardInterrupt/SystemExit）都留研究记录；
  输入、数据指纹、配置/代码版本、结果与局限随记录保留，相同本地输入
  重复运行指纹一致、每次各留一条。
"""
from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import Any, Callable

from . import dataflow

LIMITATIONS = [
    "回测只读本地数据湖，不临时访问未验证网络数据；补齐需显式运行 ensure",
    "覆盖待核对（交易日历未知）时中间缺口无法证明完整，结果需结合缺口清单看",
    "历史回测不代表未来收益；手续费/滑点/换月口径以配置为准",
]


def _file_hash(path: str | Path | None) -> str:
    if not path:
        return ""
    p = Path(path)
    if not p.is_file():
        return ""
    return hashlib.sha256(p.read_bytes()).hexdigest()[:16]


def _strategy_hash(strategy: str) -> str:
    """策略代码版本：module:Class -> 模块文件哈希；找不到留空不猜。"""
    module = str(strategy or "").split(":", 1)[0].strip()
    if not module:
        return ""
    rel = Path(*module.split(".")).with_suffix(".py")
    for base in (Path.cwd(), Path(__file__).resolve().parent.parent):
        found = _file_hash(base / rel)
        if found:
            return found
    return ""


def experiment_spec(cfg: Any, *, goal: str = "", question_id: str = "",
                    command: str = "") -> dict:
    return {
        "config": str(getattr(cfg, "source_file", "") or ""),
        "config_hash": _file_hash(getattr(cfg, "source_file", None)),
        "name": getattr(cfg, "name", ""),
        "strategy": getattr(cfg, "strategy", ""),
        "strategy_hash": _strategy_hash(getattr(cfg, "strategy", "")),
        "interval": getattr(cfg, "interval", ""),
        "vt_symbols": list(getattr(cfg, "vt_symbols", []) or []),
        "start": str(getattr(cfg, "start", "") or ""),
        "end": str(getattr(cfg, "end", "") or ""),
        "setting": getattr(cfg, "setting", {}) or {},
        "commission": getattr(cfg, "commission", ""),
        "data_source": getattr(cfg, "data_source", ""),
        "goal": goal or "",
        "question_id": question_id or "",
        "command": command or "",
        "network": "none",
        "limitations": list(LIMITATIONS),
    }


def precheck(cfg: Any, entries: list[dict]) -> dict:
    """按 ensure 口径评估配置所需数据；返回缺口/警告/清单/指纹。"""
    if getattr(cfg, "data_source", "db") != "db":
        return {"ok": False, "gaps": [{
                    "vt_symbol": "", "status": "unsupported",
                    "reasons": [f"data.source={cfg.data_source} 无法用本地数据湖"
                                "预检，请自行准备数据"]}],
                "warnings": [], "manifest": {}, "fingerprint": ""}
    reqs = dataflow.config_requirements(cfg, entries)
    gaps, warnings = [], []
    for req in reqs:
        assessed = dataflow.assess_requirement(req, entries)
        item = {"vt_symbol": req["vt_symbol"], "interval": req["interval"],
                "status": assessed["status"],
                "reasons": list(assessed.get("reasons") or [])}
        if assessed["status"] == "unknown":
            warnings.append(item)
        elif assessed["status"] != "ok":
            gaps.append(item)
    manifest = dataflow.dataset_manifest(cfg, entries)
    # manifest 补版本/摘要：相同输入指纹一致，数据更新后指纹变化
    for vt_symbol, item in manifest.items():
        symbol, _, exchange = vt_symbol.rpartition(".")
        entry = dataflow.find_entry(entries, symbol, exchange, cfg.interval)
        if entry:
            item["version"] = entry.get("version")
            item["digest"] = entry.get("digest") or ""
    fingerprint = hashlib.sha256(json.dumps(
        manifest, sort_keys=True, ensure_ascii=False, default=str,
    ).encode("utf-8")).hexdigest()[:16] if manifest else ""
    return {"ok": not gaps, "gaps": gaps, "warnings": warnings,
            "manifest": manifest, "fingerprint": fingerprint}


def remedy_for(cfg: Any) -> str:
    source = str(getattr(cfg, "source_file", "") or "<config.toml>")
    return (f"补齐路径：先运行 python scripts/data_import.py ensure "
            f"--config {source} 补齐缺失数据（显式取数、走统一校验），"
            "再重新运行回测；回测本身不临时访问未验证网络数据。")


def run_experiment(store, cfg: Any, *, runner: Callable[[Any], Any],
                   entries: list[dict], goal: str = "",
                   thesis_id: str | None = None, question_id: str = "",
                   command: str = "") -> dict:
    """预检 -> 记录 -> 运行现有回测 -> 回填结果；失败/终止也留记录。

    返回 research.db experiment 记录（dict）。缺数据返回
    status=aborted_missing_data 且不调用 runner；runner 抛
    KeyboardInterrupt/SystemExit 时记 aborted_terminated 后原样抛出。
    """
    check = precheck(cfg, entries)
    spec = experiment_spec(cfg, goal=goal, question_id=question_id,
                           command=command)
    spec["coverage_warnings"] = check["warnings"]
    exp = store.create_experiment(
        getattr(cfg, "name", "") or "backtest",
        thesis_id=thesis_id, goal=goal or None, spec=spec,
        status="pending", command=command or None,
        config_path=str(getattr(cfg, "source_file", "") or "") or None,
        data_manifest=check["manifest"] or None,
        data_fingerprint=check["fingerprint"] or None)
    if question_id:
        store.add_link("question", question_id, "run", exp["id"], "experiment")
        store.conn.commit()
    if not check["ok"]:
        return store.update_experiment(exp["id"], status="aborted_missing_data",
                                       result={
            "gaps": check["gaps"], "warnings": check["warnings"],
            "remedy": remedy_for(cfg),
            "note": "缺数据中止：未运行回测引擎，未访问网络取数",
        })
    try:
        res = runner(cfg)
    except (KeyboardInterrupt, SystemExit) as exc:
        store.update_experiment(exp["id"], status="aborted_terminated",
                                result={"error": f"{type(exc).__name__}: {exc}",
                                        "note": "运行被终止，记录保留"})
        raise
    except Exception as exc:  # noqa: BLE001 - 失败也要留研究记录
        return store.update_experiment(exp["id"], status="failed", result={
            "error": f"{type(exc).__name__}: {exc}",
            "warnings": check["warnings"],
        })
    stats = getattr(res, "statistics", None)
    if stats is None and isinstance(res, dict):
        stats = res.get("statistics") or res
    result = dict(stats or {})
    result.setdefault("coverage_warnings", check["warnings"])
    output_dir = getattr(res, "output_dir", None)
    if output_dir:
        result["artifact_path"] = str(output_dir)
        meta_path = Path(output_dir) / "run_meta.json"
        if meta_path.is_file():
            try:
                meta = json.loads(meta_path.read_text(encoding="utf-8"))
                # 引擎实际使用的数据指纹优先，与预检指纹并存可对照
                result["engine_data_fingerprint"] = meta.get("data_fingerprint")
            except Exception:
                pass
    return store.update_experiment(
        exp["id"], status="completed", result=result,
        artifact_path=str(output_dir) if output_dir else None)
