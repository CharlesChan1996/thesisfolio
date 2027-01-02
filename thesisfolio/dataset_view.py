"""数据目录视图与来源运行状态（0.4.4-02..06）。

- 02 六列目录：名称/来源/覆盖/频率/最近更新/状态；上游可提供范围与本地已有
  范围分开，最新观测与最后成功获取分开；已获取与更新失败可同时成立。
- 03 按类型样本：行情趋势+样本、新闻标题/发布方/时间、指标观测期/数值/
  单位/修订，最多五条；无样本/无权限/无连接器各有说明与一项主操作。
- 04 模型渐进读取：先摘要（名称/用途/覆盖/权限），再按 ID/中文名/别名取
  字段、样例、区间，附定义版本、资料版本、原文定位与时间。不整份注入、
  不按供应商注册工具（入口在 quant_api datasets/dataset 两条命令）。
- 05 验证/切换/修复：样本对照通过才标可用；运行结果（最近成功/失败原因/
  已引用样本快照）记在 sources/_runtime.json，不写回定义；同口径已验证备选
  切换并记录实际渠道；字段/单位/频率漂移停写该批次。
- 06 可修订指标复用 research.db 的 observation（kind=indicator）：按指标/
  对象/观测期/发布时间/版本读取，同观测期预估/修订/实到并存，保留原始
  单位与转换依据。行情仍走 Parquet、文本仍走 observation/evidence，不扩表。
"""
from __future__ import annotations

import json
import os
import tempfile
from dataclasses import replace
from pathlib import Path
from typing import Any, Callable, Iterable, Mapping

from . import dataset_catalog as dc
from .dataset_catalog import DatasetDefinition

REVISIONS = ("estimate", "revised", "actual")
REVISION_LABELS = {"estimate": "预估", "revised": "修订预估", "actual": "实到"}
ACTION_LABELS = {"trial": "试取", "fetch": "获取", "update": "更新",
                 "retry": "重试", "restore": "恢复", "manual": "手动导入"}


class DriftError(ValueError):
    """字段/单位/频率漂移：该批次停止写入。"""


# ---------------- 运行结果（与定义分开） ----------------

def runtime_path(root: Path | None = None) -> Path:
    return dc.sources_dir(root) / "_runtime.json"


def load_runtime(root: Path | None = None) -> dict[str, dict]:
    path = runtime_path(root)
    if not path.exists():
        return {}
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except Exception:
        return {}


def _save_runtime(root: Path | None, runtime: dict) -> None:
    path = runtime_path(root)
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(prefix="._runtime.", suffix=".tmp", dir=path.parent)
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as fh:
            json.dump(runtime, fh, ensure_ascii=False, indent=1)
        os.replace(tmp, path)
    except Exception:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise


def record_fetch_result(root, dataset_id: str, *, ok: bool, at: str,
                        channel: str = "", reason: str = "",
                        sample: Any = None, data_version: Any = None) -> dict:
    runtime = load_runtime(root)
    entry = dict(runtime.get(dataset_id) or {})
    if ok:
        entry["last_success_at"] = at
        if channel:
            entry["actual_channel"] = channel
        if sample is not None:
            entry["pinned_sample"] = sample
        if data_version is not None:
            entry["data_version"] = data_version
    else:
        entry["last_failure"] = {"at": at, "reason": reason or "未知失败",
                                 "channel": channel}
    runtime[dataset_id] = entry
    _save_runtime(root, runtime)
    return entry


# ---------------- 02 六列目录 ----------------

def _local_for(defn: DatasetDefinition, local: Iterable[Mapping]) -> dict | None:
    loc = defn.locator
    sym = str(loc.get("symbol") or "").upper()
    if not sym:
        return None
    for e in local:
        if str(e.get("symbol") or "").upper() != sym:
            continue
        if loc.get("exchange") and str(e.get("exchange") or "").upper() != str(loc["exchange"]).upper():
            continue
        if loc.get("interval") and str(e.get("interval") or "") != str(loc["interval"]):
            continue
        return dict(e)
    return None


