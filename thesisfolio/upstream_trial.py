"""候选上游试取与清单（0.4.10-05）：71 个候选逐条试取、分类、单源停用。

- 试取只回答「能不能拿到样本」：sample_ok（有样本，待样本对照）/
  needs_auth（需授权）/ unavailable（暂不可用）/ pending（未试）/
  disabled（已停用）。试取成功不标已验证——已验证仍走
  dataset_view.verify_source 的样本对照。
- 结果记 sources/_runtime.json 的 trial 字段，不写回定义；一条失效
  不拖垮整批。清单按已验证/需授权/暂不可用/待核对四桶生成。
- 升级上游前先 replay_drift 回放已存样本，字段/时间/量级漂移先报。
真实联网只在用户运行 scripts/upstream_trial.py --trial 时发生；
本模块的 opener/ak_call 均可注入，测试全离线。
"""
from __future__ import annotations

import re
from dataclasses import replace
from pathlib import Path
from typing import Any, Callable, Iterable, Mapping

from . import dataset_catalog as dc
from . import dataset_view as dv
from . import news_feed as nf

BUCKETS = ("verified", "needs_auth", "unavailable", "pending")
_LOGIN_MARKERS = ("请登录", "登录后查看", "sign in to continue",
                  "login required", "需要登录")


def _access(defn) -> str:
    loc = defn.locator or {}
    return str(loc.get("url") or loc.get("endpoint") or "")


def _result(defn, status: str, *, at: str, reason: str = "",
            sample: dict | None = None) -> dict:
    return {"id": defn.id, "name": defn.name, "category": defn.category,
            "read_method": defn.read_method, "access": _access(defn),
            "trial_status": status, "trial_at": at, "reason": reason,
            "sample": sample or {}, "verified": defn.status == "verified"}


def _fetch(opener, url: str) -> tuple[int, str]:
    raw = opener(url)
    if isinstance(raw, tuple):
        status, body = raw
    else:
        status, body = 200, raw
    text = body.decode("utf-8", "replace") if isinstance(body, bytes) \
        else str(body or "")
    return int(status), text


def probe_candidate(defn, *, opener: Callable | None = None,
                    ak_call: Callable | None = None, at: str = "") -> dict:
    """试取一条候选（不写盘）。opener(url)->(status, body)；ak_call(endpoint)->rows。"""
    method = defn.read_method
    if method == "akshare":
        if ak_call is None:
            return _result(defn, "pending", at=at,
                           reason="AKShare 入口未注入调用器，未试取")
        try:
            rows = list(ak_call(str((defn.locator or {}).get("endpoint") or ""))
                        or [])
        except Exception as e:
            return _result(defn, "unavailable", at=at,
                           reason=f"AKShare 调用失败：{e}")
        rows = [r for r in rows if isinstance(r, Mapping)]
        if not rows:
            return _result(defn, "unavailable", at=at, reason="返回为空")
        r = rows[0]
        title = str(r.get("标题") or r.get("title") or
                    next(iter(r.values()), "")).strip()
        published = nf._parse_dt(
            f"{r.get('发布日期', '')}T{r.get('发布时间', '')}".strip("T")
            or r.get("公告时间") or "")
        return _result(defn, "sample_ok", at=at, sample={
            "title": title, "published_at": published,
            "url": str(r.get("公告链接") or (defn.locator or {}).get("url")
                       or ""), "count": len(rows)})
    if method not in ("rss", "web"):
        return _result(defn, "pending", at=at,
                       reason=f"读取方式 {method} 无试取器，未试取")
    if opener is None:
        return _result(defn, "pending", at=at, reason="未注入 opener，未试取")
    url = _access(defn)
    try:
        status, text = _fetch(opener, url)
    except Exception as e:
        return _result(defn, "unavailable", at=at,
                       reason=f"取数失败：{e}"[:200])
    if status in (401, 403):
        return _result(defn, "needs_auth", at=at,
                       reason=f"HTTP {status}，需授权或被拒绝")
    if status >= 400:
        return _result(defn, "unavailable", at=at, reason=f"HTTP {status}")
    low = text.lower()
    if any(m in low for m in _LOGIN_MARKERS) or \
            re.search(r"<title>[^<]*登录", text):
        return _result(defn, "needs_auth", at=at,
                       reason="返回登录页，需授权后读取")
    if method == "rss":
        try:
            items = nf.parse_feed(text, feed_url=url, publisher=defn.name,
                                  fetched_at=at)
        except nf.NewsFetchError as e:
            return _result(defn, "unavailable", at=at, reason=str(e)[:200])
        if not items:
            return _result(defn, "unavailable", at=at, reason="订阅无条目")
        it = items[0]
        return _result(defn, "sample_ok", at=at, sample={
            "title": it["title"], "published_at": it["published_at"],
            "url": it["url"], "count": len(items)})
    m = re.search(r"<title[^>]*>(.*?)</title>", text, re.I | re.S)
    title = nf._strip_html(m.group(1)) if m else ""
    if not title:
        return _result(defn, "unavailable", at=at,
                       reason="网页无标题，疑似空白/脚本页")
    return _result(defn, "sample_ok", at=at, sample={
        "title": title, "published_at": "", "url": url, "count": 1})


