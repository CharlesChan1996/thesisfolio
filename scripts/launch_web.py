"""旧版 pi-web 回退入口（v0.4.9 起非默认，仅排障）：确保 Key 已配置 → 若本包服务未运行则选空闲端口后台启动 → 就绪后自动打开浏览器界面。"""
import json
import os
import socket
import subprocess
import sys
import time
import urllib.request
import webbrowser
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from thesisfolio.paths import data_root  # noqa: E402

HOST = "127.0.0.1"
BASE_PORT = 30141
PORT_SPAN = 10


def has_key() -> bool:
    f = ROOT / "pi-agent" / "auth.json"
    if not f.exists():
        return False
    try:
        d = json.loads(f.read_text(encoding="utf-8"))
    except Exception:
        return False
    ds = d.get("deepseek") if isinstance(d.get("deepseek"), dict) else {}
    return bool(str(ds.get("key", "") or "").strip())


def http_ok(port: int, timeout: float = 1.2) -> bool:
    try:
        with urllib.request.urlopen(f"http://{HOST}:{port}/", timeout=timeout) as r:
            return r.status == 200
    except Exception:
        return False


def port_free(port: int) -> bool:
    s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    try:
        s.bind((HOST, port))
        return True
    except OSError:
        return False
    finally:
        s.close()


def our_running_port():
    run_dir = ROOT / "pi-agent" / "pi-web-run"
    if not run_dir.exists():
        return None
    for f in sorted(run_dir.glob("*.json"), reverse=True):
        try:
            d = json.loads(f.read_text(encoding="utf-8"))
            port = int(d.get("port", 0))
        except Exception:
            continue
        if port and http_ok(port):
            return port
    return None


def open_browser(port: int):
    url = f"http://{HOST}:{port}"
    if os.environ.get("THESISFOLIO_NO_BROWSER", os.environ.get("QS_NO_BROWSER", "")) == "1":
        print(f"[提示] 已跳过自动打开浏览器，请手动访问 {url}")
        return
    try:
        webbrowser.open(url)
    except Exception:
        print(f"请手动在浏览器打开 {url}")


def build_env() -> dict:
    env = os.environ.copy()
    env["PI_CODING_AGENT_DIR"] = str(ROOT / "pi-agent")
    env["PI_WEB_SKIP_VERSION_CHECK"] = "1"
    env["THESISFOLIO_PYTHON"] = str(ROOT / "python" / "python.exe")
    env["QS_PYTHON"] = str(ROOT / "python" / "python.exe")  # legacy alias
    env["PYTHONUTF8"] = "1"
    env["PYTHONIOENCODING"] = "utf-8"
    parts = [str(ROOT / "python"), str(ROOT / "python" / "Scripts"), str(ROOT / "runtime" / "node")]
    env["PATH"] = os.pathsep.join(parts) + os.pathsep + env.get("PATH", "")
    return env


def main() -> int:
    if not has_key():
        print("[提示] 尚未配置 DeepSeek API Key，先运行首次运行向导（可跳过）...")
        subprocess.call([sys.executable, "-X", "utf8", str(ROOT / "scripts" / "first_run.py")], cwd=str(ROOT))

    port = our_running_port()
    if port:
        print(f"thesisfolio 工作台已在运行：http://{HOST}:{port}")
        open_browser(port)
        return 0

    chosen = None
    for p in range(BASE_PORT, BASE_PORT + PORT_SPAN):
        if port_free(p):
            chosen = p
            break
    if chosen is None:
        print(f"[错误] 端口 {BASE_PORT}-{BASE_PORT + PORT_SPAN - 1} 都被占用")
        return 1

    node_exe = ROOT / "runtime" / "node" / "node.exe"
    web_bin = ROOT / "runtime" / "pi-web" / "bin" / "pi-web.js"
    if not node_exe.exists() or not web_bin.exists():
        print(f"[错误] 缺少运行文件：{node_exe} / {web_bin}")
        return 1

    env = build_env()
    log_dir = data_root() / "logs"
    log_dir.mkdir(parents=True, exist_ok=True)
    log_path = log_dir / "pi-web.log"
    logf = open(log_path, "ab")
    flags = getattr(subprocess, "DETACHED_PROCESS", 0) | getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0)
    proc = subprocess.Popen(
        [str(node_exe), str(web_bin), "--hostname", HOST, "--port", str(chosen), "--no-open"],
        cwd=str(ROOT), env=env, stdin=subprocess.DEVNULL, stdout=logf, stderr=subprocess.STDOUT,
        close_fds=True, creationflags=flags,
    )
    deadline = time.time() + 150
    while time.time() < deadline:
        if http_ok(chosen):
            print(f"thesisfolio 工作台已启动：http://{HOST}:{chosen}（后台运行；用「停止量化工作台.cmd」关闭）")
            open_browser(chosen)
            return 0
        if proc.poll() is not None:
            print(f"[错误] pi-web 启动失败，日志：{log_path}")
            try:
                print(log_path.read_text(encoding="utf-8", errors="replace")[-1200:])
            except Exception:
                pass
            return 1
        time.sleep(0.5)
    print(f"[错误] 等待 pi-web 就绪超时，请查看日志：{log_path}")
    return 1


if __name__ == "__main__":
    sys.exit(main())
