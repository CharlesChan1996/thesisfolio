"""行情页核心逻辑（0.4.5）：自选、周期聚合、事件锚点、区间引用。

纯函数、无网络：前端与 workbench_data 共用同一份口径。
- 周期只开放本地真有或可按交易时段可靠聚合的项；分时不从日线伪造。
- 盘后/非交易日事件锚在收盘之后、下个可交易时段之前，不落在蜡烛上。
- 区间引用带标的身份、周期、可见区间、时区、价格口径与数据版本。
图表库评审结论见 docs/workbench-trial.md（沿用自研离线 SVG，无第三方许可风险）。
"""
from __future__ import annotations

import re
from datetime import datetime, timedelta

TIMEZONE = "Asia/Shanghai"

# key, 标签, 聚合来源（按优先序）；None 表示只能本地真有
PERIODS = [
    ("1m", "分时", None),
    ("5m", "5分", ("1m",)),
    ("15m", "15分", ("1m", "5m")),
    ("60m", "60分", ("1m", "5m", "15m", "30m")),
    ("d", "日线", None),
    ("w", "周线", ("d",)),
    ("m", "月线", ("d",)),
]
PERIOD_LABELS = {k: label for k, label, _ in PERIODS}
_MINUTES = {"1m": 1, "5m": 5, "15m": 15, "30m": 30, "60m": 60}
# 中国市场常见时段起点（股票 9:30/13:00，期货 9:00/10:30/13:30/21:00）：
# 分钟聚合以时段起点为锚，不跨午休、夜盘与周末合并。
_SESSION_STARTS = [(9, 0), (9, 30), (10, 30), (13, 0), (13, 30), (21, 0)]


def fetch_command(symbol: str, interval: str = "d") -> str:
    """缺数据时的直接获取路径：统一取数入口，不在界面冒报成功。"""
    sym = str(symbol or "").strip()
    if interval in _MINUTES and interval != "1m":
        return f"python scripts/data_import.py fetch {sym}{_MINUTES[interval]}分钟线"
    if interval == "1m":
        return f"python scripts/data_import.py fetch {sym}1分钟线"
    return f"python scripts/data_import.py fetch {sym}"


def available_periods(local_intervals) -> list[dict]:
    local = {str(i) for i in (local_intervals or [])}
    out = []
    for key, label, sources in PERIODS:
        if key in local:
            out.append({"key": key, "label": label, "available": True,
                        "derived_from": None, "reason": ""})
            continue
        src = next((s for s in (sources or ()) if s in local), None)
        if src:
            out.append({"key": key, "label": label, "available": True,
                        "derived_from": src,
                        "reason": f"由本地{PERIOD_LABELS.get(src, src)}按交易时段聚合"})
        else:
            need = "、".join(PERIOD_LABELS.get(s, s) for s in (sources or ())) or label
            out.append({"key": key, "label": label, "available": False,
                        "derived_from": None,
                        "reason": f"本地无{need}数据，不伪造；获取后开放"})
    return out


def _parse_time(raw) -> datetime | None:
    s = str(raw or "").strip().replace("T", " ")
    s = re.sub(r"([+-]\d{2}:?\d{2}|Z)$", "", s).strip()
    for fmt in ("%Y-%m-%d %H:%M:%S", "%Y-%m-%d %H:%M", "%Y-%m-%d"):
        try:
            return datetime.strptime(s[:19] if fmt.endswith("%S") else s[:16] if "%H" in fmt else s[:10], fmt)
        except ValueError:
            continue
    return None


def _session_anchor(t: datetime) -> datetime:
    """t 所属交易时段的起点；凌晨夜盘延续锚到前一晚 21:00。"""
    starts = [t.replace(hour=h, minute=m, second=0) for h, m in _SESSION_STARTS]
    past = [s for s in starts if s <= t]
    if past:
        return max(past)
    return (t - timedelta(days=1)).replace(hour=21, minute=0, second=0)


def _merge(group: list[dict], *, time: str, date: str, incomplete: bool = False) -> dict:
    return {
        "time": time, "date": date,
        "open": group[0]["open"], "close": group[-1]["close"],
        "high": max(b["high"] for b in group), "low": min(b["low"] for b in group),
        "volume": sum(b.get("volume") or 0 for b in group),
        "turnover": sum(b.get("turnover") or 0 for b in group),
        "incomplete": incomplete, "source_bars": len(group),
    }


