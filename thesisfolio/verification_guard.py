"""保护依赖价格的旧验证功能（0.4.3-06；v0.7.0 增冻结口径与同日盘中）。

只有确定性结算、且合约/基准时间/完整到期区间/价格口径全部可确认的
outcome 才标 verified 并进入可信统计。通用 record 与人工补录一律 manual；
旧记录无出处标 legacy_unknown，保留但单列。守卫不通过时返回待核对原因，
不写 outcome、不关预测，等数据补齐或日历可信后重跑 verify。
"""
from __future__ import annotations

import math
from datetime import datetime, time, timedelta
from typing import Any

import pandas as pd

from .coverage_calendar import (TradingCalendar, available_at_for,
                                calendar_for_exchange, check_coverage,
                                trading_day_for)
from .price_caliber import CaliberError, PriceCaliber, caliber_for_identity
from .symbol_identity import AmbiguousSymbolError, resolve_symbol

VERIFICATION_STATUSES = ("verified", "manual", "legacy_unknown")
LABELS = {"verified": "已验证", "manual": "人工补录·待核对",
          "legacy_unknown": "旧记录·状态无法判明", "pending_review": "待核对"}
MANUAL_REASON = "人工补录，未经确定性验证，不进入可信统计"
LEGACY_REASON = "旧记录无验证出处，状态无法判明，不进入可信统计"


def classify_outcome(row: dict | None) -> str:
    """无状态/未知状态的旧行一律 legacy_unknown，不猜成已验证。"""
    status = str((row or {}).get("verification_status") or "").strip()
    return status if status in VERIFICATION_STATUSES else "legacy_unknown"


def validate_verified_provenance(provenance: Any, prediction: dict) -> dict:
    """verified 必须带完整出处；缺一项就拒绝标已验证（不静默降级造假）。"""
    if not isinstance(provenance, dict):
        raise ValueError("标为已验证需要 provenance 出处（合约/口径/覆盖/基准与到期根）")
    ident = provenance.get("identity") or {}
    try:
        resolved = resolve_symbol(str(ident.get("symbol") or ""),
                                  market=ident.get("market"),
                                  exchange=ident.get("exchange"))
    except (ValueError, AmbiguousSymbolError) as exc:
        raise ValueError(f"provenance 合约无法确认：{exc}") from exc
    if str(prediction.get("symbol") or "").strip() not in (
            resolved.symbol, resolved.vt_symbol):
        # 预测原文可能是中文名/带前缀形式，解析后同一身份才算对上
        try:
            pred_ident = resolve_symbol(str(prediction.get("symbol") or ""))
        except (ValueError, AmbiguousSymbolError) as exc:
            raise ValueError(f"预测合约无法确认，不能标已验证：{exc}") from exc
        if pred_ident.symbol != resolved.symbol or pred_ident.exchange != resolved.exchange:
            raise ValueError("provenance 合约与预测标的不一致，不能标已验证")
    caliber = provenance.get("caliber") or {}
    try:
        cal = PriceCaliber(**{k: caliber.get(k, "") for k in
                              ("price_kind", "exchange", "currency", "unit",
                               "publisher", "channel", "adjust", "continuous_rule")})
    except (CaliberError, TypeError) as exc:
        raise ValueError(f"provenance 价格口径无法确认：{exc}") from exc
    if cal.price_kind != "close" or cal.exchange != resolved.exchange:
        raise ValueError("provenance 价格口径与合约不一致（须为该交易所收盘价）")
    coverage = provenance.get("coverage") or {}
    if coverage.get("status") != "ok":
        raise ValueError("provenance 覆盖未确认完整（coverage.status 须为 ok），不能标已验证")
    for field in ("baseline_at", "baseline_price", "end_at", "end_price"):
        if provenance.get(field) in (None, ""):
            raise ValueError(f"provenance 缺少 {field}，不能标已验证")
    for field in ("baseline_price", "end_price"):
        value = float(provenance[field])
        if not math.isfinite(value) or value <= 0:
            raise ValueError(f"provenance {field} 不是有效正价格：{value}")
    return provenance


def _parse_moment(value: Any) -> tuple[datetime | None, bool]:
    """返回 (naive Asia/Shanghai 墙钟, 是否只有日期)。"""
    if value is None or str(value).strip() == "":
        return None, False
    s = str(value).strip()
    date_only = len(s) == 10 and s[4] == "-" and s[7] == "-"
    try:
        ts = pd.Timestamp(s)
    except (ValueError, TypeError):
        return None, date_only
    if pd.isna(ts):
        return None, date_only
    if ts.tzinfo is not None:
        ts = (ts.tz_convert("UTC") + pd.Timedelta(hours=8)).tz_localize(None)
    return ts.to_pydatetime(), date_only


