"""用真实结果反馈和导出（0.4.3-05）。

获取后给界面/工具同一份反馈结构：成功条数、有效首尾、缺口、真实来源、
数据位置、完整口径；chart 可直接看图，table 可直接查表，export_csv
导出带口径的 CSV。失败时 failure_feedback 保留上次成功值和原日期，
不把失败时刻冒充取得时间。

实际使用的切片（请求区间或 limit 尾部）记录版本、摘要、取得时间并
落盘到 bars/_slices/<slice_id>.json（含行值快照）：数据集后来被覆盖，
被引用的旧值仍可按 slice_id 或摘要复查。摘要只证明同一份值，
快照才答得出旧值是多少，两者都留。
"""
from __future__ import annotations

import csv
import hashlib
import io
import json
import os
import re
import uuid
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

import pandas as pd

from . import datalake
from .coverage_calendar import check_coverage

TABLE_COLUMNS = ["datetime", "trading_day", "open_price", "high_price",
                 "low_price", "close_price", "volume", "turnover",
                 "open_interest", "source", "adj", "available_at", "is_complete"]


def _now_iso(now: datetime | None = None) -> str:
    value = now or datetime.now(ZoneInfo("Asia/Shanghai"))
    if value.tzinfo is None:
        value = value.replace(tzinfo=ZoneInfo("Asia/Shanghai"))
    return value.isoformat(timespec="seconds")


def _jsonable(value):
    if value is None or (not isinstance(value, (str, bool)) and pd.isna(value)):
        return None
    if isinstance(value, pd.Timestamp):
        return value.strftime("%Y-%m-%d %H:%M:%S")
    if isinstance(value, bool):
        return value
    if hasattr(value, "item"):
        return value.item()
    return value


def table_rows(df: pd.DataFrame) -> list[dict]:
    rows = []
    for _, row in df.iterrows():
        rows.append({col: _jsonable(row.get(col)) if col in df.columns else None
                     for col in TABLE_COLUMNS})
    return rows


def chart_bars(df: pd.DataFrame) -> list[dict]:
    bars = []
    for _, row in df.iterrows():
        bars.append(dict(
            time=str(row["datetime"])[:16], date=str(row["datetime"])[:10],
            open=float(row["open_price"]), high=float(row["high_price"]),
            low=float(row["low_price"]), close=float(row["close_price"]),
            volume=_jsonable(row.get("volume"))))
    return bars


def _matching_entries(symbol, exchange, interval, market=None) -> list[dict]:
    return [e for e in datalake.load_overview()
            if str(e.get("symbol", "")).upper() == str(symbol).upper()
            and e.get("interval") == interval
            and (not exchange or str(e.get("exchange", "")).upper()
                 == str(exchange).upper())
            and (not market or e.get("market") == market)]


def _candidate_identities(entries: list[dict]) -> list[dict]:
    from .symbol_identity import resolve_symbol
    out = []
    for e in entries:
        try:
            out.append(resolve_symbol(
                e["symbol"], market=e.get("market") or None,
                exchange=e.get("exchange") or None).to_dict())
        except Exception:
            out.append(dict(symbol=e.get("symbol"), exchange=e.get("exchange"),
                            market=e.get("market", ""), name="",
                            vt_symbol=f"{e.get('symbol')}.{e.get('exchange')}"))
    return out


