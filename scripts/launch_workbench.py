"""启动 v0.4.2 内部试用工作台（Pi SDK 最小宿主；旧版启动脚本仍是默认入口）。"""
from __future__ import annotations

import argparse
import json
import os
import shutil
import socket
import subprocess
import sys
import time
import urllib.request
import webbrowser
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from thesisfolio.paths import data_root, research_root  # noqa: E402

HOST = "127.0.0.1"
BASE_PORT = 30161
PORT_SPAN = 10


def _http_ok(port: int, path: str = "/health", timeout: float = 1.2) -> bool:
    try:
        with urllib.request.urlopen(f"http://{HOST}:{port}{path}", timeout=timeout) as r:
            return r.status == 200
    except Exception:
        return False


def _port_free(port: int) -> bool:
    s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    try:
        s.bind((HOST, port))
        return True
    except OSError:
        return False
    finally:
        s.close()


_SDK_REL = Path("node_modules") / "@earendil-works" / "pi-coding-agent" / "dist" / "index.js"


def _find_sdk() -> Path | None:
    """按顺序查找：环境变量 → 本安装包 runtime → 本机安装的 Pi Web。"""
    candidates: list[Path] = []
    for value in (os.environ.get("THESISFOLIO_PI_SDK"), os.environ.get("PI_WEB_APP_DIR")):
        if value:
            p = Path(value).expanduser()
            candidates.append(p / _SDK_REL if p.is_dir() and not p.name.endswith(".js") else p)
    candidates.append(ROOT / "runtime" / "pi-web" / _SDK_REL)
    home = Path.home()
    local = Path(os.environ.get("LOCALAPPDATA", "")) if os.environ.get("LOCALAPPDATA") else None
    direct_bases = [home / "Documents", home / "Downloads", home]
    if local:
        direct_bases += [local / "Programs", local / "Pi Web", local]
    for base in direct_bases:
        if not base.exists():
            continue
        for pattern in (
            "Pi-Web*/Pi Web/payload/app",
            "PiWeb*/Pi Web/payload/app",
            "Pi Web*/payload/app",
            "*/Pi Web/payload/app",
            "*/Pi-Web*/Pi Web/payload/app",
        ):
            try:
                for app in base.glob(pattern):
                    candidates.append(app / _SDK_REL)
            except Exception:
                pass
    # 环境变量可能直接指向 Pi Web 的 payload/app 目录
    env_app = os.environ.get("PI_WEB_APP_DIR")
    if env_app:
        p = Path(env_app).expanduser()
        candidates.append(p / _SDK_REL)
        candidates.append(p / "payload" / "app" / _SDK_REL)
    for p in candidates:
        try:
            if p.exists() and p.is_file():
                return p.resolve()
        except Exception:
            continue
    return None


def _node_exe() -> str | None:
    bundled = ROOT / "runtime" / "node" / "node.exe" if sys.platform == "win32" else ROOT / "runtime" / "node" / "bin" / "node"
    if bundled.exists():
        return str(bundled)
    return shutil.which("node")


def _python_works(path: str) -> bool:
    try:
        p = subprocess.run([path, "-c", "import pandas, duckdb"], stdout=subprocess.DEVNULL,
                           stderr=subprocess.DEVNULL, timeout=10)
        return p.returncode == 0
    except Exception:
        return False


def _python_exe() -> str:
    """选择能读取 Parquet 数据湖的 Python：显式环境变量 → 安装目录 → 本机 QuantStudio 便携 Python → 当前 Python。"""
    candidates: list[str] = []
    env = os.environ.get("THESISFOLIO_PYTHON") or os.environ.get("QS_PYTHON")
    if env:
        candidates.append(env)
    bundled = ROOT / "python" / ("python.exe" if sys.platform == "win32" else "bin/python3")
    candidates.append(str(bundled))
    local = os.environ.get("LOCALAPPDATA")
    if local:
        candidates.append(str(Path(local) / "QuantStudio" / "python" / ("python.exe" if sys.platform == "win32" else "bin/python3")))
    candidates.append(sys.executable)
    for c in candidates:
        if c and Path(c).exists() and _python_works(c):
            return c
    return sys.executable


def _find_agent_dir(explicit: str | None) -> Path | None:
    candidates: list[Path] = []
    if explicit:
        candidates.append(Path(explicit).expanduser())
    env = os.environ.get("PI_CODING_AGENT_DIR")
    if env:
        candidates.append(Path(env).expanduser())
    candidates.append(ROOT / "pi-agent")
    local = os.environ.get("LOCALAPPDATA")
    if local:
        candidates.append(Path(local) / "QuantStudio" / "pi-agent")
    candidates.append(Path.home() / ".pi" / "agent")
    for c in candidates:
        try:
            if c.exists() and c.is_dir():
                return c.resolve()
        except Exception:
            continue
    return None


def _running_port(port_file: Path) -> int | None:
    if not port_file.exists():
        return None
    try:
        d = json.loads(port_file.read_text(encoding="utf-8"))
        port = int(d.get("port", 0))
    except Exception:
        return None
    if port and _http_ok(port):
        return port
    return None