def _primary_action(defn: DatasetDefinition, acquired: bool, update_failed: bool) -> str:
    if defn.status == "disabled":
        return "restore"
    if update_failed:
        return "retry"
    if defn.status == "candidate":
        return "trial"
    return "update" if acquired else "fetch"


def build_rows(definitions, local_datasets=(), runtime=None, mine_ids=()) -> list[dict]:
    runtime = runtime or {}
    mine = set(mine_ids)
    rows: list[dict] = []
    for defn in definitions:
        local = _local_for(defn, local_datasets)
        rt = runtime.get(defn.id) or {}
        acquired = local is not None or bool(rt.get("last_success_at"))
        failure = rt.get("last_failure") or {}
        # 已获取后又失败：更新失败与已获取同时成立，旧数据仍可打开
        update_failed = bool(failure) and (
            not rt.get("last_success_at")
            or str(failure.get("at") or "") > str(rt.get("last_success_at") or ""))
        if defn.status == "disabled":
            status = "已停用"
        elif defn.status == "candidate":
            status = "候选（未验证）"
        elif acquired and update_failed:
            status = "已获取 · 更新失败"
        elif acquired:
            status = "已获取"
        else:
            status = "可用（未获取）"
        coverage_local = ""
        latest_observation = ""
        source = ""
        if local:
            start, end = str(local.get("start") or "")[:10], str(local.get("end") or "")[:10]
            coverage_local = f"{start} ~ {end}" if start and end else ""
            latest_observation = end
            source = str(local.get("source") or "")
        if not source:
            source = str(rt.get("actual_channel") or defn.category
                         or defn.locator.get("endpoint") or defn.read_method)
        last_success = str(rt.get("last_success_at")
                           or (local or {}).get("fetched_at") or "")
        code = str(defn.locator.get("symbol") or defn.locator.get("endpoint") or "")
        action = _primary_action(defn, acquired, update_failed and acquired)
        rows.append({
            "id": defn.id, "kind": "definition", "type": defn.type,
            "name": defn.name, "source": source,
            "coverage": coverage_local or defn.upstream_coverage or "—",
            "coverage_local": coverage_local,
            "coverage_upstream": defn.upstream_coverage,
            "frequency": defn.frequency or "—",
            "latest": latest_observation or last_success or "—",
            "latest_observation": latest_observation,
            "last_success_at": last_success,
            "last_failure": failure or None,
            "status": status, "definition_status": defn.status,
            "definition_version": defn.version,
            "data_version": (local or {}).get("version", rt.get("data_version")),
            "verified": defn.status == "verified",
            "acquired": acquired, "mine": defn.id in mine,
            "update_failed": bool(update_failed and acquired),
            "aliases": list(defn.aliases), "code": code,
            "description": defn.description, "unit": defn.unit,
            "permission": defn.license, "read_method": defn.read_method,
            "primary_action": action,
            "primary_action_label": ACTION_LABELS[action],
            "search_text": " ".join([defn.name, defn.id, code, source,
                                     defn.category, *defn.aliases]).lower(),
            "ref": {"kind": "dataset", "id": defn.id},
        })
    return rows


def filter_rows(rows, query: str = "", filter_name: str = "all") -> list[dict]:
    q = str(query or "").strip().lower()
    out = []
    for r in rows:
        if filter_name == "acquired" and not r.get("acquired"):
            continue
        if filter_name == "mine" and not r.get("mine"):
            continue
        if q and q not in str(r.get("search_text") or
                              f"{r.get('name','')} {r.get('source','')}").lower():
            continue
        out.append(r)
    return out


# ---------------- 03 按类型样本 ----------------