def select_dataset(raw, interval: str = "d", *, exchange=None,
                   market=None) -> dict:
    """把界面/工具/导出的标的输入选到唯一本地数据集（0.4.3-01 身份共用）。

    支持裸代码、vt_symbol（000001.SZSE）、stock:/idx: 前缀与自定义代码。
    本地同号多份（股票/指数）且输入未消歧时 needs_choice=True 且不选任何
    一份，绝不混读或静默取第一份；本地只有一份时选它并带回其
    exchange/market 供界面标注。"""
    from .symbol_identity import AmbiguousSymbolError, resolve_symbol
    text = str(raw or "").strip()
    symbol, identity, identity_candidates = text.upper(), None, []
    try:
        identity = resolve_symbol(text, market=market, exchange=exchange)
        symbol, exchange, market = identity.symbol, identity.exchange, identity.market
    except AmbiguousSymbolError as exc:
        identity_candidates = [c.to_dict() for c in exc.candidates]
        symbol = text.rpartition(".")[0].upper() if "." in text else text.upper()
    except ValueError:
        # 自定义/注册表外代码：只拆 vt_symbol 与市场前缀，不猜市场
        if ":" in text:
            prefix, _, rest = text.partition(":")
            market = market or {"idx": "index"}.get(prefix.lower(), prefix.lower())
            text = rest
        if "." in text:
            text, _, ex = text.rpartition(".")
            exchange = exchange or ex.upper()
        symbol = text.upper()
    entries = _matching_entries(symbol, exchange, interval, market)
    distinct = {(e.get("exchange"), e.get("market")) for e in entries}
    if len(distinct) > 1:
        return dict(symbol=symbol, exchange=exchange or "", market=market or "",
                    entry=None, needs_choice=True,
                    candidates=_candidate_identities(entries),
                    identity=identity.to_dict() if identity else None)
    if entries:
        entry = entries[0]
        return dict(symbol=entry["symbol"], exchange=entry.get("exchange", ""),
                    market=entry.get("market", ""), entry=entry,
                    needs_choice=False, candidates=[],
                    identity=identity.to_dict() if identity else None)
    return dict(symbol=symbol, exchange=exchange or "", market=market or "",
                entry=None, needs_choice=bool(identity_candidates),
                candidates=identity_candidates,
                identity=identity.to_dict() if identity else None)


def find_entry(symbol: str, exchange: str | None, interval: str) -> dict | None:
    """唯一匹配才返回；同号多份返回 None，不静默取第一份。"""
    entries = _matching_entries(symbol, exchange, interval)
    distinct = {(e.get("exchange"), e.get("market")) for e in entries}
    return entries[0] if len(distinct) == 1 else None


def _caliber(entry: dict | None, df: pd.DataFrame, symbol, exchange, interval) -> dict:
    if entry and isinstance(entry.get("caliber"), dict) \
            and entry["caliber"].get("publisher"):
        return entry["caliber"]
    # 旧数据集索引只有残缺口径：按身份/注册表补全，未知如实标 unknown
    market = (entry or {}).get("market") or (
        str(df["market"].iloc[-1]) if len(df) and "market" in df.columns else "")
    source = (entry or {}).get("source") or (
        str(df["source"].iloc[-1]) if len(df) and "source" in df.columns else "")
    adjust = (entry or {}).get("adj")
    if adjust is None:
        adjust = str(df["adj"].iloc[-1]) if len(df) and "adj" in df.columns else ""
    return datalake._full_caliber(symbol, exchange, market, source, adjust,
                                  None, None, df)


def _slice_dir() -> Path:
    return datalake.BARS_DIR / "_slices"


def record_slice(df: pd.DataFrame, *, entry: dict | None, symbol: str,
                 exchange: str, interval: str, caliber: dict,
                 requested_start=None, requested_end=None,
                 now: datetime | None = None) -> dict:
    """记录实际使用切片：版本/摘要/取得时间 + 行值快照，幂等落盘。"""
    digest = datalake.bars_digest(df)
    version = (entry or {}).get("version")
    fetched_at = (entry or {}).get("fetched_at")  # 旧数据集未知则为 None，不编
    identity = f"{symbol}|{exchange}|{interval}|{version}|{fetched_at}|{digest}"
    slice_id = hashlib.sha256(identity.encode("utf-8")).hexdigest()
    record = dict(
        slice_id=slice_id, digest=digest, version=version,
        fetched_at=fetched_at, recorded_at=_now_iso(now),
        symbol=symbol, exchange=exchange, interval=interval,
        market=(entry or {}).get("market", ""),
        source=(entry or {}).get("source", ""),
        caliber=caliber, count=int(len(df)),
        actual_start=(pd.Timestamp(df["datetime"].min()).strftime("%Y-%m-%d %H:%M:%S")
                      if len(df) else None),
        actual_end=(pd.Timestamp(df["datetime"].max()).strftime("%Y-%m-%d %H:%M:%S")
                    if len(df) else None),
        requested_start=str(requested_start)[:10] if requested_start else None,
        requested_end=str(requested_end)[:10] if requested_end else None,
        location=(entry or {}).get("location") or str(
            datalake.dataset_file(symbol, exchange, interval)),
        rows=table_rows(df),
    )
    path = _slice_dir() / f"{slice_id}.json"
    if not path.exists():
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_name(f"{slice_id}.{uuid.uuid4().hex}.tmp")
        try:
            tmp.write_text(json.dumps(record, ensure_ascii=False, indent=1),
                           encoding="utf-8")
            os.replace(tmp, path)
        except BaseException:
            tmp.unlink(missing_ok=True)
            raise
    return {k: v for k, v in record.items() if k != "rows"}


