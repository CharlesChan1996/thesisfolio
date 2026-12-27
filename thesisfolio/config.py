"""配置读取：config/settings.toml + configs/examples、configs/backtests（含 legacy）"""
from __future__ import annotations

import json
import shutil
import sys
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Any

try:
    import tomllib  # Python 3.11+
except ModuleNotFoundError:  # pragma: no cover
    raise SystemExit("需要 Python 3.11+（vn.py 4.x 推荐 3.13）。当前版本：" + sys.version)


from .paths import data_root

ROOT: Path = Path(__file__).resolve().parents[1]
SETTINGS_FILE: Path = ROOT / "config" / "settings.toml"
BACKTEST_CONFIG_DIR: Path = ROOT / "configs" / "backtests"


def _resolve(path: str) -> Path:
    p = Path(path)
    return p if p.is_absolute() else (ROOT / p)


def _resolve_data(path: str) -> Path:
    """settings.toml 里默认 data/ 下的路径跟随 THESISFOLIO_DATA_DIR。"""
    p = _resolve(path)
    try:
        rel = p.relative_to(ROOT / "data")
    except ValueError:
        return p
    return data_root() / rel


@dataclass
class Settings:
    raw_data_dir: Path
    data_version: str
    cache_dir: Path
    tmp_dir: Path
    results_dir: Path
    reference_dir: Path
    vntrader_dir: Path
    production_strategies_dir: Path
    import_suffixes: list[str] = field(default_factory=lambda: ["888", "999"])
    import_intervals: list[str] = field(default_factory=lambda: ["1m", "1d"])
    # 并行（0 = 自动，按 CPU 线程数和可用内存决定）
    import_workers: int = 0
    load_workers: int = 0
    opt_workers: int = 0
    reserve_mem_gb: float = 6.0

    @property
    def vt_setting_file(self) -> Path:
        return self.vntrader_dir / "vt_setting.json"

    def vt_setting(self) -> dict:
        """读取 vn.py 的 vt_setting.json（含数据库账号，不要打印/提交）"""
        return json.loads(self.vt_setting_file.read_text(encoding="utf-8"))


def ensure_vt_setting() -> Path:
    """源码运行时自动准备 .vntrader/vt_setting.json，避免 vn.py 回退到 SQLite/PostgreSQL。

    database.database 跟随数据根目录（THESISFOLIO_DATA_DIR 覆盖时回测与
    ensure/取数读同一处）；只同步模板默认值或本函数此前同步过的值，
    用户显式改过的路径不覆盖。"""
    s = load_settings()
    if not s.vt_setting_file.exists():
        template = ROOT / "config" / "vt_setting.template.json"
        if not template.exists():
            raise FileNotFoundError(f"缺少配置模板：{template}")
        s.vt_setting_file.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(template, s.vt_setting_file)
    try:
        setting = json.loads(s.vt_setting_file.read_text(encoding="utf-8"))
    except Exception:
        return s.vt_setting_file  # 读不了的用户文件不擅自改写
    if not isinstance(setting, dict) \
            or setting.get("database.name") not in (None, "duckdb"):
        return s.vt_setting_file
    root = data_root()
    desired = "data/bars" if root == ROOT / "data" else str(root / "bars")
    current = setting.get("database.database")
    managed = setting.get("thesisfolio.managed_data_dir")
    previous = None
    if managed:
        previous = "data/bars" if managed == str(ROOT / "data") \
            else str(Path(managed) / "bars")
    if current != desired and current in (
            None, "", "data/bars", str(ROOT / "data" / "bars"), previous):
        setting["database.database"] = desired
        setting["thesisfolio.managed_data_dir"] = str(root)
        tmp = s.vt_setting_file.with_suffix(".json.tmp")
        tmp.write_text(json.dumps(setting, ensure_ascii=False, indent=2),
                       encoding="utf-8")
        tmp.replace(s.vt_setting_file)
    return s.vt_setting_file


