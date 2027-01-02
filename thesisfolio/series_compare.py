"""两条行情序列对照（0.6.1-01）。

纯函数、无网络：前端/workbench_data/quant_api 共用同一份口径。
- 按原始时间精确对齐（exact_time_no_fill）：休市、错时、缺口与不可见
  （available_at 晚于 visible_until）保留空白，不前填、不插值。
- 归一化指数 = 收盘 / 基期收盘 × 100，基期为首个共同时间或显式指定，
  数值含义是相对基期的涨跌幅度（无量纲，不同单位也可比）。
- 差值 = 主序列收盘 − 对照序列收盘，只在同单位、同币种、同价格口径时
  开放；缺单位/口径不一致拒绝无依据的比较（不猜换算）。
- 周期不一致拒绝混比：切换周期后由调用方用同周期两条序列重算。
基差/期限结构/内外盘等专用计算（0.6.1-02）暂缓：需要现货规格、地点、
合约月、汇率时点与费用假设等依据，当前无反复使用证据，不在此虚构。
"""
from __future__ import annotations

import csv
import io

MODES = ("normalized", "difference")
_UNKNOWN = {"", "unknown", "未知", "未标注", None}


def _caliber(series: dict) -> dict:
    cal = series.get("price_caliber") if isinstance(
        series.get("price_caliber"), dict) else {}
    return {
        "price_kind": cal.get("price_kind") or "close",
        "unit": cal.get("unit") or series.get("unit") or "",
        "currency": cal.get("currency") or series.get("currency") or "",
        "adjust": cal.get("adjust") or series.get("adjust") or "",
        "channel": cal.get("channel") or series.get("source") or "",
    }


def _meta(series: dict) -> dict:
    cal = _caliber(series)
    return {
        "symbol": series.get("symbol") or "",
        "vt_symbol": series.get("vt_symbol") or series.get("symbol") or "",
        "name": series.get("name") or series.get("symbol") or "",
        "exchange": series.get("exchange") or "",
        "market": series.get("market") or "",
        "interval": series.get("interval") or "",
        "unit": cal["unit"], "currency": cal["currency"],
        "price_caliber": cal,
        "source": series.get("source") or cal["channel"],
        "data_version": series.get("data_version"),
        "digest": series.get("digest") or "",
    }


def _key(bar: dict, interval: str) -> str:
    if interval in ("d", "w", "m"):
        return str(bar.get("trading_day") or bar.get("date")
                   or bar.get("time") or "")[:10]
    return str(bar.get("time") or bar.get("date") or "")[:16]


def _visible(bar: dict, visible_until: str | None) -> bool:
    if not visible_until:
        return True
    available = str(bar.get("available_at") or "")
    return not available or available <= str(visible_until)


def _index_bars(series: dict, interval: str,
                visible_until: str | None) -> dict[str, dict]:
    out = {}
    for bar in series.get("bars") or []:
        key = _key(bar, interval)
        if not key or bar.get("close") is None:
            continue
        if not _visible(bar, visible_until):
            continue  # 不可见保留空白，不拿未来值填
        out[key] = bar
    return out


def _refuse(reason: str, primary: dict, secondary: dict, mode: str) -> dict:
    return {"ok": False, "mode": mode, "reason": reason,
            "primary": _meta(primary), "secondary": _meta(secondary),
            "rows": []}


