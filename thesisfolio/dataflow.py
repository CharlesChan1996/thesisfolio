"""数据需求声明、覆盖检查与来源推断（回测/数据导入共用）。"""
from __future__ import annotations

from datetime import datetime
from typing import Any

import pandas as pd

from . import datacatalog as cat

FUTURES_EXCHANGES = {"SHFE", "DCE", "CZCE", "CFFEX", "INE", "GFEX"}
INDEX_CODES = {code for code, _, _ in cat.INDEX_DEFAULTS}
ETF_PREFIXES = ("51", "56", "58", "15", "16")


def infer_market(symbol: str, exchange: str) -> str:
    """根据 vt_symbol 推断市场；已有数据集时优先使用 overview 里的 market。"""
    ex = str(exchange).upper()
    sym = str(symbol)
    if ex in FUTURES_EXCHANGES:
        return "futures"
    if sym in INDEX_CODES:
        return "index"
    if sym.startswith(ETF_PREFIXES):
        return "etf"
    if ex in {"SSE", "SZSE", "BSE"} and sym.isdigit() and len(sym) == 6:
        return "stock"
    return "custom"


def find_entry(entries: list[dict], symbol: str, exchange: str, interval: str) -> dict | None:
    sym, ex = str(symbol).upper(), str(exchange).upper()
    for e in entries:
        if (str(e.get("symbol", "")).upper() == sym
                and str(e.get("exchange", "")).upper() == ex
                and e.get("interval") == interval):
            return e
    return None


def config_requirements(cfg: Any, entries: list[dict] | None = None) -> list[dict]:
    """把回测配置的 [data] vt_symbols/interval/start/end 转成数据需求列表。"""
    entries = entries or []
    data_section = cfg.raw.get("data", {}) if getattr(cfg, "raw", None) else {}
    override_market = data_section.get("market")
    override_adjust = data_section.get("adjust")

    reqs: list[dict] = []
    for vt_symbol in cfg.vt_symbols:
        if "." not in vt_symbol:
            raise ValueError(f"无效的 vt_symbol：{vt_symbol}（应为 RB0.SHFE 形式）")
        symbol, exchange = vt_symbol.rsplit(".", 1)
        existing = find_entry(entries, symbol, exchange, cfg.interval)
        market = (
            existing.get("market")
            if existing and existing.get("market")
            else (override_market or infer_market(symbol, exchange))
        )
        if override_adjust is not None:
            adjust = "" if override_adjust in ("", "none") else str(override_adjust)
        elif existing and "adj" in existing:
            adjust = str(existing.get("adj") or "")
        elif market in ("stock", "etf") and cfg.interval == "d":
            adjust = "qfq"
        else:
            adjust = ""
        reqs.append(dict(
            vt_symbol=vt_symbol, symbol=symbol, exchange=exchange,
            interval=cfg.interval, market=market, adjust=adjust,
            start=cfg.start, end=cfg.end,
            source_timezone="Asia/Shanghai", display_timezone="Asia/Shanghai",
        ))
    return reqs


def _date_only(value: datetime) -> bool:
    return value.hour == 0 and value.minute == 0 and value.second == 0 and value.microsecond == 0


def _start_covered(existing_start: str, requested: datetime | None, interval: str) -> bool:
    if requested is None:
        return True
    es = pd.Timestamp(existing_start)
    rs = pd.Timestamp(requested)
    if interval == "d" or _date_only(requested):
        return es.date() <= rs.date()
    return es <= rs


def _end_covered(existing_end: str, requested: datetime | None, interval: str) -> bool:
    if requested is None:
        return True
    ee = pd.Timestamp(existing_end)
    re = pd.Timestamp(requested)
    if interval == "d" or _date_only(requested):
        return ee.date() >= re.date()
    return ee >= re


def _req_now(req: dict) -> datetime:
    if req.get("now") is not None:
        return req["now"]
    from zoneinfo import ZoneInfo
    return datetime.now(ZoneInfo(req.get("source_timezone", "Asia/Shanghai")))


def _effective_range(req: dict, interval: str):
    """请求起止落到交易日：周末起止不要求周末根，今日收盘前不要求今日日线。

    有日历时按日历期望日收尾；无日历只跳周末（节假日不猜，仍可能判不足）。
    只调整日期型端点，带具体时刻的分钟请求原样保留。"""
    from datetime import timedelta
    start, end = req.get("start"), req.get("end")
    cal = req.get("calendar")
    if cal is not None and start is not None and end is not None:
        days = cal.expected_days(pd.Timestamp(start).date(),
                                 pd.Timestamp(end).date())
        if interval == "d" and days:
            from .coverage_calendar import daily_close_known
            now = _req_now(req)
            if (days[-1] >= pd.Timestamp(now).date()
                    and not daily_close_known(days[-1], now=now, calendar=cal)):
                days = days[:-1]
        if days:
            return (datetime.combine(days[0], datetime.min.time()),
                    datetime.combine(days[-1], datetime.min.time()))
    if start is not None and (interval == "d" or _date_only(start)):
        d = pd.Timestamp(start).date()
        while d.weekday() >= 5:
            d += timedelta(days=1)
        start = datetime.combine(d, datetime.min.time())
    if end is not None and (interval == "d" or _date_only(end)):
        d = pd.Timestamp(end).date()
        if interval == "d":
            from .coverage_calendar import daily_close_known
            now = _req_now(req)
            if now is not None and not daily_close_known(d, now=now, calendar=cal):
                # 仅当 end 就是今天/未来未到期时回退；历史日期收盘早已已知
                if d >= pd.Timestamp(now).date():
                    d -= timedelta(days=1)
        while d.weekday() >= 5:
            d -= timedelta(days=1)
        end = datetime.combine(d, datetime.min.time())
    return start, end