def aggregate_bars(bars: list[dict], target: str) -> list[dict]:
    """把原始 K 线聚合到目标周期；OHLCV 可由原始记录复算。

    w/m 以日线为源（ISO 周 / 自然月，未完结的最后一组标 incomplete）；
    5/15/60m 以分钟线为源，按交易时段起点分桶，不跨午休/夜盘/周末。
    """
    rows = [b for b in (bars or []) if _parse_time(b.get("time") or b.get("date"))]
    rows.sort(key=lambda b: str(b.get("time") or b.get("date")))
    if not rows:
        return []
    if target in ("w", "m"):
        groups: dict = {}
        order: list = []
        for b in rows:
            d = _parse_time(b.get("date") or b.get("time")).date()
            key = d.isocalendar()[:2] if target == "w" else (d.year, d.month)
            if key not in groups:
                groups[key] = []
                order.append(key)
            groups[key].append(b)
        out = []
        for i, key in enumerate(order):
            group = groups[key]
            last_date = _parse_time(group[-1].get("date") or group[-1].get("time")).date()
            if target == "w":
                period_end = last_date + timedelta(days=4 - last_date.weekday())
            else:
                nxt = (last_date.replace(day=28) + timedelta(days=4)).replace(day=1)
                period_end = nxt - timedelta(days=1)
            incomplete = i == len(order) - 1 and last_date < period_end
            out.append(_merge(group, time=str(group[-1].get("time") or last_date),
                              date=str(last_date), incomplete=incomplete))
        return out
    if target in _MINUTES and _MINUTES[target] > 1:
        step = _MINUTES[target]
        times = [_parse_time(b.get("time") or b.get("date")) for b in rows]
        diffs = [(b - a).total_seconds() / 60 for a, b in zip(times, times[1:])
                 if b > a]
        source_step = min(diffs) if diffs else 1
        gap_limit = max(10, 2 * source_step)
        groups, order = {}, []
        anchor = None
        prev_t = None
        for b, t in zip(rows, times):
            if prev_t is None or (t - prev_t).total_seconds() / 60 > gap_limit:
                # 新交易时段（午休/夜盘/周末/小节休息后）：锚到该时段起点，
                # 不与上一时段合并；段首在时段中途时对齐到最近的已知时段起点
                anchor = _session_anchor(t)
            prev_t = t
            bucket = int((t - anchor).total_seconds() // 60) // step
            key = (anchor, bucket)
            if key not in groups:
                groups[key] = []
                order.append(key)
            groups[key].append(b)
        return [_merge(groups[k], time=str(groups[k][0].get("time") or groups[k][0].get("date")),
                       date=str(groups[k][0].get("date") or "")[:10]) for k in order]
    return [dict(b) for b in rows]


def moving_average(values, period: int) -> list:
    """均线；样本不足的位置保留 None（空白），不向前填充。"""
    out = []
    total = 0.0
    vals = [float(v) for v in (values or [])]
    for i, v in enumerate(vals):
        total += v
        if i >= period:
            total -= vals[i - period]
        out.append(total / period if i >= period - 1 else None)
    return out


def anchor_events(events: list[dict], bars: list[dict], interval: str = "d") -> list[dict]:
    """把事件按真实发布时间锚到 K 线序列。

    日线：盘中（交易日 15:00 前）锚当根；盘后/非交易日锚在下一根之前
    （anchor_offset=-0.5，画在两根之间）；尚无下一根标 pending 锚在末根之后。
    分钟线：锚到发布时间之后的第一根，时段间隙（午休等）同样落在两根之间。
    事件保留 id/标题/发布时间/出处/资料版本，跨页共用同一时间。
    """
    if not bars:
        return []
    out = []
    dates = [str(b.get("date") or "")[:10] for b in bars]
    times = [_parse_time(b.get("time") or b.get("date")) for b in bars]
    for ev in events or []:
        pub = _parse_time(ev.get("published_at") or ev.get("occurred_at")
                          or ev.get("first_seen_at"))
        if pub is None:
            continue
        item = {
            "id": str(ev.get("id") or ""), "title": ev.get("title") or "",
            "published_at": str(ev.get("published_at") or ev.get("occurred_at") or ""),
            "source": ev.get("source") or "", "version": ev.get("version") or "",
            "url": ev.get("url") or "",
            "anchor_index": None, "anchor_offset": 0, "position": "",
            "pending": False, "visible": True,
        }
        if interval in ("d", "w", "m"):
            pub_date = pub.date().isoformat()
            if pub_date < dates[0]:
                item.update(visible=False, position="before_range")
                out.append(item)
                continue
            idx = next((i for i, d in enumerate(dates) if d >= pub_date), None)
            if idx is not None and dates[idx] == pub_date and interval == "d" \
                    and (pub.hour, pub.minute) > (15, 0):
                idx = idx + 1 if idx + 1 < len(bars) else None
                if idx is not None:
                    item.update(anchor_index=idx, anchor_offset=-0.5,
                                position="after_close")
                    out.append(item)
                    continue
            if idx is None:
                item.update(anchor_index=len(bars) - 1, anchor_offset=0.5,
                            position="after_close", pending=True)
            elif dates[idx] == pub_date and interval == "d" and (pub.hour, pub.minute) <= (15, 0):
                item.update(anchor_index=idx, anchor_offset=0, position="in_session")
            elif dates[idx] == pub_date and interval != "d":
                item.update(anchor_index=idx, anchor_offset=0, position="in_session")
            else:
                item.update(anchor_index=idx, anchor_offset=-0.5,
                            position="after_close" if dates[idx] > pub_date and idx > 0
                            and dates[idx - 1] < pub_date else "non_trading")
                if idx == 0:
                    item.update(visible=False, position="before_range")
        else:
            idx = next((i for i, t in enumerate(times) if t and t >= pub), None)
            if idx is None:
                item.update(anchor_index=len(bars) - 1, anchor_offset=0.5,
                            position="after_close", pending=True)
            elif idx == 0 and times[0] and pub < times[0] - timedelta(minutes=_MINUTES.get(interval, 1)):
                item.update(visible=False, position="before_range")
            else:
                gap = idx > 0 and times[idx] and times[idx - 1] and \
                    (times[idx] - times[idx - 1]) > timedelta(minutes=_MINUTES.get(interval, 1) * 2)
                item.update(anchor_index=idx,
                            anchor_offset=-0.5 if gap and pub > times[idx - 1] else 0,
                            position="between_sessions" if gap and pub > times[idx - 1]
                            else "in_session")
        out.append(item)
    return out


# ---- 自选与搜索 ----
def search_instruments(query: str, *, watchlist_codes=(), local_symbols=(),
                       limit: int = 20) -> list[dict]:
    """按代码或中文名找品种；主连与具体月份可并列，同号多市场返回全部候选。"""
    from .symbol_identity import (ETFS, FUTURES_MAIN, INDEXES, AmbiguousSymbolError,
                                  resolve_symbol)
    q = str(query or "").strip()
    if not q:
        return []
    wl = {str(c).upper() for c in watchlist_codes}
    local = {str(s).upper() for s in local_symbols}
    found: dict[tuple, dict] = {}

    def add(ident):
        key = (ident.market, ident.symbol, ident.exchange)
        if key not in found:
            d = ident.to_dict()
            d["in_watchlist"] = ident.symbol.upper() in wl or ident.vt_symbol.upper() in wl
            d["has_local_data"] = ident.symbol.upper() in local
            d["fetch_command"] = fetch_command(ident.symbol)
            prefix = {"index": "idx", "stock": "stock", "etf": "etf"}.get(ident.market)
            d["add_code"] = f"{prefix}:{ident.symbol}" if prefix else ident.symbol
            found[key] = d

    # 直接解析：代码 / 中文名 / 中文名+月份（如 豆粕2609）
    candidates = [q, q.upper()]
    m = re.fullmatch(r"(.+?)(\d{3,4})", q)
    if m:
        for code, name, _ex in FUTURES_MAIN:
            if name == m.group(1):
                candidates.append(code[:-1] + m.group(2))
    for cand in candidates:
        try:
            add(resolve_symbol(cand))
        except AmbiguousSymbolError as exc:
            for c in exc.candidates:
                add(c)
        except ValueError:
            pass
    # 注册表模糊匹配：中文名包含 / 代码前缀
    qu = q.upper()
    for table, market in ((FUTURES_MAIN, "futures"), (INDEXES, "index"), (ETFS, "etf")):
        for code, name, ex in table:
            if q in name or code.upper().startswith(qu):
                try:
                    add(resolve_symbol(code, market=market, exchange=ex))
                except ValueError:
                    pass
    return list(found.values())[:limit]


def _entry_key(entry: dict) -> str:
    code = str(entry.get("code") or entry.get("symbol") or "").upper()
    identity = entry.get("identity") if isinstance(entry.get("identity"), dict) else {}
    market = entry.get("market") or identity.get("market") or ""
    exchange = entry.get("exchange") or identity.get("exchange") or ""
    return f"{market}:{code}.{exchange}"


def watchlist_add(items: list[dict], raw: str) -> list[dict]:
    """加入自选（保留身份消歧）；未取过数据也保留所选标的。"""
    from .symbol_identity import resolve_symbol
    ident = resolve_symbol(str(raw).strip())
    out = [dict(x) for x in items]
    entry = {"code": ident.symbol, "name": ident.name, "market": ident.market,
             "exchange": ident.exchange, "identity": ident.to_dict()}
    if _entry_key(entry) not in {_entry_key(x) for x in out}:
        out.append(entry)
    return out


def watchlist_remove(items: list[dict], raw: str) -> list[dict]:
    """移出自选只改列表，不删除数据或引用。"""
    target = str(raw or "").strip().upper()
    return [dict(x) for x in items
            if str(x.get("code") or "").upper() != target
            and _entry_key(x).upper().split(":", 1)[-1] != target]


def watchlist_move(items: list[dict], raw: str, direction: int) -> list[dict]:
    out = [dict(x) for x in items]
    target = str(raw or "").strip().upper()
    idx = next((i for i, x in enumerate(out)
                if str(x.get("code") or "").upper() == target
                or _entry_key(x).upper().split(":", 1)[-1] == target), None)
    if idx is None:
        return out
    j = idx + (1 if direction > 0 else -1)
    if 0 <= j < len(out):
        out[idx], out[j] = out[j], out[idx]
    return out


# ---- 区间引用 ----
def chart_reference(*, identity: dict, interval: str, bars: list[dict],
                    price_caliber: dict | None = None, data_version=None,
                    digest: str = "") -> dict:
    """把正在看的区间交给研究：身份/周期/可见区间/时区/口径/版本/当时快照。"""
    rows = bars or []
    first, last = (rows[0], rows[-1]) if rows else ({}, {})
    return {
        "kind": "chart",
        "symbol": identity.get("symbol") or "", "exchange": identity.get("exchange") or "",
        "market": identity.get("market") or "", "name": identity.get("name") or "",
        "is_continuous": bool(identity.get("is_continuous")),
        "interval": interval, "period": PERIOD_LABELS.get(interval, interval),
        "start": str(first.get("time") or first.get("date") or ""),
        "end": str(last.get("time") or last.get("date") or ""),
        "visible_range": f"{first.get('date', '')} ~ {last.get('date', '')}" if rows else "",
        "timezone": TIMEZONE,
        "price_caliber": dict(price_caliber or {}),
        "data_version": data_version, "digest": digest or "",
        "snapshot": {
            "count": len(rows),
            "open": first.get("open"), "close": last.get("close"),
            "high": max((b["high"] for b in rows), default=None),
            "low": min((b["low"] for b in rows), default=None),
            "volume": sum(b.get("volume") or 0 for b in rows),
            "first_date": first.get("date", ""), "last_date": last.get("date", ""),
        },
    }


def validate_reference(ref: dict, *, interval: str, data_version=None,
                       symbol: str | None = None) -> list[str]:
    """切换周期/数据更新后核对引用：不一致逐项报出，不只改标签。"""
    problems = []
    if symbol and str(ref.get("symbol") or "").upper() != str(symbol).upper():
        problems.append(f"标的不一致：引用 {ref.get('symbol')}，当前 {symbol}")
    if ref.get("interval") != interval:
        problems.append(f"周期不一致：引用 {ref.get('interval')}，当前 {interval}")
    if data_version is not None and ref.get("data_version") is not None \
            and ref.get("data_version") != data_version:
        problems.append(f"数据版本已变化：引用 v{ref.get('data_version')}，当前 v{data_version}，以当时快照为准")
    return problems
