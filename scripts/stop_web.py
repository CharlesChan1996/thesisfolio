"""停止后台运行的 thesisfolio pi-web（只依据本包 pi-agent/pi-web-run 记录，不碰其它进程）。"""
import json
import os
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def kill_tree(pid: int) -> bool:
    r = subprocess.run(["taskkill", "/F", "/T", "/PID", str(pid)], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    return r.returncode == 0


def main():
    run_dir = ROOT / "pi-agent" / "pi-web-run"
    pids = []
    if run_dir.exists():
        for f in sorted(run_dir.glob("*.json")):
            try:
                d = json.loads(f.read_text(encoding="utf-8"))
            except Exception:
                continue
            for k in ("stopPid", "nextPid", "pid"):
                v = d.get(k)
                if v:
                    pids.append(int(v))
    pids = [p for p in dict.fromkeys(pids) if p and p != os.getpid()]
    if not pids:
        print("没有发现正在运行的 thesisfolio 工作台（pi-web）。")
        return 0
    killed = 0
    for pid in pids:
        if kill_tree(pid):
            killed += 1
    time.sleep(1.0)
    print("thesisfolio 工作台已停止。" if killed else "未找到可停止的进程（可能已退出）。")
    return 0


if __name__ == "__main__":
    sys.exit(main())
