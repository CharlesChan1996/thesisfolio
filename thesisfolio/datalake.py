"""统一 Parquet 数据湖：所有行情以 Parquet 存放于 data/bars，附带 _overview.json。

与 vnpy_duckdb 兼容：每个数据集含列
  symbol, exchange, interval, datetime, volume, turnover, open_interest,
  open_price, high_price, low_price, close_price, market, source, adj
文件名：data/bars/<interval>/<symbol>_<exchange>.parquet
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import uuid
from datetime import datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

import duckdb
import pandas as pd

from .paths import ROOT, data_root

DATA_DIR = data_root()
BARS_DIR = DATA_DIR / "bars"
OVERVIEW_FILE = BARS_DIR / "_overview.json"

SCHEMA = ["symbol", "exchange", "interval", "datetime", "volume", "turnover", "open_interest",
          "open_price", "high_price", "low_price", "close_price", "market", "source", "adj",
          # 0.4.3-03：交易日、来源时区、可用时间、是否已完成（与时间戳分别记录）
          "trading_day", "source_timezone", "available_at", "is_complete"]


def _safe(name: str) -> str:
    return "".join(ch if (ch.isalnum() or ch in "._-") else "_" for ch in str(name))


def dataset_file(symbol: str, exchange: str, interval: str) -> Path:
    return BARS_DIR / interval / f"{_safe(symbol)}_{_safe(exchange)}.parquet"


def load_overview() -> list[dict]:
    if not OVERVIEW_FILE.exists():
        return []
    try:
        return json.loads(OVERVIEW_FILE.read_text(encoding="utf-8"))
    except Exception:
        return []


def save_overview(entries: list[dict]) -> None:
    BARS_DIR.mkdir(parents=True, exist_ok=True)
    entries = sorted(entries, key=lambda e: (e.get("interval", ""), e.get("symbol", ""), e.get("exchange", "")))
    tmp = OVERVIEW_FILE.with_name(f"_overview.{uuid.uuid4().hex}.tmp")
    try:
        tmp.write_text(json.dumps(entries, ensure_ascii=False, indent=1), encoding="utf-8")
        os.replace(tmp, OVERVIEW_FILE)
    except BaseException:
        tmp.unlink(missing_ok=True)
        raise


def upsert_overview(entry: dict) -> None:
    entries = load_overview()
    entries = [e for e in entries if not (
        e.get("symbol") == entry["symbol"] and e.get("exchange") == entry["exchange"] and e.get("interval") == entry["interval"])]
    entries.append(entry)
    save_overview(entries)


OHLC_COLS = ("open_price", "high_price", "low_price", "close_price")
VOLUME_COLS = ("volume", "turnover", "open_interest")


def normalize(df: pd.DataFrame) -> pd.DataFrame:
    df = df.copy()
    for col in SCHEMA:
        if col not in df.columns:
            df[col] = "" if col in ("market", "source", "adj", "symbol", "exchange", "interval",
                                    "trading_day", "source_timezone") else float("nan")
    df = df[SCHEMA]
    df["datetime"] = pd.to_datetime(df["datetime"])
    df["available_at"] = pd.to_datetime(df["available_at"], errors="coerce")
    df["is_complete"] = df["is_complete"].astype("boolean")
    for col in (*OHLC_COLS, *VOLUME_COLS):
        df[col] = pd.to_numeric(df[col], errors="coerce").astype("float64")
    df = df.dropna(subset=["datetime", *OHLC_COLS])
    valid = (df[list(OHLC_COLS)] > 0).all(axis=1)
    valid &= df["high_price"] >= df[["open_price", "close_price"]].max(axis=1)
    valid &= df["low_price"] <= df[["open_price", "close_price"]].min(axis=1)
    df = df[valid].copy()
    if df.empty:
        raise ValueError("没有合法的 OHLC 数据行（价格必须为正，且 high/low 覆盖 open/close）")
    # 缺值保留为空：未知成交量与零成交量分开，不填 0（0.4.3-02）
    df = df.drop_duplicates(subset=["datetime"], keep="last").sort_values("datetime")
    return df.reset_index(drop=True)


class BarsRejectedError(ValueError):
    """整批无一根可收：带拒收原因与条数，旧文件不被触碰。"""

    def __init__(self, rejected: list[dict], received_count: int):
        self.rejected = rejected
        self.received_count = received_count
        self.rejected_count = sum(r["count"] for r in rejected)
        detail = "；".join(f"{r['reason']} {r['count']} 根" for r in rejected)
        super().__init__(f"全部 {received_count} 根被拒收：{detail}")


def _rejected_summary(pairs: list[tuple[str, str]]) -> list[dict]:
    out: dict[str, dict] = {}
    for reason, example in pairs:
        item = out.setdefault(reason, dict(reason=reason, count=0, examples=[]))
        item["count"] += 1
        if len(item["examples"]) < 5:
            item["examples"].append(example)
    return [out[k] for k in sorted(out)]


def _cell_str(value) -> str:
    """单元格转字符串：None/NaN（pandas 对缺列值的填充）都算空。"""
    if value is None or (not isinstance(value, str) and pd.isna(value)):
        return ""
    return str(value).strip()


def _expected_unit_currency(market: str, exchange: str, unit, currency):
    from .price_caliber import EXCHANGE_PUBLISHER, MARKET_UNIT
    exp_unit = unit or (MARKET_UNIT.get(market) if MARKET_UNIT.get(market) != "unknown" else None)
    exp_currency = currency or EXCHANGE_PUBLISHER.get(str(exchange).upper(), (None, None))[1]
    return exp_unit, exp_currency


def validate_bars(df: pd.DataFrame, *, interval: str, exchange: str, market: str,
                  calendar=None, unit: str | None = None,
                  currency: str | None = None) -> tuple[pd.DataFrame, list[dict]]:
    """写入前校验（0.4.3-05）：时间、重复、单位/币种、OHLC、非交易日、时段外。

    返回 (可收的根, 拒收报告[{reason,count,examples}])，每根只记一个原因。
    非交易日：有日历按日历判（节假日/停牌/不在交易日集合）；无日历时只拒
    已知国内交易所的周末日线，不虚构节假日/时段表，自定义市场不拒。
    时段外：只在日历给了 sessions 时判。重复时间保留最后一根（旧行为）。
    单位/币种批次内混杂且无声明口径可判时抛 CaliberError，由调用方隔离。
    """
    from .coverage_calendar import trading_day_for
    from .price_caliber import EXCHANGE_PUBLISHER, CaliberError
    exp_unit, exp_currency = _expected_unit_currency(market, exchange, unit, currency)
    for col, expected, label in (("unit", exp_unit, "单位"), ("currency", exp_currency, "币种")):
        if col in df.columns and not expected:
            seen = {_cell_str(v) for v in df[col] if _cell_str(v)}
            if len(seen) > 1:
                raise CaliberError(f"批次内{label}混杂：{sorted(seen)}，口径不能确认")
    work = df.copy()
    stamps = pd.to_datetime(work["datetime"], errors="coerce") \
        if "datetime" in work.columns else pd.Series([pd.NaT] * len(work), index=work.index)
    if getattr(stamps.dtype, "tz", None) is not None:
        stamps = stamps.dt.tz_convert("Asia/Shanghai").dt.tz_localize(None)
    work["datetime"] = stamps
    for col in OHLC_COLS:
        work[col] = pd.to_numeric(work[col], errors="coerce") \
            if col in work.columns else float("nan")
    rejected: list[tuple[str, str]] = []
    keep = []
    for idx, row in work.iterrows():
        ts = row["datetime"]
        example = str(ts)[:19] if pd.notna(ts) else f"row {idx}"
        reason = None
        if pd.isna(ts):
            reason = "invalid_time"
        elif exp_unit and "unit" in work.columns and _cell_str(row.get("unit")) \
                and _cell_str(row.get("unit")) != exp_unit:
            reason = "unit_mismatch"
        elif exp_currency and "currency" in work.columns \
                and _cell_str(row.get("currency")) \
                and _cell_str(row.get("currency")) != exp_currency:
            reason = "currency_mismatch"
        elif row[list(OHLC_COLS)].isna().any() or not (row[list(OHLC_COLS)] > 0).all() \
                or row["high_price"] < max(row["open_price"], row["close_price"]) \
                or row["low_price"] > min(row["open_price"], row["close_price"]):
            reason = "invalid_ohlc"
        else:
            td = ts.date() if interval == "d" else trading_day_for(
                ts, calendar=calendar, market=market)
            if calendar is not None and ((calendar.listed_on and td < calendar.listed_on)
                                         or (calendar.expires_on and td > calendar.expires_on)):
                reason = "outside_valid_period"
            elif calendar is not None and calendar.is_trading_day(td) is False:
                reason = "non_trading_day"
            elif calendar is None and interval == "d" \
                    and str(exchange).upper() in EXCHANGE_PUBLISHER and td.weekday() >= 5:
                reason = "non_trading_day"
            elif calendar is not None and calendar.sessions and interval != "d":
                inside = False
                for sess in calendar.sessions:
                    for start_day in (ts.date() - timedelta(days=1), ts.date()):
                        begin = datetime.combine(start_day, sess.start)
                        finish = datetime.combine(
                            start_day + (timedelta(days=1) if sess.end <= sess.start
                                         else timedelta()), sess.end)
                        if begin <= ts.to_pydatetime() < finish:
                            inside = True
                if not inside:
                    reason = "outside_session"
        if reason:
            rejected.append((reason, example))
        else:
            keep.append(idx)
    clean = work.loc[keep].copy()
    dup_mask = clean.duplicated(subset=["datetime"], keep="last")
    for ts in clean.loc[dup_mask, "datetime"]:
        rejected.append(("duplicate_time", str(ts)[:19]))
    clean = clean[~dup_mask].sort_values("datetime").reset_index(drop=True)
    return clean, _rejected_summary(rejected)


def bars_digest(df: pd.DataFrame) -> str:
    """切片/数据集摘要：规范化行文本的 sha256，值变摘要变，同值不变。"""
    cols = ["datetime", *OHLC_COLS, *VOLUME_COLS, "adj", "source", "trading_day"]
    lines = []
    ordered = df.sort_values("datetime") if len(df) and "datetime" in df.columns else df
    for _, row in ordered.iterrows():
        parts = []
        for col in cols:
            value = row.get(col) if col in ordered.columns else None
            if value is None or (not isinstance(value, str) and pd.isna(value)):
                parts.append("")
            elif col == "datetime":
                parts.append(pd.Timestamp(value).strftime("%Y-%m-%d %H:%M:%S"))
            elif isinstance(value, float):
                parts.append(format(value, ".10g"))
            else:
                parts.append(str(value))
        lines.append("|".join(parts))
    return hashlib.sha256("\n".join(lines).encode("utf-8")).hexdigest()


def _read_parquet(path: Path) -> pd.DataFrame:
    con = duckdb.connect()
    try:
        return con.execute("SELECT * FROM read_parquet(?)", [path.as_posix()]).df()
    finally:
        con.close()


def dataset_adjust(symbol: str, exchange: str, interval: str) -> str:
    """读取已有 Parquet 的复权口径；用于兼容旧版 _overview.json 未记录 adj 的数据集。"""
    path = dataset_file(symbol, exchange, interval)
    if not path.exists():
        return ""
    try:
        old = _read_parquet(path)
    except Exception:
        return ""
    if len(old) and "adj" in old.columns:
        value = old["adj"].iloc[0]
        return "" if pd.isna(value) else str(value or "")
    return ""


def _write_parquet(df: pd.DataFrame, path: Path) -> None:
    """先写临时文件再原子替换；中断时旧文件原样保留，临时文件清掉。"""
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(f"{path.stem}.{uuid.uuid4().hex}.tmp.parquet")
    con = duckdb.connect()
    try:
        con.register("_df", df)
        con.execute(f"COPY (SELECT * FROM _df ORDER BY datetime) TO '{tmp.as_posix()}' (FORMAT PARQUET, COMPRESSION ZSTD)")
    except BaseException:
        tmp.unlink(missing_ok=True)
        raise
    finally:
        con.close()
    os.replace(tmp, path)


def _quarantine(df: pd.DataFrame, *, symbol: str, exchange: str, interval: str,
                market: str, source: str, reason: str) -> Path:
    """口径不能确认的批次隔离到 bars/_quarantine，不写入正式数据集。"""
    qdir = BARS_DIR / "_quarantine"
    qdir.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now().strftime("%Y%m%d%H%M%S%f")
    meta = qdir / f"{_safe(symbol)}_{_safe(exchange)}_{interval}_{stamp}.json"
    meta.write_text(json.dumps(dict(symbol=symbol, exchange=exchange, interval=interval,
                                    market=market, source=source, reason=reason,
                                    rows=int(len(df))), ensure_ascii=False, indent=1),
                    encoding="utf-8")
    return meta


def _full_caliber(symbol, exchange, market, source, adjust, unit, currency, df):
    """完整口径（0.4.3-02 模型）：身份可解析时复用 caliber_for_identity，
    主连拼接未知如实标 unknown；解析不了（自定义）用注册表兜底不猜。"""
    from .price_caliber import (EXCHANGE_PUBLISHER, MARKET_UNIT, PriceCaliber,
                                caliber_for_identity)
    col_unit = None
    if unit is None and "unit" in df.columns:
        seen = {_cell_str(v) for v in df["unit"] if _cell_str(v)}
        col_unit = seen.pop() if len(seen) == 1 else None
    try:
        from .symbol_identity import resolve_symbol
        try:
            ident = resolve_symbol(symbol, market=market or None, exchange=exchange)
        except Exception:
            # market=custom 的文件导入：身份无歧义时仍按真实市场定单位
            ident = resolve_symbol(symbol, exchange=exchange)
        caliber = caliber_for_identity(ident, price_kind="close", channel=source,
                                       adjust=adjust or "", unit=unit or col_unit)
        if currency:
            caliber = PriceCaliber(**{**caliber.to_dict(), "currency": currency})
        return caliber.to_dict()
    except Exception:
        publisher, cur = EXCHANGE_PUBLISHER.get(str(exchange).upper(),
                                                ("unknown", "unknown"))
        return PriceCaliber(
            price_kind="close", exchange=exchange, currency=currency or cur,
            unit=unit or col_unit or MARKET_UNIT.get(market, "unknown"),
            publisher=publisher, channel=source, adjust=adjust or "").to_dict()


def write_bars(df: pd.DataFrame, *, symbol: str, exchange: str, interval: str, market: str,
               source: str, adjust: str | None = "", replace: bool = False,
               calendar=None, source_timezone: str = "Asia/Shanghai",
               now: datetime | None = None, unit: str | None = None,
               currency: str | None = None) -> dict:
    """唯一写入路径。写入前校验并报告拒收（0.4.3-05）；全部拒收抛
    BarsRejectedError 且不触碰旧文件；写入中断（Parquet 或索引任一步
    失败）回滚旧文件。entry 带成功/拒收条数、完整口径、位置、版本、
    摘要与取得时间，供真实结果反馈直接引用。"""
    from .price_caliber import CaliberError, check_batch_caliber
    # 来源是渠道标识，不许带控制字符（防 CSV/日志元数据伪造）
    source = re.sub(r"[\x00-\x1f\x7f]+", " ", str(source)).strip() or "unknown"
    if adjust is None:
        meta = _quarantine(df, symbol=symbol, exchange=exchange, interval=interval,
                           market=market, source=source, reason="复权口径不能确认")
        raise CaliberError(f"复权口径不能确认，批次已隔离：{meta}")
    try:
        check_batch_caliber(df, adjust=adjust or "")
        clean, rejected = validate_bars(df, interval=interval, exchange=exchange,
                                        market=market, calendar=calendar,
                                        unit=unit, currency=currency)
    except CaliberError as exc:
        meta = _quarantine(df, symbol=symbol, exchange=exchange, interval=interval,
                           market=market, source=source, reason=str(exc))
        raise CaliberError(f"{exc}，批次已隔离：{meta}") from exc
    received_count = int(len(df))
    if clean.empty:
        raise BarsRejectedError(rejected, received_count)
    caliber = _full_caliber(symbol, exchange, market, source, adjust, unit, currency, df)
    df = clean.copy()
    df["symbol"] = symbol
    df["exchange"] = exchange
    df["interval"] = interval
    df["market"] = market
    df["source"] = source
    df["adj"] = adjust or ""
    from .coverage_calendar import annotate_bars
    df = annotate_bars(df, exchange=exchange, market=market, interval=interval,
                       calendar=calendar, source_timezone=source_timezone, now=now)
    df = normalize(df)
    path = dataset_file(symbol, exchange, interval)
    existing = next((e for e in load_overview()
                     if e.get("symbol") == symbol and e.get("exchange") == exchange
                     and e.get("interval") == interval), None)
    if path.exists() and not replace:
        old_adj = existing.get("adj") if existing and "adj" in existing else None
        if old_adj is None:
            old_adj = dataset_adjust(symbol, exchange, interval)
        if old_adj != (adjust or ""):
            raise ValueError(f"复权口径不一致：已有 {old_adj or '不复权'}，新数据 {adjust or '不复权'}；拒绝合并")
        old = _read_parquet(path)
        df = normalize(pd.concat([old, df], ignore_index=True))
        # 旧文件无交易日/可用时间列时只补缺失，不覆盖已有标注；
        # 旧根不因新校验规则被追溯拒收，缺口由 coverage 如实报
        df = normalize(annotate_bars(df, exchange=exchange, market=market,
                                     interval=interval, calendar=calendar,
                                     source_timezone=source_timezone, now=now))
    from .coverage_calendar import check_coverage
    coverage = check_coverage(df, interval=interval, calendar=calendar,
                              exchange=exchange, market=market, now=now,
                              source_timezone=source_timezone)
    # overview 只存摘要；分钟线 missing 明细不进索引，避免膨胀
    if interval != "d" and len(coverage["missing"]) > 50:
        coverage = {**coverage, "missing": coverage["missing"][:50],
                    "missing_count": len(coverage["missing"])}
    fetched = now or datetime.now(ZoneInfo("Asia/Shanghai"))
    if fetched.tzinfo is None:
        fetched = fetched.replace(tzinfo=ZoneInfo("Asia/Shanghai"))
    # 旧数据集无版本记录时已有文件算第 1 版，本次写入递增，不虚构更早历史
    prev_version = (existing or {}).get("version") or (1 if path.exists() else 0)
    entry = dict(
        symbol=symbol, exchange=exchange, interval=interval, market=market, source=source,
        adj=adjust or "", caliber=caliber,
        count=int(len(df)),
        received_count=received_count, accepted_count=int(len(clean)),
        rejected_count=sum(r["count"] for r in rejected), rejected=rejected,
        coverage=coverage,
        start=pd.Timestamp(df["datetime"].min()).strftime("%Y-%m-%d %H:%M:%S"),
        end=pd.Timestamp(df["datetime"].max()).strftime("%Y-%m-%d %H:%M:%S"),
        files=[path.relative_to(BARS_DIR).as_posix()],
        location=str(path),
        version=int(prev_version) + 1,
        digest=bars_digest(df),
        fetched_at=fetched.isoformat(timespec="seconds"),
    )
    backup = None
    if path.exists():
        backup = path.with_name(f"{path.stem}.{uuid.uuid4().hex}.bak.parquet")
        shutil.copyfile(path, backup)
    try:
        _write_parquet(df, path)
        upsert_overview(entry)
    except BaseException:
        for tmp in path.parent.glob(f"{path.stem}*.tmp.parquet"):
            tmp.unlink(missing_ok=True)
        if backup is not None:
            os.replace(backup, path)
        elif path.exists():
            path.unlink()
        raise
    finally:
        if backup is not None:
            backup.unlink(missing_ok=True)
    return entry

def query_bars(symbol: str | None = None, interval: str | None = None, start: str | None = None,
               end: str | None = None, limit: int | None = None, exchange: str | None = None,
               market: str | None = None) -> pd.DataFrame:
    entries = load_overview()
    sel = [e for e in entries
           if (symbol is None or e["symbol"].upper() == str(symbol).upper())
           and (interval is None or e["interval"] == interval)
           and (exchange is None or e["exchange"].upper() == str(exchange).upper())
           and (market is None or e.get("market") == market)]
    files = [(BARS_DIR / rel).as_posix() for e in sel for rel in e.get("files", []) if (BARS_DIR / rel).exists()]
    if not files:
        return pd.DataFrame(columns=SCHEMA)
    where = ["1=1"]
    params: list = [files]
    if symbol is not None:
        where.append("upper(symbol) = ?")
        params.append(str(symbol).upper())
    if interval is not None:
        where.append("interval = ?")
        params.append(interval)
    if start:
        where.append("datetime >= ?")
        params.append(pd.Timestamp(start).to_pydatetime())
    if end:
        where.append("datetime <= ?")
        params.append(pd.Timestamp(end).to_pydatetime())
    con = duckdb.connect()
    try:
        sql = f"SELECT * FROM read_parquet(?) WHERE {' AND '.join(where)} ORDER BY datetime"
        df = con.execute(sql, params).df()
    finally:
        con.close()
    if limit and len(df) > int(limit):
        df = df.tail(int(limit)).reset_index(drop=True)
    return df


def summary() -> list[dict]:
    rows = []
    for e in load_overview():
        rows.append(dict(symbol=e.get("symbol"), exchange=e.get("exchange"), interval=e.get("interval"),
                         market=e.get("market", ""), source=e.get("source", ""), count=e.get("count", 0),
                         start=e.get("start", ""), end=e.get("end", ""),
                         coverage=(e.get("coverage") or {}).get("label", "覆盖待核对"),
                         location=e.get("location") or (
                             str(BARS_DIR / e["files"][0]) if e.get("files") else ""),
                         caliber=e.get("caliber"), version=e.get("version"),
                         digest=e.get("digest"), fetched_at=e.get("fetched_at"),
                         rejected=e.get("rejected", []),
                         rejected_count=e.get("rejected_count", 0)))
    return rows