def get_slice(ref: str) -> dict | None:
    """按 slice_id 或摘要复查被引用的旧切片（含旧值）；查不到返回 None。"""
    directory = _slice_dir()
    # ref 只认 64 位十六进制摘要/id，防路径穿越读到切片目录外
    if not directory.exists() or not re.fullmatch(r"[0-9a-f]{64}", str(ref or "")):
        return None
    exact = directory / f"{ref}.json"
    if exact.exists():
        return json.loads(exact.read_text(encoding="utf-8"))
    matches = []
    for path in directory.glob("*.json"):
        try:
            record = json.loads(path.read_text(encoding="utf-8"))
        except Exception:
            continue
        if record.get("digest") == ref:
            matches.append(record)
    if not matches:
        return None
    return max(matches, key=lambda r: r.get("recorded_at") or "")


def feedback_for_dataset(symbol: str, exchange: str | None = None,
                         interval: str = "d", *, start=None, end=None,
                         limit: int | None = None, calendar=None,
                         now: datetime | None = None, record: bool = True,
                         entry: dict | None = None,
                         include_rows: bool = True) -> dict:
    """本地数据集（或其请求切片）的真实反馈。无数据时 ok=False 如实说明。

    同号多份且未给交易所消歧时 ok=False + needs_choice，不取第一份。"""
    if entry is None:
        selected = select_dataset(symbol, interval, exchange=exchange)
        if selected["needs_choice"]:
            opts = "、".join(
                f"{c['market']}:{c['symbol']}（{c.get('name') or c['exchange']}）"
                for c in selected["candidates"])
            return dict(
                ok=False, symbol=selected["symbol"], exchange=exchange or "",
                interval=interval, vt_symbol=selected["symbol"], market="",
                count=0, needs_choice=True,
                candidates=selected["candidates"],
                error=f"代码 {selected['symbol']} 有多个含义，请选择：{opts}",
                gaps=dict(status="unknown", label="覆盖待核对", missing=[],
                          missing_count=0, incomplete_bars=[], reasons=[]),
                source="", location="", slice=None)
        entry = selected["entry"]
        symbol = selected["symbol"]
        exchange = exchange or selected["exchange"]
    exchange = exchange or (entry or {}).get("exchange", "")
    if entry and not include_rows and not record and start is None \
            and end is None and limit is None:
        coverage = entry.get("coverage") or {}
        return dict(
            ok=bool(entry.get("count")), symbol=symbol, exchange=exchange,
            interval=interval, vt_symbol=f"{symbol}.{exchange}",
            market=entry.get("market", ""), count=entry.get("count"),
            dataset_count=entry.get("count"),
            received_count=entry.get("received_count"),
            accepted_count=entry.get("accepted_count"),
            rejected_count=entry.get("rejected_count", 0),
            rejected=entry.get("rejected", []),
            actual_start=entry.get("start"), actual_end=entry.get("end"),
            requested_start=None, requested_end=None,
            gaps=dict(status=coverage.get("status", "unknown"),
                      label=coverage.get("label", "覆盖待核对"),
                      missing=coverage.get("missing", []),
                      missing_count=coverage.get("missing_count",
                                                 len(coverage.get("missing", []))),
                      incomplete_bars=coverage.get("incomplete_bars", []),
                      reasons=coverage.get("reasons", [])),
            source=entry.get("source", ""),
            caliber=_caliber(entry, pd.DataFrame(), symbol, exchange, interval),
            location=entry.get("location") or (
                str(datalake.BARS_DIR / entry["files"][0])
                if entry.get("files") else ""),
            files=entry.get("files", []), version=entry.get("version"),
            digest=entry.get("digest"), fetched_at=entry.get("fetched_at"),
            slice=dict(slice_id=None, digest=entry.get("digest"),
                       version=entry.get("version"),
                       fetched_at=entry.get("fetched_at"),
                       count=entry.get("count")))
    df = datalake.query_bars(symbol=symbol, interval=interval, start=start,
                             end=end, exchange=exchange or None,
                             market=(entry or {}).get("market") or None)
    if entry and len(df) and "exchange" in df.columns:
        df = df[df["exchange"].astype(str).str.upper()
                == str(entry.get("exchange", "")).upper()].reset_index(drop=True)
    if entry and len(df) and entry.get("market") and "market" in df.columns:
        df = df[df["market"].astype(str)
                == str(entry["market"])].reset_index(drop=True)
    if limit and len(df) > int(limit):
        df = df.tail(int(limit)).reset_index(drop=True)
    caliber = _caliber(entry, df, symbol, exchange, interval)
    coverage = check_coverage(
        df, interval=interval, start=start, end=end, calendar=calendar,
        exchange=exchange, market=(entry or {}).get("market", ""), now=now)
    source = (entry or {}).get("source") or (
        str(df["source"].iloc[-1]) if len(df) and "source" in df.columns else "")
    location = (entry or {}).get("location") or (
        str(datalake.BARS_DIR / entry["files"][0])
        if entry and entry.get("files") else
        str(datalake.dataset_file(symbol, exchange, interval)))
    slice_info = None
    if len(df):
        if record:
            slice_info = record_slice(
                df, entry=entry, symbol=symbol, exchange=exchange,
                interval=interval, caliber=caliber, requested_start=start,
                requested_end=end, now=now)
        else:
            slice_info = dict(slice_id=None, digest=datalake.bars_digest(df),
                              version=(entry or {}).get("version"),
                              fetched_at=(entry or {}).get("fetched_at"),
                              count=int(len(df)))
    feedback = dict(
        ok=bool(len(df)), symbol=symbol, exchange=exchange, interval=interval,
        vt_symbol=f"{symbol}.{exchange}" if exchange else symbol,
        market=(entry or {}).get("market", ""),
        count=int(len(df)), dataset_count=(entry or {}).get("count"),
        received_count=(entry or {}).get("received_count"),
        accepted_count=(entry or {}).get("accepted_count"),
        rejected_count=(entry or {}).get("rejected_count", 0),
        rejected=(entry or {}).get("rejected", []),
        actual_start=(pd.Timestamp(df["datetime"].min()).strftime("%Y-%m-%d %H:%M:%S")
                      if len(df) else None),
        actual_end=(pd.Timestamp(df["datetime"].max()).strftime("%Y-%m-%d %H:%M:%S")
                    if len(df) else None),
        requested_start=str(start)[:10] if start else None,
        requested_end=str(end)[:10] if end else None,
        gaps=dict(status=coverage["status"], label=coverage["label"],
                  missing=coverage["missing"],
                  missing_count=coverage["missing_count"],
                  incomplete_bars=coverage["incomplete_bars"],
                  reasons=coverage["reasons"]),
        source=source, caliber=caliber, location=location,
        files=(entry or {}).get("files", []),
        version=(entry or {}).get("version"),
        digest=(entry or {}).get("digest"),
        fetched_at=(entry or {}).get("fetched_at"),
        slice=slice_info,
    )
    if include_rows:
        feedback["chart"] = dict(bars=chart_bars(df))
        feedback["table"] = dict(columns=TABLE_COLUMNS, rows=table_rows(df))
    if not len(df):
        feedback["error"] = "本地没有该数据集（或请求区间内无数据）"
    return feedback


