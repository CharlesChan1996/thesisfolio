"""环境自检：python scripts/check_env.py"""
import importlib
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

OK, WARN, BAD = "[ OK ]", "[WARN]", "[FAIL]"
problems = 0


def report(flag, msg):
    global problems
    if flag == BAD:
        problems += 1
    print(f"{flag} {msg}")


print("=" * 70)
print("Python:", sys.version.split()[0], "|", sys.executable)
if sys.version_info < (3, 11):
    report(BAD, "需要 Python >= 3.11")

try:
    from thesisfolio.config import ensure_vt_setting
    ensure_vt_setting()
except Exception as e:
    report(BAD, f"准备 .vntrader/vt_setting.json 失败：{e}")

mods = ["vnpy", "vnpy_portfoliostrategy", "vnpy_duckdb", "duckdb", "pandas", "numpy", "talib",
        "plotly", "psutil", "akshare", "docx", "pptx", "xlsxwriter", "openpyxl", "matplotlib",
        "markitdown", "aktools"]
for mod in mods:
    try:
        m = importlib.import_module(mod)
        report(OK, f"{mod:<24} {getattr(m, '__version__', '')}")
    except Exception as e:
        report(BAD, f"{mod:<24} 无法导入：{e}")

# vn.py 配置与 DuckDB 适配器
try:
    from vnpy.trader.database import get_database
    from vnpy.trader.setting import SETTINGS
    report(OK, f"database.name={SETTINGS.get('database.name')}  database={SETTINGS.get('database.database')}  "
               f"timezone={SETTINGS.get('database.timezone')}")
    db = get_database()
    report(OK, f"数据库适配器 {type(db).__module__}.{type(db).__name__}")
    ov = db.get_bar_overview()
    if ov:
        report(OK, f"数据湖总览 {len(ov)} 个合约/数据集")
    else:
        report(WARN, "数据湖为空：请运行「数据导入向导.cmd」或 scripts/data_import.py 下载数据（AKShare 免 Key）")
except Exception as e:
    report(BAD, f"数据库检查失败：{e}")

# 配置与参考表
try:
    from thesisfolio.config import load_settings
    s = load_settings()
    for ref in ("index_contract.csv", "contracts.csv", "priceticks.csv"):
        report(OK if (s.reference_dir / ref).exists() else BAD, f"参考表 {ref}")
except Exception as e:
    report(BAD, f"检查配置/数据文件失败：{e}")

# 数据湖
try:
    from thesisfolio import datalake
    rows = datalake.summary()
    if rows:
        total = sum(r["count"] for r in rows)
        report(OK, f"数据湖 {len(rows)} 个数据集 / {total:,} 行（data/bars）")
        for r in rows[:5]:
            print(f"       {r['market']:<8}{r['symbol']:<10}{r['exchange']:<7}{r['interval']:<5}{r['count']:>8} 行  {r['start'][:10]} ~ {r['end'][:16]}")
        if len(rows) > 5:
            print(f"       ... 共 {len(rows)} 个")
    else:
        report(WARN, "数据湖为空 → 双击「数据导入向导.cmd」选择期货/股票/指数/ETF 开始下载")
except Exception as e:
    report(WARN, f"读取数据湖失败：{e}")

# pi 资源
try:
    agent = ROOT / "pi-agent"
    pkgs = agent / "packages"
    for name in ("thesisfolio", "pi-ask-user", "pi-web-access"):
        report(OK if (pkgs / name).exists() else WARN, f"pi 插件包 {name}")
    settings = json.loads((agent / "settings.json").read_text(encoding="utf-8"))
    report(OK if settings.get("packages") else WARN, f"pi 包配置 packages={len(settings.get('packages', []))} 个")
    mcp = json.loads((agent / "mcp.json").read_text(encoding="utf-8")) if (agent / "mcp.json").exists() else {}
    report(OK if "aktools" in mcp.get("mcpServers", {}) else WARN, "MCP 配置 aktools")
    report(OK if (ROOT / "python" / "Scripts" / "aktools-mcp.exe").exists() else WARN, "aktools-mcp 可执行文件")
except Exception as e:
    report(WARN, f"检查 pi 资源失败：{e}")

print("=" * 70)
print("全部通过" if problems == 0 else f"有 {problems} 项失败，请先处理")
sys.exit(0 if problems == 0 else 1)
