"""v0.4.9-02 命令行：升级前清单 / 备份 / 对照（见 thesisfolio/upgrade.py）。

用法：
  python scripts/upgrade_check.py inventory
  python scripts/upgrade_check.py backup --dest <备份目录>
  python scripts/upgrade_check.py verify --backup <备份目录>
  python scripts/upgrade_check.py restore --backup <备份目录> [--app-root <新目录> --data-dir <新数据目录> --research-dir <新研究目录>]
失败时原件保留；恢复即把备份目录内文件按相对路径拷回，或把默认入口
改回 legacy（scripts/launch_default.py --set legacy）继续用旧版。
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from thesisfolio import paths, upgrade  # noqa: E402


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="升级前清单/备份/对照")
    ap.add_argument("action", choices=["inventory", "backup", "verify", "restore"])
    ap.add_argument("--app-root", default=str(ROOT))
    ap.add_argument("--dest", default=None)
    ap.add_argument("--backup", default=None)
    ap.add_argument("--data-dir", default=None)
    ap.add_argument("--research-dir", default=None)
    args = ap.parse_args(argv)
    kw = {"app_root": Path(args.app_root),
          "data_dir": Path(args.data_dir) if args.data_dir else paths.data_root(),
          "research_dir": Path(args.research_dir) if args.research_dir else paths.research_root()}
    try:
        if args.action == "inventory":
            result = upgrade.inventory(**kw)
        elif args.action == "backup":
            if not args.dest:
                print("[错误] backup 需要 --dest <备份目录>"); return 2
            result = upgrade.backup(**kw, dest=Path(args.dest))
            result = {"ok": True, "files": len(result["files"]),
                      "inventory": result["inventory"]}
        elif args.action == "verify":
            if not args.backup:
                print("[错误] verify 需要 --backup <备份目录>"); return 2
            result = upgrade.verify(**kw, backup=Path(args.backup))
        else:
            if not args.backup:
                print("[错误] restore 需要 --backup <备份目录>"); return 2
            result = upgrade.restore(backup=Path(args.backup), **kw)
    except Exception as e:  # 备份/对照失败：原件未动，给恢复说明
        print(f"[错误] {e}\n原件未改动；可改回旧版入口：python scripts/launch_default.py --set legacy")
        return 1
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0 if result.get("ok", True) else 1


if __name__ == "__main__":
    sys.exit(main())