def load_settings() -> Settings:
    data = tomllib.loads(SETTINGS_FILE.read_text(encoding="utf-8"))
    p = data["paths"]
    imp = data.get("import", {})
    perf = data.get("performance", {})
    s = Settings(
        raw_data_dir=_resolve_data(p["raw_data_dir"]),
        data_version=str(p.get("data_version", "")),
        cache_dir=_resolve_data(p["cache_dir"]),
        tmp_dir=_resolve_data(p["tmp_dir"]),
        results_dir=_resolve_data(p["results_dir"]),
        reference_dir=_resolve(p["reference_dir"]),
        vntrader_dir=_resolve(p["vntrader_dir"]),
        production_strategies_dir=_resolve(p["production_strategies_dir"]),
        import_suffixes=list(imp.get("suffixes", ["888", "999"])),
        import_intervals=list(imp.get("intervals", ["1m", "1d"])),
        import_workers=int(perf.get("import_workers", 0)),
        load_workers=int(perf.get("load_workers", 0)),
        opt_workers=int(perf.get("opt_workers", 0)),
        reserve_mem_gb=float(perf.get("reserve_mem_gb", 6.0)),
    )
    for d in (s.cache_dir, s.tmp_dir, s.results_dir):
        d.mkdir(parents=True, exist_ok=True)
    return s


@dataclass
class BacktestConfig:
    name: str
    description: str
    strategy: str                       # "strategies.turtle_strategy:TurtleStrategy"
    vt_symbols: list[str]
    interval: str
    start: datetime
    end: datetime | None                # None = 数据库最新
    capital: float
    rate: float
    slippage_ticks: float               # 滑点 = slippage_ticks * pricetick
    default_pricetick: float
    use_real_priceticks: bool
    setting: dict[str, Any]
    optimization: dict[str, Any]
    contract_file: str = ""            # 为空 = reference/index_contract.csv
    commission: str = "flat"           # flat=统一 rate；reference=等效费率；exact=逐笔交易所费率（需真实价格）
    data_source: str = "db"            # db=数据库 888；continuous=data/continuous 自建主连（真实价+价差复权）
    block_limit_fill: bool = False     # 涨跌停封板时不成交（需要 continuous 数据里的涨跌停价）
    apply_roll_cost: bool = True       # continuous 换月时是否计入跳空修正、手续费和滑点
    enforce_margin_limit: bool = False # 开仓受组合可用保证金约束
    source_file: Path | None = None
    raw: dict[str, Any] = field(default_factory=dict)


def _parse_date(value: Any) -> datetime | None:
    if value in (None, "", "latest"):
        return None
    if isinstance(value, datetime):
        return value
    if hasattr(value, "year") and not isinstance(value, datetime):  # toml 的 date
        return datetime(value.year, value.month, value.day)
    return datetime.fromisoformat(str(value))


def load_backtest_config(name_or_path: str | Path) -> BacktestConfig:
    path = Path(name_or_path)
    if not path.exists():
        stem = str(name_or_path).removesuffix(".toml")
        candidates = (
            BACKTEST_CONFIG_DIR / f"{stem}.toml",
            BACKTEST_CONFIG_DIR / "legacy" / f"{stem}.toml",
            ROOT / "configs" / "examples" / f"{stem}.toml",
        )
        path = next((p for p in candidates if p.exists()), None)
        if path is None:
            raise FileNotFoundError(
                f"找不到回测配置 {name_or_path}（已查 configs/backtests、configs/backtests/legacy、configs/examples）"
            )
    data = tomllib.loads(path.read_text(encoding="utf-8"))

    d, c = data["data"], data.get("cost", {})
    return BacktestConfig(
        name=data.get("name", path.stem),
        description=data.get("description", ""),
        strategy=data["strategy"],
        vt_symbols=list(d["vt_symbols"]),
        interval=d.get("interval", "1m"),
        start=_parse_date(d["start"]),
        end=_parse_date(d.get("end")),
        capital=float(c.get("capital", 10_000_000)),
        rate=float(c.get("rate", 0.0001)),
        slippage_ticks=float(c.get("slippage_ticks", 0)),
        default_pricetick=float(c.get("default_pricetick", 0.01)),
        use_real_priceticks=bool(c.get("use_real_priceticks", False)),
        setting=dict(data.get("setting", {})),
        optimization=dict(data.get("optimization", {})),
        contract_file=str(c.get("contract_file", "")),
        commission=str(c.get("commission", "flat")),
        data_source=str(d.get("source", "db")),
        block_limit_fill=bool(c.get("block_limit_fill", False)),
        apply_roll_cost=bool(c.get("apply_roll_cost", True)),
        enforce_margin_limit=bool(c.get("enforce_margin_limit", False)),
        source_file=path,
        raw=data,
    )