def typed_sample(defn: DatasetDefinition, *, bars=(), news_items=(),
                 indicator_rows=(), permission_ok: bool = True,
                 connector_available: bool = True,
                 acquired: bool = False, update_failed: bool = False) -> dict:
    acquired = acquired or bool(bars or news_items or indicator_rows)
    action = _primary_action(defn, acquired, update_failed)
    base = {"type": defn.type, "rows": [], "trend": [],
            "primary_action": action, "primary_action_label": ACTION_LABELS[action]}
    if not permission_ok:
        return {**base, "state": "no_permission",
                "message": "当前账号无此来源的访问权限；取得授权后再试取，本地已有数据不受影响。"}
    if not connector_available:
        return {**base, "state": "no_connector", "primary_action": "manual",
                "primary_action_label": ACTION_LABELS["manual"],
                "message": "没有可用的连接器读取此来源；可先手动导入文件，定义保留待接入。"}
    if defn.type == "market":
        rows = [dict(b) for b in list(bars)[-5:]]
        trend = [b.get("close") for b in bars if b.get("close") is not None][-30:]
        if not rows:
            return {**base, "state": "no_sample",
                    "message": "本地暂无该行情样本；试取/获取后在此看趋势与最近五条。"}
        return {**base, "state": "ok", "rows": rows, "trend": trend, "message": ""}
    if defn.type in ("news", "subscription"):
        rows = [{"title": i.get("title", ""), "publisher": i.get("publisher") or i.get("source", ""),
                 "published_at": i.get("published_at", "")} for i in list(news_items)[:5]]
        if not rows:
            return {**base, "state": "no_sample",
                    "message": "本地暂无该来源的新闻样本；候选来源未经试取不标已验证。"}
        return {**base, "state": "ok", "rows": rows, "message": ""}
    # indicator / calendar
    rows = [dict(r) for r in list(indicator_rows)[:5]]
    if not rows:
        return {**base, "state": "no_sample",
                "message": "本地暂无该指标样本；获取后按观测期、数值、单位与修订展示。"}
    return {**base, "state": "ok", "rows": rows, "message": ""}


# ---------------- 04 模型渐进读取 ----------------

def resolve_ref(definitions, ref: str) -> DatasetDefinition:
    q = str(ref or "").strip()
    if not q:
        raise LookupError("数据集引用为空")
    for key in ("id", "name"):
        hits = [d for d in definitions if getattr(d, key) == q]
        if len(hits) == 1:
            return hits[0]
        if len(hits) > 1:
            raise LookupError(f"引用 {q!r} 对应多个数据集：{[d.id for d in hits]}")
    hits = [d for d in definitions
            if q in d.aliases or q == str(d.locator.get("symbol") or "")]
    if len(hits) == 1:
        return hits[0]
    if len(hits) > 1:
        raise LookupError(f"引用 {q!r} 对应多个数据集：{[d.id for d in hits]}")
    raise LookupError(f"未找到数据集：{q}")


def catalog_summary(definitions, local_datasets=(), runtime=None,
                    query: str = "", limit: int = 20) -> list[dict]:
    """渐进读取第一层：只给名称/用途/覆盖/权限，不带定位与样本。"""
    rows = filter_rows(build_rows(definitions, local_datasets, runtime), query)
    return [{"id": r["id"], "name": r["name"], "purpose": r["description"],
             "type": r["type"],
             "coverage": r["coverage_local"] or r["coverage_upstream"] or "未知",
             "permission": r["permission"] or "未标注",
             "status": r["status"], "verified": r["verified"]}
            for r in rows[:max(1, int(limit))]]


