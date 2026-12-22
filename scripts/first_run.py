"""首次运行向导：配置 DeepSeek API Key（写入 pi-agent/auth.json）并做环境自检。"""
import json
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def ensure_key():
    auth_file = ROOT / "pi-agent" / "auth.json"
    data = {}
    if auth_file.exists():
        try:
            data = json.loads(auth_file.read_text(encoding="utf-8"))
        except Exception:
            data = {}
    ds = data.get("deepseek") if isinstance(data.get("deepseek"), dict) else {}
    key = str(ds.get("key", "") or "").strip()
    if key:
        print(f"[提示] 已配置 DeepSeek API Key（{key[:6]}...{key[-4:]}）")
        return True
    print("=" * 70)
    print("QuantStudio 首次运行向导")
    print("=" * 70)
    print("需要填写你的 DeepSeek API Key（可在 https://platform.deepseek.com/api_keys 获取）。")
    print("留空直接回车可跳过，之后可手动编辑 pi-agent/auth.json 或再次运行 首次运行向导.cmd。")
    key = input("DEEPSEEK_API_KEY: ").strip()
    if not key:
        print("[跳过] 未填写 Key，启动 pi-web 后无法对话，但回测与数据可用。")
        return False
    data["deepseek"] = {"type": "api_key", "key": key}
    auth_file.parent.mkdir(parents=True, exist_ok=True)
    auth_file.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    print("[ OK ] 已写入 pi-agent/auth.json")
    return True


def trust_cert():
    cer = ROOT / "certs" / "QuantStudio-CodeSign.cer"
    if not cer.exists():
        return
    for store in ("Root", "TrustedPublisher"):
        subprocess.call(["certutil", "-user", "-addstore", "-f", store, str(cer)],
                        stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    print("[ OK ] 已将 QuantStudio 自签名证书加入当前用户信任列表")


def main():
    trust_cert()
    ensure_key()
    print()
    print("---- 环境自检 ----")
    subprocess.call([sys.executable, "-X", "utf8", str(ROOT / "scripts" / "check_env.py")], cwd=str(ROOT))
    print()
    print("下一步：")
    print("  1) 双击「数据导入向导.cmd」：勾选市场/品种下载行情（AKShare 免 Key，全部存为 Parquet）")
    print("  2) 双击「启动量化工作台.cmd」：打开 pi-web 界面（可让 AI 查行情/写 Word/Excel/PPT/搜索网页）")
    return 0


if __name__ == "__main__":
    sys.exit(main())
