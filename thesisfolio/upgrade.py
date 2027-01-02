"""v0.4.9-02 升级清单/备份/对照 + v1.0.0-02 备份、恢复与可移植性。

清点并备份个人来源定义（含旧版本）、自选、SQLite 研究库、Parquet 行情、
受许可原件快照、研究导出与 Pi 会话；可恢复到新的非默认目录并逐文件校验。
凭据只记「存在 + provider 名」，备份不打包明文密钥（auth.json 不复制，
恢复后按 provider 名重绑）；备份失败保留原件并抛错。
一致性：research.db 用 SQLite 在线备份 API 取一致快照，其余文件建议在
暂停采集、关闭工作台后备份（见 docs/maintenance.md）。
"""
from __future__ import annotations

import hashlib
import json
import shutil
import sqlite3
from pathlib import Path

# (类别, 相对根, glob)；根: app / data / research
_CATEGORIES = [
    ("sessions", "app", "pi-agent/sessions/**/*.jsonl"),
    ("parquet", "data", "bars/**/*.parquet"),
    ("source_definitions", "data", "sources/**/*.toml"),
    ("source_snapshots", "data", "sources/_snapshots/**/*"),
    ("snapshots", "research", "raw/**/*"),
    ("exports", "research", "exports/**/*"),
]
_SINGLE = [
    ("settings", "app", "pi-agent/settings.json"),
    ("watchlist_file", "data", "watchlist.json"),
    ("research_db", "data", "research.db"),
    ("overview", "data", "bars/_overview.json"),
    ("source_runtime", "data", "sources/_runtime.json"),
]
# 凭据文件永不进入备份（v1.0.0-02：备份不打包明文密钥，恢复后重绑）
_CREDENTIAL_REL = "app/pi-agent/auth.json"


def _roots(app_root: Path, data_dir: Path, research_dir: Path) -> dict[str, Path]:
    return {"app": Path(app_root), "data": Path(data_dir), "research": Path(research_dir)}


def _files(roots: dict[str, Path]) -> list[tuple[str, str, Path]]:
    """返回 [(类别, 相对标识, 绝对路径)]，只含存在的文件。"""
    out: list[tuple[str, str, Path]] = []
    for cat, root_name, pattern in _CATEGORIES:
        base = roots[root_name]
        if base.exists():
            for p in sorted(base.glob(pattern)):
                if p.is_file():
                    out.append((cat, f"{root_name}/{p.relative_to(base).as_posix()}", p))
    for cat, root_name, rel in _SINGLE:
        p = roots[root_name] / rel
        if p.is_file():
            out.append((cat, f"{root_name}/{rel}", p))
    # auth.json 只在 inventory 记存在与 provider 名，不进备份文件清单
    return out


def _sha256(p: Path) -> str:
    h = hashlib.sha256()
    with p.open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def inventory(*, app_root: Path, data_dir: Path, research_dir: Path) -> dict:
    roots = _roots(app_root, data_dir, research_dir)
    files = _files(roots)
    counts = {"sessions": 0, "parquet": 0, "snapshots": 0, "watchlist": 0,
              "source_definitions": 0, "source_snapshots": 0, "exports": 0}
    for cat, _, _ in files:
        if cat in counts:
            counts[cat] += 1
    missing = [f"{name}:{roots[name]}" for name in roots if not roots[name].exists()]
    for cat, root_name, rel in _SINGLE:
        if not (roots[root_name] / rel).is_file():
            missing.append(f"{cat}:{rel}")
    watchlist_ids: list[str] = []
    wf = roots["data"] / "watchlist.json"
    if wf.is_file():
        try:
            items = json.loads(wf.read_text(encoding="utf-8"))
            watchlist_ids = [str(x.get("code")) for x in items if isinstance(x, dict) and x.get("code")]
            counts["watchlist"] = len(watchlist_ids)
        except Exception:
            missing.append("watchlist:unparsable")
    providers: list[str] = []
    auth = roots["app"] / "pi-agent/auth.json"
    if auth.is_file():
        try:
            data = json.loads(auth.read_text(encoding="utf-8"))
            providers = sorted(data.keys()) if isinstance(data, dict) else []
        except Exception:
            providers = []
    return {
        "roots": {k: str(v) for k, v in roots.items()},
        "counts": counts,
        "credentials": {"auth_present": auth.is_file(), "providers": providers},
        "representative_ids": {
            "watchlist": watchlist_ids[:5],
            "sessions": [rel for cat, rel, _ in files if cat == "sessions"][:5],
            "parquet": [rel for cat, rel, _ in files if cat == "parquet"][:5],
        },
        "missing": missing,
    }