def compare_series(primary: dict, secondary: dict, *, mode: str = "normalized",
                   base_date: str | None = None,
                   visible_until: str | None = None) -> dict:
    """对照两条同周期序列；返回 rows + 基期/公式/缺口/引用，或拒绝原因。"""
    mode = str(mode or "normalized").strip()
    if mode not in MODES:
        return _refuse(f"未知对照方式：{mode}（可选 normalized/difference）",
                       primary, secondary, mode)
    p_interval = str(primary.get("interval") or "")
    s_interval = str(secondary.get("interval") or "")
    if not p_interval or p_interval != s_interval:
        return _refuse(
            f"周期不一致（{p_interval or '未知'} vs {s_interval or '未知'}），"
            "拒绝混比；切换周期后请用同周期两条序列重新计算",
            primary, secondary, mode)
    p_cal, s_cal = _caliber(primary), _caliber(secondary)
    if mode == "difference":
        if p_cal["unit"] in _UNKNOWN or s_cal["unit"] in _UNKNOWN:
            return _refuse("单位未标注，拒绝无依据的差值比较；"
                           "可改用归一化指数对照", primary, secondary, mode)
        if p_cal["unit"] != s_cal["unit"]:
            return _refuse(
                f"单位不一致（{p_cal['unit']} vs {s_cal['unit']}），"
                "差值无意义；可改用归一化指数对照",
                primary, secondary, mode)
        if (p_cal["currency"] in _UNKNOWN or s_cal["currency"] in _UNKNOWN
                or p_cal["currency"] != s_cal["currency"]):
            return _refuse(
                f"币种不一致或未标注（{p_cal['currency'] or '未知'} vs "
                f"{s_cal['currency'] or '未知'}），拒绝差值比较",
                primary, secondary, mode)
        if p_cal["price_kind"] != s_cal["price_kind"]:
            return _refuse(
                f"价格口径不一致（{p_cal['price_kind']} vs "
                f"{s_cal['price_kind']}），拒绝差值比较",
                primary, secondary, mode)
    p_bars = _index_bars(primary, p_interval, visible_until)
    s_bars = _index_bars(secondary, s_interval, visible_until)
    if not p_bars or not s_bars:
        empty = _meta(primary)["symbol"] if not p_bars else _meta(secondary)["symbol"]
        return _refuse(f"{empty} 本地无可用序列，无法对照；请先取数",
                       primary, secondary, mode)
    common = sorted(set(p_bars) & set(s_bars))
    if not common:
        return _refuse("两条序列没有共同时间，无法对齐对照（不前填、不插值）",
                       primary, secondary, mode)
    base_key = str(base_date)[:10 if p_interval in ("d", "w", "m") else 16] \
        if base_date else common[0]
    if base_key not in common:
        return _refuse(f"基期 {base_key} 不是两条序列的共同时间，拒绝猜测基期",
                       primary, secondary, mode)
    base_p = float(p_bars[base_key]["close"])
    base_s = float(s_bars[base_key]["close"])
    if base_p == 0 or base_s == 0:
        return _refuse("基期收盘为 0，无法归一化", primary, secondary, mode)
    rows = []
    for key in sorted(set(p_bars) | set(s_bars)):
        p_bar, s_bar = p_bars.get(key), s_bars.get(key)
        p_close = float(p_bar["close"]) if p_bar else None
        s_close = float(s_bar["close"]) if s_bar else None
        rows.append({
            "time": key, "date": key[:10],
            "trading_day": str((p_bar or s_bar or {}).get("trading_day")
                               or key[:10]),
            "primary_close": p_close, "secondary_close": s_close,
            "primary_index": (p_close / base_p * 100
                              if p_close is not None else None),
            "secondary_index": (s_close / base_s * 100
                                if s_close is not None else None),
            "difference": (p_close - s_close if mode == "difference"
                           and p_close is not None and s_close is not None
                           else None),
        })
    p_meta, s_meta = _meta(primary), _meta(secondary)
    formula = (
        f"归一化指数 = 收盘 ÷ 基期（{base_key}）收盘 × 100，"
        "数值表示相对基期的涨跌（100 为基期水平，无量纲）"
        if mode == "normalized" else
        f"差值 = {p_meta['symbol']} 收盘 − {s_meta['symbol']} 收盘"
        f"（同单位 {p_cal['unit']}、同币种 {p_cal['currency']}、"
        f"同口径 {p_cal['price_kind']}）；归一化指数同 normalized 口径，"
        f"基期 {base_key} 为 100")
    reference = {
        "kind": "chart_compare", "mode": mode, "interval": p_interval,
        "alignment": "exact_time_no_fill", "formula": formula,
        "base": {"date": base_key, "primary_close": base_p,
                 "secondary_close": base_s},
        "primary": p_meta, "secondary": s_meta,
        "visible_until": visible_until or "",
    }
    return {
        "ok": True, "mode": mode, "interval": p_interval,
        "alignment": "exact_time_no_fill",
        "alignment_label": "按原始时间精确对齐，休市/错时/缺口/不可见留空，不前填",
        "formula": formula,
        "base": reference["base"],
        "primary": p_meta, "secondary": s_meta,
        "rows": rows,
        "gaps": {
            "primary_missing": sum(1 for r in rows
                                   if r["primary_close"] is None),
            "secondary_missing": sum(1 for r in rows
                                     if r["secondary_close"] is None),
            "common": len(common),
        },
        "reference": reference,
    }


def export_csv(result: dict) -> str:
    """带口径头的对照 CSV：基期/公式/单位/版本与逐行数值可手算复核。"""
    if not result.get("ok"):
        return f"# 对照未生成：{result.get('reason') or '未知原因'}\n"
    p, s = result["primary"], result["secondary"]
    buf = io.StringIO()
    buf.write(f"# thesisfolio 两序列对照 mode={result['mode']} "
              f"interval={result['interval']} alignment={result['alignment']}\n")
    buf.write(f"# 主序列 {p['vt_symbol']} {p['name']} 单位={p['unit']} "
              f"币种={p['currency']} 来源={p['source']} "
              f"数据版本={p['data_version']} 摘要={p['digest']}\n")
    buf.write(f"# 对照序列 {s['vt_symbol']} {s['name']} 单位={s['unit']} "
              f"币种={s['currency']} 来源={s['source']} "
              f"数据版本={s['data_version']} 摘要={s['digest']}\n")
    buf.write(f"# 基期 {result['base']['date']} "
              f"主收盘={result['base']['primary_close']} "
              f"对照收盘={result['base']['secondary_close']}\n")
    buf.write(f"# 公式 {result['formula']}\n")
    writer = csv.writer(buf, lineterminator="\n")
    writer.writerow(["date", "primary_close", "secondary_close", "difference",
                     "primary_index", "secondary_index"])
    for r in result["rows"]:
        writer.writerow([
            r["date"],
            "" if r["primary_close"] is None else _fmt(r["primary_close"]),
            "" if r["secondary_close"] is None else _fmt(r["secondary_close"]),
            "" if r["difference"] is None else _fmt(r["difference"]),
            "" if r["primary_index"] is None else _fmt(r["primary_index"]),
            "" if r["secondary_index"] is None else _fmt(r["secondary_index"]),
        ])
    return buf.getvalue()


def _fmt(value: float) -> str:
    return f"{value:.10g}"