def _bar_available(row, *, interval: str, calendar: TradingCalendar) -> datetime:
    """根的可用时刻：优先用落盘 available_at，否则按覆盖日历推。"""
    raw = row.get("available_at") if hasattr(row, "get") else None
    if raw is not None and not (isinstance(raw, float) and math.isnan(raw)):
        ts = pd.Timestamp(raw)
        if not pd.isna(ts):
            if ts.tzinfo is not None:
                ts = (ts.tz_convert("UTC") + pd.Timedelta(hours=8)).tz_localize(None)
            return ts.to_pydatetime()
    return available_at_for(row["datetime"], interval=interval,
                            calendar=calendar).replace(tzinfo=None)


def _homogeneous(df: pd.DataFrame, column: str) -> set[str]:
    if column not in df.columns:
        return set()
    return {str(v).strip() for v in df[column].dropna().unique()
            if str(v).strip() not in ("", "nan", "None")}


def assess_prediction(prediction: dict, *, bars: pd.DataFrame | None,
                      dataset: dict | None, now: datetime,
                      calendar: TradingCalendar | None = None) -> dict:
    """守卫判定。返回 status: ready / pending（未到期）/ pending_review（待核对）。

    ready 时带 identity/caliber/coverage/baseline/end/window，供确定性结算
    与 provenance 落盘；其余带 reasons（逐项待核对原因）。
    """
    reasons: list[str] = []
    interval = str(prediction.get("interval") or "d")

    # ---- 合约身份 ----
    raw_symbol = str(prediction.get("symbol") or "").strip()
    try:
        ident = resolve_symbol(raw_symbol)
    except AmbiguousSymbolError as exc:
        return {"status": "pending_review",
                "reasons": [f"合约无法确认：{exc}；请先选定市场再验证"]}
    except ValueError as exc:
        return {"status": "pending_review",
                "reasons": [f"合约无法确认：{exc}"]}

    # ---- 基准时间 / 到期区间 ----
    baseline_at, _ = _parse_moment(prediction.get("baseline_at"))
    if baseline_at is None:
        reasons.append("基准时间无法确认：prediction.baseline_at 缺失或不可解析，"
                       "不用 created_at 冒充预测时点")
    expiry_raw, _ = _parse_moment(prediction.get("expiry"))
    # 入库时日期型到期被 normalize 成当日 00:00；旧语义包含到期日那根，
    # 故 00:00 一律按「到期日收盘」解释（并要求收盘已确认），非午夜时刻
    expiry_date_only = expiry_raw is not None and expiry_raw.time() == time(0, 0)
    if expiry_raw is None:
        reasons.append("到期时间无法确认：prediction.expiry 缺失或不可解析")
    direction = str(prediction.get("direction") or "").lower()
    if direction not in ("long", "short", "neutral"):
        reasons.append(f"方向无法确认：{prediction.get('direction')!r}")
    if reasons:
        return {"status": "pending_review", "reasons": reasons, "identity": ident}

    cal = calendar or calendar_for_exchange(ident.exchange)
    if cal.exchange.upper() != ident.exchange:
        cal = calendar_for_exchange(ident.exchange)
    # 日期型到期 = 到期日收盘；时刻型到期 = 该时刻（其后才可用的根不算）
    expiry_moment = (datetime.combine(expiry_raw.date(), cal.close_time)
                     if expiry_date_only else expiry_raw)
    if baseline_at >= expiry_moment:
        return {"status": "pending_review", "identity": ident, "reasons": [
            f"基准时间 {baseline_at:%Y-%m-%d %H:%M} 不早于到期 {expiry_moment:%Y-%m-%d %H:%M}，"
            "区间为空，无法验证"]}
    if interval == "d" and baseline_at.date() == expiry_raw.date():
        # 同日盘中判断/到期：日线收盘在判断之后才可用，用当日收盘结算
        # 会把判断前走势算进来或用到期后才知道的价格；需分钟线基准与结果
        return {"status": "pending_review", "identity": ident, "reasons": [
            "同日盘中判断/到期：只有日线时当日收盘在判断之后才可用，"
            "不能用当日收盘结算；请改用分钟线 interval 或把到期延到下一交易日"]}
    if now < expiry_moment:
        return {"status": "pending", "identity": ident, "reasons": [
            f"未到期或到期日收盘未确认：到期 {expiry_moment:%Y-%m-%d %H:%M}，"
            f"当前 {now:%Y-%m-%d %H:%M}"]}

    # ---- 行情存在性与数据集身份 ----
    if dataset is None or bars is None or bars.empty:
        return {"status": "pending_review", "identity": ident, "reasons": [
            f"缺行情：本地数据湖无 {ident.vt_symbol} {interval} 数据集，"
            "不拿同名其他市场/交易所数据冒用"]}
    df = bars.copy()
    df["datetime"] = pd.to_datetime(df["datetime"])
    if df["datetime"].dt.tz is not None:
        df["datetime"] = (df["datetime"].dt.tz_convert("UTC")
                          + pd.Timedelta(hours=8)).dt.tz_localize(None)
    df = df.sort_values("datetime").reset_index(drop=True)
    df["_available_at"] = [_bar_available(r, interval=interval, calendar=cal)
                           for _, r in df.iterrows()]
    df["_trading_day"] = [
        (pd.Timestamp(r["datetime"]).date() if interval == "d" else
         trading_day_for(r["datetime"], calendar=cal, market=ident.market))
        for _, r in df.iterrows()]

    # ---- 基准根：可用时刻不晚于基准时间（防用当日收盘冒充盘前基准） ----
    before = df[df["_available_at"] <= baseline_at]
    if before.empty:
        return {"status": "pending_review", "identity": ident, "reasons": [
            f"基准无法确认：{baseline_at:%Y-%m-%d %H:%M} 之前无已可用行情根，"
            "手填基准价无同口径行情对照"]}
    baseline_row = before.iloc[-1]
    baseline_price = float(baseline_row["close_price"])
    hand = prediction.get("baseline_price")
    if hand is not None:
        hand = float(hand)
        # 手填基准须与同口径行情根对上；容差只吸收浮点表示误差，不吸收口径差
        if not math.isfinite(hand) or abs(hand - baseline_price) > max(1e-9, abs(baseline_price) * 1e-9):
            return {"status": "pending_review", "identity": ident, "reasons": [
                f"基准价口径无法确认：手填 {hand:.6g} 与基准时点前最后一根"
                f" {baseline_row['_trading_day']} 收盘 {baseline_price:.6g} 不一致，"
                "请核对复权/合约口径或去掉手填基准价改用行情根"]}

    # ---- 到期窗口：只用基准后、到期时刻前已可用的根 ----
    window = df[(df["datetime"] > baseline_at) & (df["_available_at"] <= expiry_moment)]
    if window.empty:
        return {"status": "pending_review", "identity": ident, "reasons": [
            "缺行情：基准之后、到期之前无已可用行情根，完整到期区间无法确认"]}
    end_row = window.iloc[-1]
    # 身份/口径只核对实际结算用到的根（基准根+窗口），区间外历史换源不连坐
    used = pd.concat([baseline_row.to_frame().T, window], ignore_index=True)

    for column, expected in (("symbol", ident.symbol), ("exchange", ident.exchange),
                             ("market", ident.market), ("interval", interval)):
        seen = _homogeneous(used, column)
        if seen and {v.upper() for v in seen} != {expected.upper()}:
            reasons.append(f"行情身份不一致：数据 {column}={sorted(seen)}，"
                           f"合约要求 {expected}，不串市场结算")

    # ---- 价格口径 ----
    adj_seen = {str(v or "") for v in used["adj"].dropna().unique()} if "adj" in used.columns else set()
    if "adj" not in used.columns or len(adj_seen) != 1:
        reasons.append(f"价格口径无法确认：复权口径 adj={sorted(adj_seen) or '缺失'}，"
                       "结算区间内须单一明确")
        adj = ""
    else:
        adj = adj_seen.pop()
        if adj not in ("", "qfq", "hfq"):
            reasons.append(f"价格口径无法确认：未知复权口径 {adj!r}")
    sources = _homogeneous(used, "source")
    if len(sources) != 1:
        reasons.append(f"价格口径无法确认：实际渠道 source={sorted(sources) or '缺失'}，须单一明确")
    caliber = None
    overview_caliber = (dataset or {}).get("caliber")
    if overview_caliber:
        try:
            caliber = PriceCaliber(**{k: overview_caliber.get(k, "") for k in
                                      ("price_kind", "exchange", "currency", "unit",
                                       "publisher", "channel", "adjust", "continuous_rule")})
            if (caliber.price_kind != "close" or caliber.exchange != ident.exchange
                    or caliber.adjust != adj
                    or (len(sources) == 1 and caliber.channel not in sources)):
                reasons.append("价格口径无法确认：数据集口径与合约/复权/渠道不一致"
                               f"（{caliber.price_kind}/{caliber.exchange}/"
                               f"{caliber.adjust or '不复权'}/{caliber.channel} vs "
                               f"close/{ident.exchange}/{adj or '不复权'}/{sorted(sources)}）")
        except (CaliberError, TypeError) as exc:
            reasons.append(f"价格口径无法确认：数据集口径不完整（{exc}）")
    elif len(sources) == 1 and not reasons:
        # 旧数据集无口径记录：按身份注册表 + 实际渠道/复权派生，不猜单位
        caliber = caliber_for_identity(ident, price_kind="close",
                                       channel=next(iter(sources)), adjust=adj)
    if reasons:
        return {"status": "pending_review", "reasons": reasons, "identity": ident}

    # ---- 冻结价格口径（v0.7.0-01）：结算口径须与提交时冻结一致 ----
    frozen = prediction.get("caliber")
    if frozen is None and prediction.get("caliber_json"):
        try:
            import json as _json
            frozen = _json.loads(prediction["caliber_json"])
        except (ValueError, TypeError):
            frozen = None
    if isinstance(frozen, dict) and frozen and caliber is not None:
        actual = caliber.to_dict()
        mismatch = [f"{k}：冻结 {frozen[k]!r} vs 结算 {actual.get(k)!r}"
                    for k in ("price_kind", "adjust", "channel", "currency",
                              "unit", "exchange")
                    if k in frozen and str(frozen[k] or "") != str(actual.get(k) or "")]
        if mismatch:
            return {"status": "pending_review", "identity": ident, "reasons": [
                "价格口径与预测冻结口径不一致（" + "；".join(mismatch) +
                "），不换口径结算；请补同口径数据或新建预测"]}
    # ---- 完整到期区间覆盖（复用 03 覆盖日历） ----
    # 覆盖范围：基准根交易日 -> 到期有效交易日。时刻型到期在收盘前时，
    # 有效末日是到期根交易日（当日收盘当时未知，不要求也不使用）。
    if expiry_date_only:
        cov_end_day = expiry_raw.date()
        if cal.known:
            expected = cal.expected_days(baseline_row["_trading_day"], cov_end_day)
            if expected:
                cov_end_day = expected[-1]
        else:
            while cov_end_day.weekday() >= 5:  # 周末确定非交易日；节假日未知不猜
                cov_end_day -= timedelta(days=1)
    else:
        cov_end_day = end_row["_trading_day"]
    coverage = check_coverage(
        df[df["_trading_day"] <= cov_end_day], interval=interval,
        start=baseline_row["_trading_day"], end=cov_end_day, calendar=cal,
        exchange=ident.exchange, market=ident.market,
        now=datetime.combine(cov_end_day, time(23, 59)))
    if coverage["status"] != "ok":
        return {"status": "pending_review", "identity": ident,
                "coverage": coverage, "reasons": [
                    f"完整到期区间无法确认：{coverage['label']}；"
                    + "；".join(coverage["reasons"] or ["覆盖未确认"])]}
    # 覆盖 ok 之外再钉住末根：到期有效末日必须有根，防陈旧末根冒充到期价
    if end_row["_trading_day"] != cov_end_day:
        return {"status": "pending_review", "identity": ident,
                "coverage": coverage, "reasons": [
                    f"部分到期数据：最后可用根交易日 {end_row['_trading_day']}，"
                    f"到期应到 {cov_end_day}，不拿陈旧价格结算"]}

    for label, row in (("基准根", baseline_row), ("到期根", end_row)):
        close = float(row["close_price"])
        if not math.isfinite(close) or close <= 0:
            return {"status": "pending_review", "identity": ident, "reasons": [
                f"{label}价格无效：close={close}"]}
    provenance = {
        "identity": ident.to_dict(),
        "caliber": caliber.to_dict(),
        "coverage": {k: coverage.get(k) for k in
                     ("status", "label", "expected_count", "actual_count",
                      "missing_count", "calendar_known", "reasons")},
        "baseline_at": baseline_at.isoformat(timespec="seconds"),
        "baseline_bar_at": pd.Timestamp(baseline_row["datetime"]).isoformat(),
        "baseline_price": baseline_price,
        "expiry": expiry_moment.isoformat(timespec="seconds"),
        "end_at": pd.Timestamp(end_row["datetime"]).isoformat(),
        "end_price": float(end_row["close_price"]),
        "dataset": {k: (dataset or {}).get(k) for k in
                    ("symbol", "exchange", "interval", "market", "source",
                     "version", "digest", "fetched_at", "location")},
        "method": "deterministic_local_lake",
    }
    return {"status": "ready", "identity": ident, "caliber": caliber,
            "coverage": coverage, "baseline_at": baseline_at,
            "baseline_price": baseline_price, "expiry_moment": expiry_moment,
            "end_row": end_row, "window": window, "provenance": provenance}
