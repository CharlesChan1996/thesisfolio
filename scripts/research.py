"""研究信息分类与索引 CLI（v0.2.0）。

用法：
  python scripts/research.py init
  python scripts/research.py ingest --kind news --title "..." --content-file news.txt --url ...
  python scripts/research.py classify [--id OB-0001]
  python scripts/research.py event_show --id EV-0001
  python scripts/research.py event_update --id EV-0001 --status confirmed --reason "..."
  python scripts/research.py thesis_create --title "..." --symbol JM --topic 焦煤 --direction long \
      --confidence 65 --falsify-if "收盘跌破 3000" --next-review-at 2026-12-31
  python scripts/research.py thesis_revise --id TH-0001 --confidence 75 --reason "..."
  python scripts/research.py thesis_list [--status active] [--symbol JM] [--topic 焦煤]
  python scripts/research.py thesis_show --id TH-0001
  python scripts/research.py evidence_add --thesis TH-0001 --stance oppose --title "..." --url ...
  python scripts/research.py prediction_add --thesis TH-0001 --symbol JM --direction long --expiry 2026-12-31
  python scripts/research.py search "焦煤" [--kind thesis] [--symbol JM]
  python scripts/research.py record --kind thesis --payload '{"title":"...","falsify_if":"..."}'
  python scripts/research.py query "焦煤" [--kind thesis] [--brief]
  python scripts/research.py context --question "焦煤现在还能做多吗" [--symbol JM] [--topic 焦煤]
  python scripts/research.py ingest-session --session-id S1 --summary-file summary.md --candidates-json c.json --yes
  python scripts/research.py due [--now 2026-12-31]
  python scripts/research.py export [--thesis TH-0001]
  python scripts/research.py backup --out data/research-backup.db

默认数据库：THESISFOLIO_DATA_DIR/research.db；研究目录：THESISFOLIO_RESEARCH_DIR 或 ROOT/research。
所有输出为 JSON（UTF-8）。
"""
from __future__ import annotations

import argparse
import csv
import json
import sys
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from thesisfolio import paths  # noqa: E402
from thesisfolio.research_store import (  # noqa: E402
    DIRECTIONS, EVENT_STATUSES, OBSERVATION_KINDS, STANCES, THESIS_STATUSES, ResearchStore, now_iso,
)


def _out(obj: Any) -> None:
    print(json.dumps(obj, ensure_ascii=False, indent=2, default=str))


def _store(args) -> ResearchStore:
    db = Path(args.db) if getattr(args, "db", None) else paths.research_db()
    rdir = Path(args.research_dir) if getattr(args, "research_dir", None) else paths.research_root()
    return ResearchStore(db, rdir)


def _read_text(value: str | None, file_value: str | None) -> str:
    if file_value:
        return Path(file_value).read_text(encoding="utf-8")
    return value or ""


def _import_path(store: ResearchStore, path: str, kind: str = "auto") -> list[dict]:
    """批量导入用户自己的 Markdown/TXT 笔记或 CSV 到研究库。"""
    p = Path(path)
    if not p.exists():
        raise FileNotFoundError(path)
    files = sorted([p] if p.is_file() else [f for f in p.rglob("*") if f.is_file() and f.suffix.lower() in (".md", ".txt", ".csv")])
    results = []
    for f in files:
        if f.suffix.lower() == ".csv":
            with f.open("r", encoding="utf-8-sig", newline="") as fh:
                for row in csv.DictReader(fh):
                    title = (row.get("title") or row.get("标题") or "").strip()
                    content = row.get("content") or row.get("内容") or row.get("body") or ""
                    if not title and not content:
                        continue
                    k = (row.get("kind") or row.get("分类") or kind or "auto").strip()
                    results.append(store.ingest_observation(
                        title=title, content=content, kind=k,
                        source=(row.get("source") or f.name).strip(),
                        url=(row.get("url") or "").strip() or None,
                        published_at=(row.get("published_at") or "").strip() or None,
                        occurred_at=(row.get("occurred_at") or "").strip() or None,
                        event_title=(row.get("event_title") or "").strip() or None))
        else:
            text = f.read_text(encoding="utf-8")
            results.append(store.ingest_observation(
                title=f.stem, content=text, kind=kind, source=f.name))
    return results


