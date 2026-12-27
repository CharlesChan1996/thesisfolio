"""按交易时段检查覆盖（0.4.3-03）。

每根 K 线分别记录交易日、时间戳和可用时间：夜盘时间戳在前一晚，
交易日是下一交易日；日期型日线要到收盘后才算已知收盘。
保留来源时区，默认按 Asia/Shanghai 展示；跨市场按各自交易日历对齐。

覆盖判断不看起止两端了事：有对应市场日历时逐个期望交易日/时段核对
上市前、到期后、夜盘、节假日、停牌、盘中未完成 K 线和区间中间缺行；
日历未知时标“覆盖待核对”，不声称完整。分钟源历史不足时显示实际区间。
本模块不内置节假日表——没有可信日历来源时宁可标待核对，不虚构。
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta
from zoneinfo import ZoneInfo

import pandas as pd

DISPLAY_TIMEZONE = "Asia/Shanghai"
LABELS = {"ok": "覆盖完整", "partial": "覆盖不全",
          "unknown": "覆盖待核对", "missing": "无数据"}


@dataclass(frozen=True)
class Session:
    """一个交易时段（来源时区墙钟）。夜盘 trading_day_offset=1：
    前一晚 21:00 开盘的时段属于下一交易日。end<=start 表示跨午夜。"""
    start: time
    end: time
    trading_day_offset: int = 0


@dataclass(frozen=True)
class TradingCalendar:
    exchange: str
    timezone: str = DISPLAY_TIMEZONE
    trading_days: frozenset | None = None   # 明确交易日集合；None=日历未知
    holidays: frozenset = frozenset()
    suspensions: frozenset = frozenset()    # 停牌日（该标的）
    sessions: tuple = ()                    # 分钟线期望时段；空=时段未知
    listed_on: date | None = None
    expires_on: date | None = None
    close_time: time = time(15, 0)
    calendar_known: bool | None = None      # 节假日表是否完整可信

    @property
    def known(self) -> bool:
        if self.calendar_known is not None:
            return self.calendar_known
        return self.trading_days is not None

    def is_trading_day(self, day: date) -> bool | None:
        """True/False 为确定结论；日历未知且非周末节假日停牌时返回 None。"""
        if day in self.holidays or day in self.suspensions:
            return False
        if self.trading_days is not None:
            return day in self.trading_days
        if day.weekday() >= 5:
            return False
        return True if self.known else None

    def expected_days(self, start: date, end: date) -> list[date]:
        lo = max(start, self.listed_on) if self.listed_on else start
        hi = min(end, self.expires_on) if self.expires_on else end
        if lo > hi:
            return []
        if self.trading_days is not None:
            days = sorted(d for d in self.trading_days if lo <= d <= hi)
        else:
            days, d = [], lo
            while d <= hi:
                if d.weekday() < 5:
                    days.append(d)
                d += timedelta(days=1)
        return [d for d in days
                if d not in self.holidays and d not in self.suspensions]


def calendar_for_exchange(exchange: str, **kw) -> TradingCalendar:
    """默认日历：只知时区与收盘时刻，节假日/时段未知 -> 覆盖待核对。"""
    return TradingCalendar(exchange=str(exchange).upper(), **kw)


def _tz(name: str) -> ZoneInfo:
    return ZoneInfo(name or DISPLAY_TIMEZONE)


def to_display(ts, *, source_timezone: str = DISPLAY_TIMEZONE,
               display_timezone: str = DISPLAY_TIMEZONE) -> datetime:
    """保留来源时区解释时间戳，转换到展示时区（默认 Asia/Shanghai）。"""
    dt = pd.Timestamp(ts).to_pydatetime()
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=_tz(source_timezone))
    return dt.astimezone(_tz(display_timezone))


def _interval_minutes(interval: str) -> int | None:
    m = re.fullmatch(r"(\d+)m", str(interval))
    return int(m.group(1)) if m else None


def trading_day_for(ts, *, calendar: TradingCalendar | None = None,
                    market: str = "", source_timezone: str | None = None) -> date:
    """时间戳 -> 交易日。夜盘（21:00 起）归下一交易日，凌晨跨午夜段归当日。"""
    tz_name = source_timezone or (calendar.timezone if calendar else DISPLAY_TIMEZONE)
    local = to_display(ts, source_timezone=tz_name,
                       display_timezone=calendar.timezone if calendar else tz_name)
    if calendar and calendar.sessions:
        for sess in calendar.sessions:
            for start_day in (local.date() - timedelta(days=1), local.date()):
                begin = datetime.combine(start_day, sess.start, tzinfo=local.tzinfo)
                end_day = start_day + (timedelta(days=1) if sess.end <= sess.start
                                       else timedelta())
                finish = datetime.combine(end_day, sess.end, tzinfo=local.tzinfo)
                if begin <= local < finish:
                    td = start_day + timedelta(days=sess.trading_day_offset)
                    if sess.trading_day_offset and calendar.trading_days:
                        # 周五夜盘归下一交易日（周一），不是自然日+1 的周六
                        later = [d for d in calendar.trading_days if d >= td]
                        if later:
                            return min(later)
                    return td
    if market == "futures" or (calendar and calendar.exchange in
                               {"SHFE", "DCE", "CZCE", "CFFEX", "INE", "GFEX"}):
        if local.time() >= time(21, 0):
            nxt = local.date() + timedelta(days=1)
            if calendar and calendar.trading_days:
                later = [d for d in calendar.trading_days if d > local.date()]
                return min(later) if later else nxt
            while nxt.weekday() >= 5:  # 无日历时只跳周末，节假日不猜
                nxt += timedelta(days=1)
            return nxt
    return local.date()


def available_at_for(ts, *, interval: str, calendar: TradingCalendar | None = None,
                     source_timezone: str | None = None) -> datetime:
    """K 线可用时间：分钟线为该根结束；日期型日线为当日收盘后。"""
    tz_name = source_timezone or (calendar.timezone if calendar else DISPLAY_TIMEZONE)
    local = to_display(ts, source_timezone=tz_name, display_timezone=tz_name)
    minutes = _interval_minutes(interval)
    if minutes:
        return local + timedelta(minutes=minutes)
    close = calendar.close_time if calendar else time(15, 0)
    return datetime.combine(local.date(), close, tzinfo=local.tzinfo)


def daily_close_known(day: date, *, now: datetime,
                      calendar: TradingCalendar | None = None) -> bool:
    """日期型日线不能在收盘前当作已知收盘。"""
    tz_name = calendar.timezone if calendar else DISPLAY_TIMEZONE
    local_now = to_display(now, source_timezone=tz_name, display_timezone=tz_name)
    close = calendar.close_time if calendar else time(15, 0)
    return local_now >= datetime.combine(day, close, tzinfo=local_now.tzinfo)


def annotate_bars(df: pd.DataFrame, *, exchange: str = "", market: str = "",
                  interval: str = "d", calendar: TradingCalendar | None = None,
                  source_timezone: str = DISPLAY_TIMEZONE,
                  now: datetime | None = None) -> pd.DataFrame:
    """给每根 K 线补 trading_day / source_timezone / available_at / is_complete。

    trading_day/source_timezone/available_at 已有非空值保留（旧数据合并时
    只补缺失）；is_complete 随 now 变化，每次按可用时间重算，不保留过期值。
    """
    out = df.copy()
    cal = calendar or calendar_for_exchange(exchange)
    now_local = to_display(now or datetime.now(_tz(cal.timezone)),
                           source_timezone=cal.timezone,
                           display_timezone=cal.timezone)
    stamps = pd.to_datetime(out["datetime"])
    trading, available, complete = [], [], []
    for ts in stamps:
        td = trading_day_for(ts, calendar=cal, market=market,
                             source_timezone=source_timezone)
        if interval == "d":
            td = pd.Timestamp(ts).date()  # 日线日期本身即交易日
            avail = available_at_for(datetime.combine(td, time()), interval="d",
                                     calendar=cal, source_timezone=source_timezone)
        else:
            avail = available_at_for(ts, interval=interval, calendar=cal,
                                     source_timezone=source_timezone)
        trading.append(td.isoformat())
        available.append(avail.replace(tzinfo=None))
        complete.append(avail <= now_local)
    def _fill(col, values):
        if col in out.columns:
            old = out[col]
            out[col] = [v if (pd.isna(o) or o == "") else o
                        for o, v in zip(old, values)]
        else:
            out[col] = values
    _fill("trading_day", trading)
    _fill("source_timezone", [source_timezone] * len(out))
    _fill("available_at", available)
    out["is_complete"] = complete
    out["available_at"] = pd.to_datetime(out["available_at"])
    return out


def _parse_bars(bars) -> list[datetime]:
    if bars is None:
        return []
    if isinstance(bars, pd.DataFrame):
        if bars.empty or "datetime" not in bars.columns:
            return []
        values = bars["datetime"]
    else:
        values = list(bars)
    return sorted(pd.Timestamp(v).to_pydatetime() for v in values
                  if v is not None and not pd.isna(v))


def _expected_minute_starts(cal: TradingCalendar, days: list[date],
                            minutes: int) -> list[datetime]:
    expected = []
    for day in days:
        for sess in cal.sessions:
            start_day = day - timedelta(days=sess.trading_day_offset)
            begin = datetime.combine(start_day, sess.start)
            end_day = start_day + (timedelta(days=1) if sess.end <= sess.start
                                   else timedelta())
            finish = datetime.combine(end_day, sess.end)
            t = begin
            while t < finish:
                expected.append(t)
                t += timedelta(minutes=minutes)
    return sorted(expected)


def _cap(items: list[str], unit: str = "") -> str:
    """理由里最多列 20 项，避免长区间缺行把 overview/日志撑爆。"""
    text = "、".join(items[:20])
    return text + (f" 等共 {len(items)} {unit}".rstrip() if len(items) > 20 else "")


def check_coverage(bars, *, interval: str, start=None, end=None,
                   calendar: TradingCalendar | None = None, exchange: str = "",
                   market: str = "", now: datetime | None = None,
                   source_timezone: str = DISPLAY_TIMEZONE,
                   display_timezone: str = DISPLAY_TIMEZONE) -> dict:
    """逐交易日/时段核对覆盖。返回 status/label/actual/missing/reasons 等。"""
    cal = calendar or calendar_for_exchange(exchange)
    stamps = _parse_bars(bars)
    now_local = to_display(now or datetime.now(_tz(cal.timezone)),
                           source_timezone=cal.timezone,
                           display_timezone=cal.timezone)
    reasons: list[str] = []
    if not stamps:
        return dict(status="missing", label=LABELS["missing"], missing=[],
                    missing_count=0,
                    incomplete_bars=[], actual_start=None, actual_end=None,
                    actual_trading_days=[], expected_count=0, actual_count=0,
                    source_timezone=source_timezone,
                    display_timezone=display_timezone,
                    calendar_known=cal.known, reasons=["无数据"])
    # 统一到日历时区墙钟比较（来源时区保留在结果里）
    local = [to_display(ts, source_timezone=source_timezone,
                        display_timezone=cal.timezone).replace(tzinfo=None)
             for ts in stamps]
    req_start = pd.Timestamp(start).date() if start is not None else None
    req_end = pd.Timestamp(end).date() if end is not None else None
    bar_days = [(ts, ts.date() if interval == "d" else
                 trading_day_for(ts, calendar=cal, market=market))
                for ts in local]
    actual_days = sorted({td for _, td in bar_days})
    if req_start is None:
        req_start = actual_days[0]
    if req_end is None:
        req_end = actual_days[-1]
    # 结论只对请求区间负责：区间外的根（更宽的数据集、今日未完成根）
    # 不拖垮本次核对；actual_start/end 仍报数据集实际范围
    scoped = [(ts, td) for ts, td in bar_days if req_start <= td <= req_end]
    if cal.listed_on and req_start < cal.listed_on:
        reasons.append(f"上市前区间 {req_start}~{cal.listed_on - timedelta(days=1)} 无数据，不算缺口")
    if cal.expires_on and req_end > cal.expires_on:
        reasons.append(f"到期后区间 {cal.expires_on + timedelta(days=1)}~{req_end} 无数据，不算缺口")
    outside = sorted({td for _, td in scoped
                      if (cal.listed_on and td < cal.listed_on)
                      or (cal.expires_on and td > cal.expires_on)})
    if outside:
        reasons.append("数据超出存续期：" + "、".join(d.isoformat() for d in outside))

    minutes = _interval_minutes(interval)
    missing: list[str] = []
    expected_count = 0
    status = "ok"
    if interval == "d" or minutes is None:
        have = set(actual_days)
        # 当日收盘前/未来交易日尚不该有日线，不算缺行；已有则按未完成处理
        expected = [d for d in cal.expected_days(req_start, req_end)
                    if d in have or daily_close_known(d, now=now_local, calendar=cal)]
        expected_count = len(expected)
        missing_days = [d for d in expected if d not in have]
        if missing_days and cal.known:
            status = "partial"
            missing = [d.isoformat() for d in missing_days]
            reasons.append("区间中间缺行：" + _cap(missing, "天"))
        elif missing_days:
            # 可能是节假日/停牌，也可能是缺行，日历未知不能判
            status = "unknown"
            missing = [d.isoformat() for d in missing_days]
            reasons.append("覆盖待核对：交易日历未知，缺失日期可能是节假日、停牌或缺行："
                           + _cap(missing, "天"))
        non_trading = sorted({td for _, td in scoped
                              if cal.is_trading_day(td) is False})
        if non_trading:
            status = "partial"
            reasons.append("非交易日存在K线："
                           + _cap([d.isoformat() for d in non_trading], "天"))
    else:
        # 与期望首个交易日比（已剔上市前/节假日/周末），不与请求自然日比；
        # 夜盘时间戳在前晚、交易日在次日，按交易日比也不算不足
        expected_first = cal.expected_days(req_start, req_end)
        if expected_first and actual_days[0] > expected_first[0]:
            status = "partial"
            reasons.append(
                f"分钟源历史不足：需要 {expected_first[0]} 起，实际区间 "
                f"{local[0]:%Y-%m-%d %H:%M} ~ {local[-1]:%Y-%m-%d %H:%M}")
        if not cal.sessions:
            if status == "ok":
                status = "unknown"
            reasons.append("覆盖待核对：交易时段日历未知，分钟线中间缺口无法核对；"
                           f"实际区间 {local[0]:%Y-%m-%d %H:%M} ~ {local[-1]:%Y-%m-%d %H:%M}")
        else:
            expected_days = cal.expected_days(req_start, req_end)
            expected = _expected_minute_starts(cal, expected_days, minutes)
            # 只核对已结束的时段根，未结束的归 incomplete
            due = [t for t in expected
                   if t + timedelta(minutes=minutes) <= now_local.replace(tzinfo=None)]
            expected_count = len(due)
            have = set(local)
            missing_ts = [t for t in due if t not in have]
            if missing_ts:
                # 已有同交易日数据却缺时段根，是确定缺口；整日无数据且日历未知则待核对
                definite = [t for t in missing_ts
                            if cal.known or trading_day_for(t, calendar=cal, market=market)
                            in set(actual_days)]
                missing = [f"{t:%Y-%m-%d %H:%M:%S}" for t in missing_ts]
                if definite:
                    status = "partial"
                    reasons.append("区间中间缺行（夜盘/盘中时段）："
                                   + _cap(missing, "根"))
                elif status == "ok":
                    status = "unknown"
                    reasons.append("覆盖待核对：交易日历未知，整日缺失可能是节假日或停牌")
            extra = sorted({ts for ts, _ in scoped if ts not in set(expected)})
            if extra:
                status = "partial"
                reasons.append("交易时段外存在K线："
                               + _cap([f"{t:%Y-%m-%d %H:%M:%S}" for t in extra], "根"))

    seen, duplicates = set(), set()
    for ts, _ in scoped:
        if ts in seen:
            duplicates.add(ts)
        seen.add(ts)
    if duplicates:
        status = "partial"
        reasons.append("重复K线：" + _cap(
            [ts.date().isoformat() if interval == "d"
             else f"{ts:%Y-%m-%d %H:%M:%S}" for ts in sorted(duplicates)], "根"))

    incomplete: list[str] = []
    for ts, _ in scoped:
        avail = available_at_for(ts, interval=interval, calendar=cal)
        if avail.replace(tzinfo=None) > now_local.replace(tzinfo=None):
            incomplete.append(ts.date().isoformat() if interval == "d"
                              else f"{ts:%Y-%m-%d %H:%M:%S}")
    if incomplete:
        status = "partial"  # 未完成是确定事实，不因日历未知降为待核对
        reasons.append("盘中未完成K线（不能当作已知收盘）："
                       + _cap(sorted(set(incomplete)), "根"))
    if outside:
        status = "partial"
    fmt = "%Y-%m-%d" if interval == "d" else "%Y-%m-%d %H:%M:%S"
    return dict(
        status=status, label=LABELS[status], missing=missing,
        missing_count=len(missing),
        incomplete_bars=sorted(set(incomplete)),
        actual_start=local[0].strftime(fmt), actual_end=local[-1].strftime(fmt),
        actual_trading_days=[d.isoformat() for d in actual_days],
        # actual_count 只数请求区间内的根，与 expected_count 同口径可比
        expected_count=expected_count, actual_count=len(scoped),
        source_timezone=source_timezone, display_timezone=display_timezone,
        calendar_known=cal.known, reasons=reasons,
    )


def align_trading_days(series: dict, *, calendars: dict, start, end) -> list[dict]:
    """跨市场按各自交易日历对齐：同一交易日逐市场标 present/missing/
    not_trading_day/unknown，不用自然日硬对齐。"""
    start_d, end_d = pd.Timestamp(start).date(), pd.Timestamp(end).date()
    have: dict[str, set] = {}
    for name, bars in series.items():
        cal = calendars.get(name) or calendar_for_exchange(name)
        have[name] = {(ts.date() if ts.time() == time() else
                       trading_day_for(ts, calendar=cal))
                      for ts in _parse_bars(bars)}
    rows, day = [], start_d
    while day <= end_d:
        row = {"trading_day": day.isoformat()}
        for name in series:
            cal = calendars.get(name) or calendar_for_exchange(name)
            verdict = cal.is_trading_day(day)
            if day in have[name]:
                row[name] = "present"
            elif verdict is False:
                row[name] = "not_trading_day"
            elif verdict is None:
                row[name] = "unknown"
            else:
                row[name] = "missing"
        rows.append(row)
        day += timedelta(days=1)
    return rows
