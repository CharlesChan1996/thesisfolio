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


def assess_requirement(req: dict, entries: list[dict]) -> dict:
    """返回 {status: ok|missing|partial|unsupported, reasons: [...]}。"""
    market = req.get("market", "custom")
    interval = req.get("interval", "d")
    if market == "custom":
        return dict(status="unsupported", reasons=["本地自定义数据，请用 data_import.py file 导入"])
    if market in ("index", "etf") and interval != "d":
        return dict(status="unsupported", reasons=[f"{market} 仅支持日线，不支持 {interval}"])

    existing = find_entry(entries, req["symbol"], req["exchange"], interval)
    if not existing:
        return dict(status="missing", reasons=[f"缺少 {req['vt_symbol']} {interval} 数据"])
    reasons = []
    if not _start_covered(existing.get("start", ""), req.get("start"), interval):
        reasons.append(f"起始不足：已有 {existing.get('start')}，需要 {req.get('start')}")
    if not _end_covered(existing.get("end", ""), req.get("end"), interval):
        reasons.append(f"结束不足：已有 {existing.get('end')}，需要 {req.get('end')}")
    if reasons:
        return dict(status="partial", reasons=reasons, existing=existing)
    return dict(status="ok", reasons=[], existing=existing)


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
    return manifest