def _saved_status(root, dataset_id: str) -> str:
    path = dc.definition_path(dataset_id, root)
    if path.exists():
        try:
            return dc.load_definition(dataset_id, root=root).status
        except Exception:
            return ""
    return ""


def trial_candidates(root, definitions: Iterable, *,
                     opener: Callable | None = None,
                     ak_call: Callable | None = None,
                     at: str = "") -> list[dict]:
    """逐条试取并记录运行结果；停用源跳过，单条失败不影响其他。"""
    out = []
    runtime = dv.load_runtime(root)
    for defn in definitions:
        if defn.status == "disabled" or \
                _saved_status(root, defn.id) == "disabled":
            out.append(_result(defn, "disabled", at=at, reason="已停用"))
            continue
        r = probe_candidate(defn, opener=opener, ak_call=ak_call, at=at)
        entry = dict(runtime.get(defn.id) or {})
        entry["trial"] = {"status": r["trial_status"], "at": at,
                          "reason": r["reason"], "sample": r["sample"],
                          "access": r["access"]}
        runtime[defn.id] = entry
        out.append(r)
    dv._save_runtime(root, runtime)
    return out


def set_candidate_enabled(root, defn, *, enabled: bool):
    """单源停用/恢复：候选先落为定义文件再改状态，恢复回停用前状态。"""
    runtime = dv.load_runtime(root)
    entry = dict(runtime.get(defn.id) or {})
    if enabled:
        prev = str(entry.pop("status_before_disable") or "candidate")
        runtime[defn.id] = entry
        dv._save_runtime(root, runtime)
        return dv.set_definition_status(root, defn.id, prev) \
            if dc.definition_path(defn.id, root).exists() else defn
    current = _saved_status(root, defn.id) or defn.status
    if current != "disabled":
        entry["status_before_disable"] = current
        runtime[defn.id] = entry
        dv._save_runtime(root, runtime)
    dc.save_definition(replace(defn, status="disabled"), root=root)
    return dc.load_definition(defn.id, root=root)


def upstream_inventory(definitions: Iterable, *, root=None) -> dict:
    """四桶清单：已验证/需授权/暂不可用/待核对（sample_ok 待对照归待核对）。"""
    runtime = dv.load_runtime(root)
    rows = []
    counts = {b: 0 for b in BUCKETS}
    for defn in definitions:
        status = _saved_status(root, defn.id) or defn.status
        trial = (runtime.get(defn.id) or {}).get("trial") or {}
        tstatus = str(trial.get("status") or "")
        disabled = status == "disabled"
        if status == "verified":
            bucket, reason = "verified", ""
        elif disabled:
            bucket, reason = "unavailable", "已停用"
        elif tstatus == "needs_auth":
            bucket, reason = "needs_auth", str(trial.get("reason") or "")
        elif tstatus == "unavailable":
            bucket, reason = "unavailable", str(trial.get("reason") or "")
        else:
            bucket = "pending"
            reason = "试取有样本，待样本对照" if tstatus == "sample_ok" \
                else str(trial.get("reason") or "未试取")
        counts[bucket] += 1
        rows.append({"id": defn.id, "name": defn.name,
                     "category": defn.category,
                     "read_method": defn.read_method,
                     "access": _access(defn), "bucket": bucket,
                     "disabled": disabled, "reason": reason,
                     "trial_status": tstatus or "pending",
                     "trial_at": str(trial.get("at") or ""),
                     "sample": trial.get("sample") or {}})
    return {"counts": counts, "rows": rows}


def replay_drift(old: Mapping | None, new: Mapping | None) -> list[str]:
    """升级上游前回放已存样本：字段消失/空结果/量级骤变逐项报漂移。"""
    if not old:
        return ["无已存样本可回放"]
    if not new:
        return ["回放无结果（空响应）"]
    drift = []
    for key in ("title", "published_at"):
        if old.get(key) and not new.get(key):
            drift.append(f"{key} 消失：原 {old[key]!r}，现为空")
        elif old.get(key) and new.get(key) and key == "title" \
                and old[key] != new[key]:
            drift.append(f"title 变化：原 {old[key]!r}，现 {new[key]!r}"
                         "（同一样本回放应一致，新条目请更新样本）")
    oc, nc = old.get("count"), new.get("count")
    if isinstance(oc, (int, float)) and oc:
        if not nc:
            drift.append(f"条数归零：原 {oc}，现 {nc or 0}")
        elif abs(nc - oc) / oc > 0.5:
            drift.append(f"条数量级漂移：原 {oc}，现 {nc}")
    return drift