def dataset_detail(definitions, ref: str, local_datasets=(), runtime=None, *,
                   bars=(), news_items=(), indicator_rows=(),
                   start: str = "", end: str = "") -> dict:
    defn = resolve_ref(definitions, ref)
    row = build_rows([defn], local_datasets, runtime)[0]
    sample = typed_sample(defn, bars=bars, news_items=news_items,
                          indicator_rows=indicator_rows,
                          acquired=row["acquired"],
                          update_failed=row["update_failed"])
    pool = list(bars) or list(news_items) or list(indicator_rows)
    def _when(r):
        return str(r.get("date") or r.get("published_at") or r.get("period") or "")[:10]
    range_rows = [dict(r) for r in pool
                  if (not start or _when(r) >= start) and (not end or _when(r) <= end)]
    fields = sorted({k for r in pool for k in r})
    if not fields and isinstance(defn.sample, list) and defn.sample \
            and isinstance(defn.sample[0], Mapping):
        fields = sorted(defn.sample[0])
    return {
        "id": defn.id, "name": defn.name, "type": defn.type,
        "purpose": defn.description, "fields": fields,
        "sample": sample, "range_rows": range_rows,
        "coverage_local": row["coverage_local"],
        "coverage_upstream": row["coverage_upstream"],
        "definition_version": defn.version,
        "data_version": row["data_version"],
        "locator": dict(defn.locator),  # 原文定位
        "latest_observation": row["latest_observation"],
        "last_success_at": row["last_success_at"],
        "last_failure": row["last_failure"],
        "status": row["status"], "verified": row["verified"],
        "unit": defn.unit, "frequency": defn.frequency,
        "permission": defn.license, "aliases": list(defn.aliases),
    }


# ---------------- 05 验证、切换与修复 ----------------

def _normalize_sample(rows) -> list:
    out = []
    for r in rows or []:
        if isinstance(r, Mapping):
            out.append({k: r[k] for k in sorted(r)})
        else:
            out.append(r)
    return out


def verify_source(root, defn: DatasetDefinition, *, actual, expected,
                  at: str) -> dict:
    """样本对照通过才标可用；失败记原因与复查入口，状态不变。"""
    if _normalize_sample(actual) != _normalize_sample(expected) or not actual:
        reason = "样本对照不一致" if actual else "试取无样本"
        record_fetch_result(root, defn.id, ok=False, at=at, reason=reason)
        return {"verified": False, "reason": reason,
                "recheck": f"dataset {defn.id}"}
    verified = replace(defn, status="verified")
    dc.save_definition(verified, root=root)
    saved = dc.load_definition(defn.id, root=root)
    record_fetch_result(root, defn.id, ok=True, at=at,
                        channel=defn.id, sample=_normalize_sample(actual))
    runtime = load_runtime(root)
    runtime[defn.id]["verified_at"] = at
    _save_runtime(root, runtime)
    return {"verified": True, "definition_version": saved.version,
            "verified_at": at}


def set_definition_status(root, dataset_id: str, status: str) -> DatasetDefinition:
    """编辑/停用/恢复只动定义版本；已引用样本快照在运行结果里不变。"""
    defn = dc.load_definition(dataset_id, root=root)
    dc.save_definition(replace(defn, status=status), root=root)
    return dc.load_definition(dataset_id, root=root)


def check_drift(defn: DatasetDefinition, batch: Mapping,
                expected_fields=()) -> list[str]:
    drift = []
    if expected_fields and batch.get("fields") is not None \
            and list(batch["fields"]) != list(expected_fields):
        drift.append(f"字段漂移：期望 {list(expected_fields)}，实际 {list(batch['fields'])}")
    if defn.unit and batch.get("unit") and str(batch["unit"]) != defn.unit:
        drift.append(f"单位漂移：定义 {defn.unit}，批次 {batch['unit']}")
    if defn.frequency and batch.get("frequency") \
            and str(batch["frequency"]) != defn.frequency:
        drift.append(f"频率漂移：定义 {defn.frequency}，批次 {batch['frequency']}")
    return drift


def guard_batch(defn: DatasetDefinition, batch: Mapping, expected_fields=()) -> None:
    drift = check_drift(defn, batch, expected_fields)
    if drift:
        raise DriftError("；".join(drift) + "（该批次停止写入）")


def find_alternatives(defn: DatasetDefinition, definitions) -> list[DatasetDefinition]:
    """同口径备选：同类型/单位/频率/分类，且已验证、未停用、非自身。"""
    return [d for d in definitions
            if d.id != defn.id and d.status == "verified"
            and d.type == defn.type and d.unit == defn.unit
            and d.frequency == defn.frequency and d.category == defn.category]