def _json_arg(value: str | None, default: Any = None) -> Any:
    if value is None or value == "":
        return default
    try:
        return json.loads(value)
    except json.JSONDecodeError as e:
        raise ValueError(f"不是合法 JSON：{e}")


def build_parser() -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser(description="thesisfolio 研究信息分类与索引 CLI")
    ap.add_argument("--db", default=None, help="research.db 路径（默认数据根目录/research.db）")
    ap.add_argument("--research-dir", default=None, help="研究目录（默认 ROOT/research）")
    sub = ap.add_subparsers(dest="cmd", required=True)

    sub.add_parser("init", help="初始化研究数据库")

    p = sub.add_parser("ingest", help="录入一条 observation（新闻/公告/宏观/天气/持仓/产业/笔记），可归类到 event")
    p.add_argument("--kind", default="auto", choices=("auto",) + OBSERVATION_KINDS)
    p.add_argument("--title", default="")
    p.add_argument("--content", default="")
    p.add_argument("--content-file", default=None)
    p.add_argument("--source", default=None)
    p.add_argument("--url", default=None)
    p.add_argument("--occurred-at", default=None)
    p.add_argument("--published-at", default=None)
    p.add_argument("--first-seen-at", default=None)
    p.add_argument("--tradable-at", default=None)
    p.add_argument("--event-id", default=None)
    p.add_argument("--event-title", default=None, help="归入/创建事件（同事件转载共用标题或相似标题）")
    p.add_argument("--event-status", default="reported", choices=EVENT_STATUSES)
    p.add_argument("--meta", default="{}", help="额外 metadata JSON")
    p.add_argument("--file", default=None, help="从本地文件读取内容（此时 --kind 默认 note）")
    p.add_argument("--json", action="store_true")

    p = sub.add_parser("import", help="批量导入本地 Markdown/TXT/CSV 笔记到指定分类")
    p.add_argument("--path", required=True, help="文件或目录")
    p.add_argument("--kind", default="auto", choices=("auto",) + OBSERVATION_KINDS)

    p = sub.add_parser("classify", help="自动/手动归类 observation")
    p.add_argument("--id", default=None)
    p.add_argument("--kind", default=None, choices=OBSERVATION_KINDS)

    p = sub.add_parser("event_show", help="查看 event（含 observations 与历史）或列出事件")
    p.add_argument("--id", default=None)
    p.add_argument("--list", action="store_true")

    p = sub.add_parser("event_update", help="追加 event 状态/摘要版本")
    p.add_argument("--id", required=True)
    p.add_argument("--status", required=True, choices=EVENT_STATUSES)
    p.add_argument("--summary", default=None)
    p.add_argument("--reason", default=None)
    p.add_argument("--source-observation", default=None)

    p = sub.add_parser("thesis_create", help="创建观点/假设（版本 1）")
    p.add_argument("--title", required=True)
    p.add_argument("--falsify-if", required=True)
    p.add_argument("--symbol", default=None)
    p.add_argument("--topic", default=None)
    p.add_argument("--direction", default=None, choices=DIRECTIONS)
    p.add_argument("--confidence", type=float, default=None)
    p.add_argument("--horizon", default=None)
    p.add_argument("--reverse-if", default=None)
    p.add_argument("--next-review-at", default=None)
    p.add_argument("--question", default=None)
    p.add_argument("--parent-id", default=None)

    p = sub.add_parser("thesis_revise", help="修订观点（追加新版本，不覆盖旧版本）")
    p.add_argument("--id", required=True)
    p.add_argument("--reason", required=True)
    p.add_argument("--title", default=None)
    p.add_argument("--symbol", default=None)
    p.add_argument("--topic", default=None)
    p.add_argument("--direction", default=None, choices=DIRECTIONS)
    p.add_argument("--confidence", type=float, default=None)
    p.add_argument("--horizon", default=None)
    p.add_argument("--falsify-if", default=None)
    p.add_argument("--reverse-if", default=None)
    p.add_argument("--next-review-at", default=None)
    p.add_argument("--status", default=None, choices=THESIS_STATUSES)
    p.add_argument("--question", default=None)
    p.add_argument("--parent-id", default=None)

    p = sub.add_parser("thesis_list", help="列出观点")
    p.add_argument("--status", default=None, choices=THESIS_STATUSES)
    p.add_argument("--symbol", default=None)
    p.add_argument("--topic", default=None)

    p = sub.add_parser("thesis_show", help="查看观点及版本/证据/预测/实验/决策")
    p.add_argument("--id", required=True)

    p = sub.add_parser("thesis_children", help="列出子观点/研究分支")
    p.add_argument("--parent-id", required=True)

    p = sub.add_parser("thesis_link", help="设置/解除父观点（走版本化修订）")
    p.add_argument("--id", required=True)
    p.add_argument("--parent-id", default=None)
    p.add_argument("--reason", default="link parent")

    p = sub.add_parser("link_add", help="添加自由 typed link（thesis/event/evidence/topic/asset/run）")
    p.add_argument("--from-type", required=True)
    p.add_argument("--from-id", required=True)
    p.add_argument("--to-type", required=True)
    p.add_argument("--to-id", required=True)
    p.add_argument("--relation", required=True)
    p.add_argument("--note", default=None)

    p = sub.add_parser("link_list", help="查询 link")
    p.add_argument("--from-type", default=None)
    p.add_argument("--from-id", default=None)
    p.add_argument("--to-type", default=None)
    p.add_argument("--to-id", default=None)

    p = sub.add_parser("evidence_add", help="添加证据（支持/反证/替代解释），可保存原文快照")
    p.add_argument("--thesis", default=None)
    p.add_argument("--event-id", default=None)
    p.add_argument("--stance", required=True, choices=STANCES)
    p.add_argument("--title", required=True)
    p.add_argument("--url", default=None)
    p.add_argument("--excerpt", default=None)
    p.add_argument("--content", default=None)
    p.add_argument("--content-file", default=None)
    p.add_argument("--raw-path", default=None)
    p.add_argument("--published-at", default=None)

    p = sub.add_parser("prediction_add", help="添加可结算预测（thesis 可选）")
    p.add_argument("--thesis", default=None)
    p.add_argument("--symbol", required=True)
    p.add_argument("--direction", required=True, choices=DIRECTIONS)
    p.add_argument("--expiry", required=True)
    p.add_argument("--target-low", type=float, default=None)
    p.add_argument("--target-high", type=float, default=None)
    p.add_argument("--baseline-price", type=float, default=None)
    p.add_argument("--baseline-at", default=None)
    p.add_argument("--interval", default="d")
    p.add_argument("--settlement-rule", default=None)

    p = sub.add_parser("prediction_list", help="列出预测及 outcome")
    p.add_argument("--status", default=None)
    p.add_argument("--thesis", default=None)

    p = sub.add_parser("experiment_create", help="记录一次研究实验/run（模型自主字段）")
    p.add_argument("--name", required=True)
    p.add_argument("--thesis", default=None)
    p.add_argument("--goal", default=None)
    p.add_argument("--variant", default=None)
    p.add_argument("--spec", default=None, help="自由 JSON（模型自行决定内容）")
    p.add_argument("--status", default="pending")
    p.add_argument("--command", default=None)
    p.add_argument("--config-path", default=None)
    p.add_argument("--data-manifest", default=None, help="数据 manifest JSON（可选）")
    p.add_argument("--data-fingerprint", default=None)
    p.add_argument("--result", default=None, help="结果 JSON（可选）")
    p.add_argument("--artifact-path", default=None)

    p = sub.add_parser("experiment_update", help="更新实验状态/结果/产物")
    p.add_argument("--id", required=True)
    p.add_argument("--name", default=None)
    p.add_argument("--goal", default=None)
    p.add_argument("--variant", default=None)
    p.add_argument("--spec", default=None)
    p.add_argument("--status", default=None)
    p.add_argument("--command", default=None)
    p.add_argument("--config-path", default=None)
    p.add_argument("--data-manifest", default=None)
    p.add_argument("--data-fingerprint", default=None)
    p.add_argument("--result", default=None)
    p.add_argument("--artifact-path", default=None)

    p = sub.add_parser("experiment_list", help="列出研究实验")
    p.add_argument("--thesis", default=None)
    p.add_argument("--status", default=None)

    p = sub.add_parser("experiment_show", help="查看研究实验")
    p.add_argument("--id", required=True)

    p = sub.add_parser("experiment_compare", help="并排比较多个实验")
    p.add_argument("ids", nargs="+")

    p = sub.add_parser("experiment_stats", help="可选统计辅助（样本量/t 值/luck-bar 参考）")
    p.add_argument("--id", required=True)

    p = sub.add_parser("decision_add", help="记录一个决策/判断（自由 role/stage/actor）")
    p.add_argument("--thesis", default=None)
    p.add_argument("--opportunity", default=None)
    p.add_argument("--role", default=None)
    p.add_argument("--stage", default=None)
    p.add_argument("--actor", default=None)
    p.add_argument("--choice", default=None)
    p.add_argument("--reason", default=None)
    p.add_argument("--decided-at", default=None)

    p = sub.add_parser("decision_list", help="列出决策记录")
    p.add_argument("--thesis", default=None)
    p.add_argument("--opportunity", default=None)

    p = sub.add_parser("opportunity_add", help="记录可选的机会/观察对象")
    p.add_argument("--title", required=True)
    p.add_argument("--symbol", default=None)
    p.add_argument("--thesis", default=None)
    p.add_argument("--status", default="open")
    p.add_argument("--note", default=None)
    p.add_argument("--meta", default=None)

    p = sub.add_parser("opportunity_update", help="更新 opportunity 状态/备注")
    p.add_argument("--id", required=True)
    p.add_argument("--title", default=None)
    p.add_argument("--symbol", default=None)
    p.add_argument("--status", default=None)
    p.add_argument("--note", default=None)
    p.add_argument("--meta", default=None)

    p = sub.add_parser("opportunity_list", help="列出 opportunity")
    p.add_argument("--status", default=None)

    p = sub.add_parser("stats", help="原始统计：命中率、样本量、按标的/主题/信心分组")

    p = sub.add_parser("record", help="通用写入原语：record(kind, payload)")
    p.add_argument("--kind", required=True, help="observation/event/event_update/thesis/thesis_revise/evidence/prediction/decision/run/experiment/experiment_update/outcome/opportunity/link/monitor")
    p.add_argument("--payload", default=None, help="JSON 对象字符串")
    p.add_argument("--payload-file", default=None, help="JSON 文件路径")

    p = sub.add_parser("query", help="通用检索原语：query(text, filters) / --brief 等价 context")
    p.add_argument("text", nargs="?", default="")
    p.add_argument("--kind", action="append", help="可重复：observation/event/thesis/evidence/run/decision/opportunity")
    p.add_argument("--symbol", default=None)
    p.add_argument("--topic", default=None)
    p.add_argument("--status", default=None)
    p.add_argument("--start", default=None)
    p.add_argument("--end", default=None)
    p.add_argument("--limit", type=int, default=50)
    p.add_argument("--brief", action="store_true", help="返回 Research Brief（等价 context）")

    p = sub.add_parser("search", help="按关键词/分类/标的/主题检索")
    p.add_argument("query", nargs="?", default="")
    p.add_argument("--kind", action="append", choices=("observation", "event", "thesis", "evidence"),
                   help="可重复指定分类")
    p.add_argument("--symbol", default=None)
    p.add_argument("--topic", default=None)
    p.add_argument("--limit", type=int, default=50)

    p = sub.add_parser("context", help="Context Builder：按问题/标的/主题检索旧观点、事件、证据")
    p.add_argument("--question", default="")
    p.add_argument("--symbol", default=None)
    p.add_argument("--topic", default=None)
    p.add_argument("--limit", type=int, default=20)

    p = sub.add_parser("ingest-session", help="会话沉淀：保存会话摘要；确认后应用候选变更")
    p.add_argument("--session-id", required=True)
    p.add_argument("--summary", default="")
    p.add_argument("--summary-file", default=None)
    p.add_argument("--ref-path", default=None, help="原始 pi session 引用路径")
    p.add_argument("--candidates-json", default=None, help="候选变更 JSON 文件（list 或 {action:[...]}）")
    p.add_argument("--yes", action="store_true", help="确认写入候选变更")

    p = sub.add_parser("due", help="列出到期复查的 thesis / 到期预测")
    p.add_argument("--now", default=None)

    p = sub.add_parser("export", help="单向导出观点 Markdown 到 research/exports/")
    p.add_argument("--thesis", default=None)

    p = sub.add_parser("backup", help="备份 research.db")
    p.add_argument("--out", required=True)
    return ap