def _actual_bars(req: dict, existing: dict):
    """取实际行核对中间覆盖，返回 (bars, error)。

    数据湖的实际行只在与 existing 条目对得上（根数、起止一致）时才用，
    避免拿另一份数据集的行替这条 entry 判全；对不上退回 overview 的
    交易日摘要（仅日线可用，分钟线摘要没有时段根，不能冒充）。
    数据湖里有这条 entry 却读不出行（文件损坏/缺失）是确定故障，
    返回 error 由调用方判 partial，不吞成覆盖待核对。
    两者都没有时 bars=None——只见起止两端不能判全。"""
    from . import datalake
    lake_entry = find_entry(datalake.load_overview(), req["symbol"],
                            req["exchange"], req["interval"])
    if lake_entry is not None:
        try:
            df = datalake.query_bars(symbol=req["symbol"],
                                     exchange=req["exchange"],
                                     interval=req["interval"])
        except Exception as exc:
            return None, f"本地数据读取失败：{type(exc).__name__}: {exc}"
        if not len(df):
            return None, "本地数据读取失败：索引有记录但数据文件缺失或为空"
        same = (
            (not existing.get("count") or len(df) == existing["count"])
            and pd.Timestamp(df["datetime"].min()) == pd.Timestamp(existing.get("start"))
            and pd.Timestamp(df["datetime"].max()) == pd.Timestamp(existing.get("end")))
        if same:
            return df, None
    if req["interval"] == "d":
        days = (existing.get("coverage") or {}).get("actual_trading_days")
        return days or None, None
    return None, None


def assess_requirement(req: dict, entries: list[dict]) -> dict:
    """返回 {status: ok|missing|partial|unknown|unsupported, reasons, coverage}。

    unknown = 覆盖待核对：端点齐但中间缺口/日历无法核对，不判全（0.4.3-03）。
    req 可带 calendar / now / source_timezone 做逐交易日核对。"""
    market = req.get("market", "custom")
    interval = req.get("interval", "d")
    if market == "custom":
        return dict(status="unsupported", reasons=["本地自定义数据，请用 data_import.py file 导入"])
    if market in ("index", "etf") and interval != "d":
        return dict(status="unsupported", reasons=[f"{market} 仅支持日线，不支持 {interval}"])

    existing = find_entry(entries, req["symbol"], req["exchange"], interval)
    if not existing:
        return dict(status="missing", reasons=[f"缺少 {req['vt_symbol']} {interval} 数据"])
    eff_start, eff_end = _effective_range(req, interval)
    reasons = []
    if not _start_covered(existing.get("start", ""), eff_start, interval):
        extra = (f"；实际区间 {existing.get('start')} ~ {existing.get('end')}"
                 if interval != "d" else "")
        reasons.append(f"起始不足：已有 {existing.get('start')}，需要 {req.get('start')}{extra}")
    if not _end_covered(existing.get("end", ""), eff_end, interval):
        reasons.append(f"结束不足：已有 {existing.get('end')}，需要 {req.get('end')}")
    if reasons:
        return dict(status="partial", reasons=reasons, existing=existing,
                    coverage=existing.get("coverage"))
    if req.get("bars") is not None:
        bars, error = req["bars"], None
    else:
        bars, error = _actual_bars(req, existing)
    if error:
        return dict(status="partial", reasons=[error], existing=existing,
                    coverage=existing.get("coverage"))
    if bars is None:
        coverage = dict(status="unknown", label="覆盖待核对",
                        actual_start=existing.get("start"),
                        actual_end=existing.get("end"),
                        reasons=["只见起止两端，区间中间覆盖待核对"])
        return dict(status="unknown", reasons=coverage["reasons"],
                    existing=existing, coverage=coverage)
    from .coverage_calendar import check_coverage
    coverage = check_coverage(
        bars, interval=interval, start=eff_start, end=eff_end,
        calendar=req.get("calendar"), exchange=req["exchange"], market=market,
        now=req.get("now"),
        source_timezone=req.get("source_timezone", "Asia/Shanghai"),
        display_timezone=req.get("display_timezone", "Asia/Shanghai"))
    # 端点已覆盖但核对结论为 partial 多因中间缺行/未完成根，如实透传
    return dict(status=coverage["status"], reasons=coverage["reasons"],
                existing=existing, coverage=coverage)


def dataset_manifest(cfg: Any, entries: list[dict]) -> dict:
    """当前配置实际使用的数据湖条目，写入回测 run_meta.json 以便追溯。"""
    manifest = {}
    for vt_symbol in cfg.vt_symbols:
        if "." not in vt_symbol:
            continue
        symbol, exchange = vt_symbol.rsplit(".", 1)
        e = find_entry(entries, symbol, exchange, cfg.interval)
        if e:
            manifest[vt_symbol] = {
                k: e.get(k) for k in
                ("symbol", "exchange", "interval", "market", "source", "adj", "count", "start", "end")
            }
            cov = e.get("coverage") or {}
            manifest[vt_symbol]["coverage"] = {
                k: cov.get(k) for k in
                ("status", "label", "actual_start", "actual_end",
                 "source_timezone", "display_timezone", "calendar_known")
            } if cov else {"status": "unknown", "label": "覆盖待核对"}
    return manifest