def last_success_of(entry: dict | None) -> dict | None:
    """上次成功值快照：条数/首尾/来源/位置/版本/摘要/原取得日期。"""
    if not entry:
        return None
    return dict(
        count=entry.get("count"), actual_start=entry.get("start"),
        actual_end=entry.get("end"), source=entry.get("source", ""),
        location=entry.get("location") or (
            str(datalake.BARS_DIR / entry["files"][0]) if entry.get("files") else ""),
        caliber=entry.get("caliber"), version=entry.get("version"),
        digest=entry.get("digest"), fetched_at=entry.get("fetched_at"))


def failure_feedback(error: str, *, entry: dict | None = None,
                     symbol: str = "", exchange: str = "",
                     interval: str = "d") -> dict:
    """失败反馈：错误如实报，上次成功值和原日期原样保留。"""
    last = last_success_of(entry)
    return dict(ok=False, symbol=symbol, exchange=exchange, interval=interval,
                vt_symbol=f"{symbol}.{exchange}" if exchange else symbol,
                error=str(error), last_success=last, preserved=last is not None)


def export_csv(symbol: str, exchange: str | None = None, interval: str = "d",
               *, start=None, end=None, limit: int | None = None,
               path=None, calendar=None, now: datetime | None = None) -> dict:
    """导出带口径 CSV：# 元数据行（口径/来源/缺口/版本/摘要/取得时间）
    + 表格行。path 为空时只返回文本，不落盘。"""
    feedback = feedback_for_dataset(symbol, exchange, interval, start=start,
                                    end=end, limit=limit, calendar=calendar,
                                    now=now)
    if not feedback["ok"]:
        raise ValueError(feedback.get("error") or "无数据可导出")
    caliber = feedback["caliber"]
    slice_info = feedback["slice"] or {}
    meta = [
        ("symbol", feedback["symbol"]), ("exchange", feedback["exchange"]),
        ("interval", feedback["interval"]), ("market", feedback["market"]),
        ("price_kind", caliber.get("price_kind", "")),
        ("publisher", caliber.get("publisher", "")),
        ("channel", caliber.get("channel", "")),
        ("source", feedback["source"]),
        ("currency", caliber.get("currency", "")),
        ("unit", caliber.get("unit", "")),
        ("adjust", caliber.get("adjust", "") or "none"),
        ("continuous_rule", caliber.get("continuous_rule", "")),
        ("count", feedback["count"]),
        ("actual_start", feedback["actual_start"]),
        ("actual_end", feedback["actual_end"]),
        ("requested_start", feedback["requested_start"] or ""),
        ("requested_end", feedback["requested_end"] or ""),
        ("gaps_status", feedback["gaps"]["status"]),
        ("gaps_missing", ",".join(feedback["gaps"]["missing"])),
        ("location", feedback["location"]),
        ("version", slice_info.get("version")),
        ("digest", slice_info.get("digest", "")),
        ("dataset_digest", feedback.get("digest") or ""),
        ("slice_id", slice_info.get("slice_id", "")),
        ("fetched_at", slice_info.get("fetched_at") or ""),
        ("exported_at", _now_iso(now)),
    ]
    buffer = io.StringIO()
    for key, value in meta:
        clean = str("" if value is None else value).replace("\r", " ").replace("\n", " ")
        buffer.write(f"# {key}: {clean}\n")
    writer = csv.DictWriter(buffer, fieldnames=TABLE_COLUMNS)
    writer.writeheader()
    for row in feedback["table"]["rows"]:
        writer.writerow({col: "" if row.get(col) is None else row[col]
                         for col in TABLE_COLUMNS})
    text = buffer.getvalue()
    written = None
    if path:
        target = Path(path)
        target.parent.mkdir(parents=True, exist_ok=True)
        tmp = target.with_name(f"{target.name}.{uuid.uuid4().hex}.tmp")
        try:
            tmp.write_text(text, encoding="utf-8-sig", newline="")
            os.replace(tmp, target)
        except BaseException:
            tmp.unlink(missing_ok=True)
            raise
        written = str(target)
    return dict(path=written, csv=text, count=feedback["count"],
                actual_start=feedback["actual_start"],
                actual_end=feedback["actual_end"], source=feedback["source"],
                caliber=caliber, slice=slice_info, feedback=feedback)