def backup(*, app_root: Path, data_dir: Path, research_dir: Path, dest: Path) -> dict:
    """整份备份旧资料到 dest（保留相对标识）；同哈希文件跳过，可重复运行。"""
    roots = _roots(app_root, data_dir, research_dir)
    dest = Path(dest)
    dest.mkdir(parents=True, exist_ok=True)  # 目标不可写/被文件挡住时在此抛错，原件不动
    entries = []
    for cat, rel, src in _files(roots):
        target = dest / rel
        target.parent.mkdir(parents=True, exist_ok=True)
        if cat == "research_db":
            _sqlite_snapshot(src, target)  # 一致快照，不直接拷正在写入的库文件
        else:
            digest_src = _sha256(src)
            if not (target.is_file() and _sha256(target) == digest_src):
                shutil.copy2(src, target)
        entries.append({"category": cat, "path": rel, "sha256": _sha256(target),
                        "size": target.stat().st_size})
    inv = inventory(app_root=app_root, data_dir=data_dir, research_dir=research_dir)
    manifest = {"inventory": inv, "files": entries,
                "credentials_excluded": True,
                "rebind_providers": inv["credentials"]["providers"],
                "restore_notes": [
                    "凭据未打包：恢复后运行首次运行向导或手动配置同名 provider 的密钥",
                    "定时采集计划在 research.db 内：恢复后在研究页确认已启用计划并重新注册系统计划任务",
                    "无权重取的原件只恢复已备份快照，缺失项在恢复报告中标记，不虚构补齐",
                ]}
    (dest / "manifest.json").write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
    return manifest


def _sqlite_snapshot(src: Path, target: Path) -> None:
    """SQLite 在线备份取一致快照；非 SQLite 文件退回普通复制。"""
    try:
        con = sqlite3.connect(f"file:{src}?mode=ro", uri=True)
        try:
            con.execute("SELECT count(*) FROM sqlite_master").fetchone()
            tmp = target.with_suffix(target.suffix + ".tmp")
            if tmp.exists():
                tmp.unlink()
            dst = sqlite3.connect(tmp)
            try:
                con.backup(dst)
            finally:
                dst.close()
            tmp.replace(target)
            return
        finally:
            con.close()
    except sqlite3.Error:
        shutil.copy2(src, target)


def verify(*, app_root: Path, data_dir: Path, research_dir: Path, backup: Path) -> dict:
    """对照当前资料与备份 manifest，并校验备份文件本身哈希（防篡改/损坏）。

    旧版备份若含凭据条目，按已排除处理并单独报告，不算 mismatch。
    research.db 以快照哈希为准：当前库继续写入后 changed 属预期。
    """
    backup = Path(backup)
    manifest = json.loads((backup / "manifest.json").read_text(encoding="utf-8"))
    roots = _roots(app_root, data_dir, research_dir)
    current = {rel: p for _, rel, p in _files(roots)}
    mismatches, excluded = [], []
    for e in manifest.get("files", []):
        if e["path"] == _CREDENTIAL_REL or e.get("category") == "credentials":
            excluded.append(e["path"]); continue
        bf = backup / e["path"]
        if not bf.is_file():
            mismatches.append(f"backup_missing:{e['path']}")
        elif _sha256(bf) != e["sha256"]:
            mismatches.append(f"backup_changed:{e['path']}")
        p = current.get(e["path"])
        if p is None:
            mismatches.append(f"missing:{e['path']}")
        elif e.get("category") == "research_db":
            pass  # 快照字节与源库可不同、且源库会继续写入，只校验备份本身
        elif _sha256(p) != e["sha256"]:
            mismatches.append(f"changed:{e['path']}")
    return {"ok": not mismatches, "mismatches": mismatches, "excluded": excluded,
            "checked": len(manifest.get("files", []))}


def restore(*, backup: Path, app_root: Path, data_dir: Path, research_dir: Path) -> dict:
    """把备份恢复到（可为非默认的）新目录：先校验备份哈希再复制。

    凭据不恢复（报告需重绑的 provider）；manifest 有而备份缺失的文件
    标记 missing 不虚构；路径穿越条目拒绝。目标已有同名文件会被覆盖，
    调用方应先对目标做 inventory/backup。
    """
    backup = Path(backup)
    manifest = json.loads((backup / "manifest.json").read_text(encoding="utf-8"))
    roots = _roots(app_root, data_dir, research_dir)
    restored, missing, rejected = [], [], []
    for e in manifest.get("files", []):
        rel = str(e["path"])
        if rel == _CREDENTIAL_REL or e.get("category") == "credentials":
            rejected.append(f"credentials_not_restored:{rel}"); continue
        root_name, _, rest = rel.partition("/")
        if root_name not in roots or not rest or ".." in Path(rest).parts:
            rejected.append(f"bad_path:{rel}"); continue
        src = backup / rel
        if not src.is_file():
            missing.append(rel); continue  # 无权重取/备份缺失：标记缺失，不补造
        if _sha256(src) != e["sha256"]:
            rejected.append(f"hash_mismatch:{rel}"); continue
        target = roots[root_name] / rest
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(src, target)
        restored.append(rel)
    return {"ok": not rejected, "restored": restored, "missing": missing,
            "rejected": rejected,
            "rebind_providers": manifest.get("rebind_providers")
                or manifest.get("inventory", {}).get("credentials", {}).get("providers", []),
            "restore_notes": manifest.get("restore_notes", [])}
