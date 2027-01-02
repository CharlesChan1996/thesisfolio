"""停止 thesisfolio 工作台（新版与旧版都停）：只依据本包记录的 pid
（新版 data/workbench/server.json、旧版 pi-agent/pi-web-run/*.json），
不碰其它进程；新旧后端不可同时占用同一写入会话，停止时一并清理。"""
from __future__ import annotations

import json
import os
import signal
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))


def collect_pids(root: Path | None = None, data_dir: Path | None = None) -> list[int]:
    root = Path(root) if root else ROOT
    if data_dir is None:
        from thesisfolio.paths import data_root
        data_dir = data_root()
    pids: list[int] = []
    run_dir = root / "pi-agent" / "pi-web-run"
    if run_dir.exists():
        for f in sorted(run_dir.glob("*.json")):
            try:
                d = json.loads(f.read_text(encoding="utf-8"))
            except Exception:
                continue
            for k in ("stopPid", "nextPid", "pid"):
                if d.get(k):
                    pids.append(int(d[k]))
    server_json = Path(data_dir) / "workbench" / "server.json"
    if server_json.exists():
        try:
            d = json.loads(server_json.read_text(encoding="utf-8"))
            if d.get("pid"):
                pids.append(int(d["pid"]))
        except Exception:
            pass
    return [p for p in dict.fromkeys(pids) if p and p != os.getpid()]


def kill_tree(pid: int) -> bool:
    if sys.platform == "win32":
        r = subprocess.run(["taskkill", "/F", "/T", "/PID", str(pid)],
                           stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        return r.returncode == 0
    try:
        os.kill(pid, signal.SIGTERM)
        return True
    except (ProcessLookupError, PermissionError):
        return False


def main() -> int:
    pids = collect_pids()
    if not pids:
        print("没有发现正在运行的 thesisfolio 工作台。")
        return 0
    killed = sum(1 for pid in pids if kill_tree(pid))
    time.sleep(1.0)
    try:
        from thesisfolio.paths import data_root
        (data_root() / "workbench" / "server.json").unlink(missing_ok=True)
    except Exception:
        pass
    print("thesisfolio 工作台已停止。" if killed else "未找到可停止的进程（可能已退出）。")
    return 0


if __name__ == "__main__":
    sys.exit(main())