def _open_browser(url: str, no_browser: bool) -> None:
    if no_browser or os.environ.get("THESISFOLIO_NO_BROWSER") == "1":
        print(f"[提示] 已跳过自动打开浏览器，请手动访问 {url}")
        return
    try:
        webbrowser.open(url)
    except Exception:
        print(f"请手动在浏览器打开 {url}")


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="启动 thesisfolio v0.4.2 内部试用工作台")
    ap.add_argument("--port", type=int, default=None)
    ap.add_argument("--no-browser", action="store_true")
    ap.add_argument("--agent-dir", default=None)
    ap.add_argument("--data-dir", default=None)
    ap.add_argument("--research-dir", default=None)
    ap.add_argument("--pi-sdk", default=None)
    ap.add_argument("--python", default=None)
    args = ap.parse_args(argv)

    if args.data_dir:
        os.environ["THESISFOLIO_DATA_DIR"] = str(Path(args.data_dir).expanduser().resolve())
    if args.research_dir:
        os.environ["THESISFOLIO_RESEARCH_DIR"] = str(Path(args.research_dir).expanduser().resolve())
    data_dir = data_root()
    port_file = data_dir / "workbench" / "server.json"

    running = _running_port(port_file)
    if running:
        url = f"http://{HOST}:{running}"
        print(f"thesisfolio 内部试用工作台已在运行：{url}")
        _open_browser(url, args.no_browser)
        return 0

    node = _node_exe()
    server_js = ROOT / "workbench" / "server.mjs"
    if not node:
        print("[错误] 找不到 Node，请使用安装包环境或安装 Node.js")
        return 1
    if not server_js.exists():
        print(f"[错误] 缺少工作台服务：{server_js}")
        return 1
    sdk = Path(args.pi_sdk).expanduser().resolve() if args.pi_sdk else _find_sdk()
    if not sdk:
        print("[错误] 找不到 Pi SDK（@earendil-works/pi-coding-agent）。")
        print("       已检查 runtime/pi-web、本机 Pi Web（如 Documents/Pi-Web-windows-x64）与 APP 环境变量。")
        print("       也可设置 THESISFOLIO_PI_SDK 指向 pi-coding-agent/dist/index.js。")
        return 1

    agent_dir = _find_agent_dir(args.agent_dir)
    if agent_dir is None:
        print("[错误] 找不到 Pi 配置目录（pi-agent）。")
        print("       可用 --agent-dir 指定现有 pi-agent 目录（含 settings.json / auth.json）；或先运行旧版「首次运行向导」配置模型。")
        return 1
    print(f"[信息] Pi 配置目录：{agent_dir}")
    print(f"[信息] Python：{args.python or _python_exe()}")
    print(f"[信息] Pi SDK：{sdk}")

    chosen = args.port
    if chosen is None:
        for p in range(BASE_PORT, BASE_PORT + PORT_SPAN):
            if _port_free(p):
                chosen = p
                break
    if chosen is None or not _port_free(chosen):
        print("[错误] 没有可用端口（30161-30170），可用 --port 指定")
        return 1

    env = os.environ.copy()
    env.update({
        "PI_CODING_AGENT_DIR": str(agent_dir),
        "THESISFOLIO_ROOT": str(ROOT),
        "THESISFOLIO_PYTHON": args.python or _python_exe(),
        "THESISFOLIO_PI_SDK": str(sdk),
        "THESISFOLIO_DATA_DIR": str(data_dir),
        "THESISFOLIO_RESEARCH_DIR": str(research_root()),
        "PYTHONUTF8": "1",
        "PYTHONIOENCODING": "utf-8",
    })
    # 不让当前宿主会话环境干扰新工作台
    env.pop("PI_SESSION_FILE", None)
    env.pop("PI_SESSION_ID", None)

    log_dir = data_dir / "logs"
    log_dir.mkdir(parents=True, exist_ok=True)
    log_path = log_dir / "workbench.log"
    logf = open(log_path, "ab")
    cmd = [
        node, str(server_js), "--host", HOST, "--port", str(chosen),
        "--root", str(ROOT), "--agent-dir", str(agent_dir),
        "--data-dir", str(data_dir), "--research-dir", str(research_root()),
        "--pi-sdk", str(sdk), "--port-file", str(port_file),
    ]
    flags = 0
    if sys.platform == "win32":
        flags = getattr(subprocess, "DETACHED_PROCESS", 0) | getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0)
    proc = subprocess.Popen(cmd, cwd=str(ROOT), env=env, stdin=subprocess.DEVNULL, stdout=logf, stderr=subprocess.STDOUT,
                            close_fds=True, creationflags=flags)
    deadline = time.time() + 45
    while time.time() < deadline:
        if _http_ok(chosen):
            url = f"http://{HOST}:{chosen}"
            print(f"thesisfolio 内部试用工作台已启动：{url}")
            print("旧版 pi-web 工作台仍是默认入口；关闭此试用服务可结束本次内部试用。")
            _open_browser(url, args.no_browser)
            return 0
        if proc.poll() is not None:
            print(f"[错误] 工作台启动失败，日志：{log_path}")
            try:
                print(log_path.read_text(encoding="utf-8", errors="replace")[-1500:])
            except Exception:
                pass
            return 1
        time.sleep(0.3)
    print(f"[错误] 等待工作台就绪超时，请查看日志：{log_path}")
    return 1


if __name__ == "__main__":
    sys.exit(main())