def main(argv: list[str] | None = None) -> int:
    ap = build_parser()
    args = ap.parse_args(argv)
    try:
        store = _store(args)
    except Exception as e:
        _out({"ok": False, "error": f"{type(e).__name__}: {e}"})
        return 1
    try:
        cmd = args.cmd
        if cmd == "init":
            _out({"ok": True, "db": str(store.db_path), "research_dir": str(store.research_dir),
                  "schema_version": store.schema_version()})
        elif cmd == "ingest":
            meta = {}
            if getattr(args, "meta", None):
                try:
                    meta = json.loads(args.meta)
                except json.JSONDecodeError as e:
                    raise ValueError(f"--meta 不是合法 JSON：{e}")
            if args.file:
                p = Path(args.file)
                content = p.read_text(encoding="utf-8")
                title = args.title or p.stem
                kind = args.kind if args.kind != "auto" else "note"
            else:
                content = _read_text(args.content, args.content_file)
                title = args.title
                kind = args.kind
            res = store.ingest_observation(
                title=title, content=content, kind=kind, source=args.source, url=args.url,
                occurred_at=args.occurred_at, published_at=args.published_at,
                first_seen_at=args.first_seen_at, tradable_at=args.tradable_at, metadata=meta,
                event_id=args.event_id, event_title=args.event_title, event_status=args.event_status)
            _out({"ok": True, **res})
        elif cmd == "import":
            res = _import_path(store, args.path, args.kind)
            _out({"ok": True, "count": len(res), "results": res})
        elif cmd == "classify":
            _out({"ok": True, **store.classify(args.id, args.kind)})
        elif cmd == "event_show":
            if args.list:
                _out({"ok": True, "events": store.list_events()})
            else:
                if not args.id:
                    raise ValueError("event_show 需要 --id 或 --list")
                ev = store.get_event(args.id)
                if not ev:
                    raise ValueError(f"event 不存在：{args.id}")
                _out({"ok": True, "event": ev})
        elif cmd == "event_update":
            ev = store.update_event(args.id, args.status, summary=args.summary, reason=args.reason,
                                    source_observation_id=args.source_observation)
            _out({"ok": True, "event": store.get_event(ev["id"])})
        elif cmd == "thesis_create":
            t = store.create_thesis(
                args.title, falsify_if=args.falsify_if, symbol=args.symbol, topic=args.topic,
                direction=args.direction, confidence=args.confidence, horizon=args.horizon,
                reverse_if=args.reverse_if, next_review_at=args.next_review_at,
                question=args.question, parent_id=args.parent_id)
            _out({"ok": True, "thesis": t})
        elif cmd == "thesis_revise":
            changes = {k: v for k, v in vars(args).items()
                       if k not in ("cmd", "db", "research_dir", "id", "reason") and v is not None}
            t = store.revise_thesis(args.id, reason=args.reason, **changes)
            _out({"ok": True, "thesis": t})
        elif cmd == "thesis_list":
            _out({"ok": True, "theses": store.list_theses(status=args.status, symbol=args.symbol, topic=args.topic)})
        elif cmd == "thesis_show":
            t = store.get_thesis(args.id)
            if not t:
                raise ValueError(f"thesis 不存在：{args.id}")
            _out({"ok": True, "thesis": t})
        elif cmd == "thesis_children":
            _out({"ok": True, "theses": store.thesis_children(args.parent_id)})
        elif cmd == "thesis_link":
            t = store.link_thesis(args.id, args.parent_id, reason=args.reason)
            _out({"ok": True, "thesis": t})
        elif cmd == "link_add":
            store.add_link(args.from_type, args.from_id, args.to_type, args.to_id,
                           args.relation, note=args.note)
            store.conn.commit()
            _out({"ok": True, "link": {"from_type": args.from_type, "from_id": args.from_id,
                                       "to_type": args.to_type, "to_id": args.to_id,
                                       "relation": args.relation, "note": args.note}})
        elif cmd == "link_list":
            _out({"ok": True, "links": store.list_links(args.from_type, args.from_id, args.to_type, args.to_id)})
        elif cmd == "evidence_add":
            content = _read_text(args.content, args.content_file) or None
            ev = store.add_evidence(
                args.thesis, args.stance, args.title, url=args.url, excerpt=args.excerpt,
                content=content, raw_path=args.raw_path, event_id=args.event_id,
                published_at=args.published_at)
            _out({"ok": True, "evidence": ev})
        elif cmd == "prediction_add":
            pred = store.add_prediction(
                args.thesis, symbol=args.symbol, direction=args.direction, expiry=args.expiry,
                target_low=args.target_low, target_high=args.target_high,
                baseline_price=args.baseline_price, baseline_at=args.baseline_at,
                interval=args.interval, settlement_rule=args.settlement_rule)
            _out({"ok": True, "prediction": pred})
        elif cmd == "prediction_list":
            _out({"ok": True, "predictions": store.list_predictions(status=args.status, thesis_id=args.thesis)})
        elif cmd == "experiment_create":
            exp = store.create_experiment(
                args.name, thesis_id=args.thesis, goal=args.goal, variant=args.variant,
                spec=_json_arg(args.spec, {}), status=args.status, command=args.command,
                config_path=args.config_path, data_manifest=_json_arg(args.data_manifest),
                data_fingerprint=args.data_fingerprint, result=_json_arg(args.result),
                artifact_path=args.artifact_path)
            _out({"ok": True, "experiment": exp})
        elif cmd == "experiment_update":
            changes = {}
            for arg_name, key in [
                ("name", "name"), ("goal", "goal"), ("variant", "variant"), ("status", "status"),
                ("command", "command"), ("config_path", "config_path"), ("artifact_path", "artifact_path"),
                ("data_fingerprint", "data_fingerprint"),
            ]:
                val = getattr(args, arg_name, None)
                if val is not None:
                    changes[key] = val
            if args.spec is not None:
                changes["spec"] = _json_arg(args.spec)
            if args.result is not None:
                changes["result"] = _json_arg(args.result)
            if args.data_manifest is not None:
                changes["data_manifest"] = _json_arg(args.data_manifest)
            exp = store.update_experiment(args.id, **changes)
            _out({"ok": True, "experiment": exp})
        elif cmd == "experiment_list":
            _out({"ok": True, "experiments": store.list_experiments(thesis_id=args.thesis, status=args.status)})
        elif cmd == "experiment_show":
            exp = store.get_experiment(args.id)
            if not exp:
                raise ValueError(f"experiment 不存在：{args.id}")
            _out({"ok": True, "experiment": exp})
        elif cmd == "experiment_compare":
            _out({"ok": True, "experiments": store.compare_experiments(args.ids)})
        elif cmd == "experiment_stats":
            _out({"ok": True, **store.experiment_stats(args.id)})
        elif cmd == "decision_add":
            dec = store.add_decision(
                choice=args.choice, thesis_id=args.thesis, opportunity_id=args.opportunity,
                role=args.role, stage=args.stage, actor=args.actor, reason=args.reason,
                decided_at=args.decided_at)
            _out({"ok": True, "decision": dec})
        elif cmd == "decision_list":
            _out({"ok": True, "decisions": store.list_decisions(thesis_id=args.thesis, opportunity_id=args.opportunity)})
        elif cmd == "opportunity_add":
            opp = store.add_opportunity(
                args.title, symbol=args.symbol, thesis_id=args.thesis, status=args.status,
                note=args.note, meta=_json_arg(args.meta))
            _out({"ok": True, "opportunity": opp})
        elif cmd == "opportunity_update":
            changes = {k: getattr(args, k) for k in ("title", "symbol", "status", "note") if getattr(args, k, None) is not None}
            if args.meta is not None:
                changes["meta"] = _json_arg(args.meta)
            _out({"ok": True, "opportunity": store.update_opportunity(args.id, **changes)})
        elif cmd == "opportunity_list":
            _out({"ok": True, "opportunities": store.list_opportunities(status=args.status)})
        elif cmd == "stats":
            _out({"ok": True, "stats": store.stats()})
        elif cmd == "record":
            payload = None
            if args.payload_file:
                payload = json.loads(Path(args.payload_file).read_text(encoding="utf-8-sig"))
            elif args.payload is not None:
                payload = _json_arg(args.payload)
            if payload is None:
                raise ValueError("record 需要 --payload 或 --payload-file")
            res = store.record(args.kind, payload)
            _out({"ok": True, "kind": args.kind, "result": res})
        elif cmd == "query":
            res = store.query(args.text, kinds=args.kind, symbol=args.symbol, topic=args.topic,
                              status=args.status, start=args.start, end=args.end, limit=args.limit,
                              brief=args.brief)
            _out({"ok": True, **res})
        elif cmd == "search":
            _out({"ok": True, "results": store.search(
                args.query, kinds=args.kind, symbol=args.symbol, topic=args.topic, limit=args.limit)})
        elif cmd == "context":
            _out({"ok": True, **store.build_context(
                args.question, symbol=args.symbol, topic=args.topic, limit=args.limit)})
        elif cmd == "ingest-session":
            summary = _read_text(args.summary, args.summary_file)
            candidates = None
            if args.candidates_json:
                candidates = json.loads(Path(args.candidates_json).read_text(encoding="utf-8-sig"))
            res = store.ingest_session(
                args.session_id, summary, ref_path=args.ref_path, candidates=candidates, confirm=args.yes)
            _out({"ok": True, **res})
        elif cmd == "due":
            _out({"ok": True, **store.due(args.now)})
        elif cmd == "export":
            paths_out = store.export_markdown(args.thesis)
            _out({"ok": True, "files": paths_out})
        elif cmd == "backup":
            _out({"ok": True, "path": store.backup(args.out)})
        else:
            ap.print_help()
            return 1
        return 0
    except Exception as e:
        _out({"ok": False, "error": f"{type(e).__name__}: {e}"})
        return 1
    finally:
        store.close()


if __name__ == "__main__":
    sys.exit(main())