def fetch_with_fallback(root, defn: DatasetDefinition, definitions,
                        fetch: Callable[[DatasetDefinition], Any], *,
                        at: str) -> dict:
    """通道失败优先尝试已验证同口径备选，明确实际命中的渠道。"""
    errors = []
    for candidate in [defn, *find_alternatives(defn, definitions)]:
        try:
            rows = fetch(candidate)
        except Exception as exc:  # 通道失败记原因，继续备选
            errors.append(f"{candidate.id}: {exc}")
            record_fetch_result(root, candidate.id, ok=False, at=at,
                                channel=candidate.id, reason=str(exc))
            continue
        record_fetch_result(root, candidate.id, ok=True, at=at,
                            channel=candidate.id)
        return {"rows": rows, "channel": candidate.id,
                "requested": defn.id, "errors": errors}
    raise RuntimeError("全部通道失败：" + "；".join(errors))


# ---------------- 06 可修订指标（复用 observation） ----------------

def record_indicator(store, *, indicator: str, subject: str, period: str,
                     value: float, unit: str, published_at: str,
                     revision: str, source: str, url: str = "",
                     convert_to: str = "", convert_factor: float | None = None,
                     conversion_basis: str = "", first_seen_at: str = "") -> dict:
    if revision not in REVISIONS:
        raise ValueError(f"修订类型须为 {REVISIONS}，实际 {revision!r}")
    if not indicator.strip() or not period.strip():
        raise ValueError("指标与观测期必填；库存与到港量等不同指标不得共用")
    existing = query_indicator(store, indicator, subject=subject, period=period)
    version = max([r["version"] for r in existing], default=0) + 1
    shown_value, shown_unit = value, unit
    if convert_to and convert_factor is not None:
        shown_value = round(value * convert_factor, 10)
        shown_unit = convert_to
        if not conversion_basis:
            raise ValueError("单位转换必须保留转换依据")
    meta = {"indicator": indicator, "subject": subject, "period": period,
            "value": shown_value, "unit": shown_unit,
            "original_value": value, "original_unit": unit,
            "conversion_basis": conversion_basis, "revision": revision,
            "version": version}
    rec = store.record("observation", {
        "kind": "indicator",
        "title": f"{indicator}（{subject}）{period} {REVISION_LABELS[revision]}",
        "content": f"{indicator} {subject} 观测期 {period}："
                   f"{shown_value} {shown_unit}（{REVISION_LABELS[revision]}，"
                   f"原始 {value} {unit}）",
        "source": source, "url": url, "published_at": published_at,
        "first_seen_at": first_seen_at or published_at, "metadata": meta})
    obs = rec.get("observation") or rec
    return {"id": obs.get("id"), **meta, "published_at": published_at,
            "source": source}


def query_indicator(store, indicator: str, *, subject: str = "",
                    period: str = "", published_before: str = "",
                    version: int | None = None, as_of: str = "") -> list[dict]:
    # 0.5.0-03 统一截止：as_of 同时要求已公开且本机已收到。
    rows = store.conn.execute(
        "SELECT * FROM observation WHERE kind='indicator' "
        "ORDER BY published_at, created_at").fetchall()
    out = []
    for r in rows:
        meta = json.loads(r["metadata_json"] or "{}")
        if meta.get("indicator") != indicator:
            continue
        if subject and meta.get("subject") != subject:
            continue
        if period and meta.get("period") != period:
            continue
        if published_before and str(r["published_at"] or "") > published_before:
            continue
        if as_of and (str(r["published_at"] or "9999") > as_of
                      or str(r["first_seen_at"] or "9999") > as_of):
            continue
        if version is not None and meta.get("version") != version:
            continue
        out.append({**meta, "id": r["id"], "source": r["source"],
                    "published_at": r["published_at"], "url": r["url"]})
    return out
