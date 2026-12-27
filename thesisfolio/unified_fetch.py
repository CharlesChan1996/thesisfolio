"""单个和批量取数共用一条路径（0.4.3-04）。

输入：中文名、代码、粘贴多行、已有自选条目、标的清单文件（见 parse_symbol_file）；
OHLC 数据文件仍走 scripts/data_import.py 的 import_file（旧文件导入能力保留）。
明确对象用确定性解析（symbol_identity），无模型也能取。

默认近一年日线；已有选择（自选条目的 market/interval/start/end/adjust、
selections 补选、本地数据集已有复权口径）优先于默认值，
只有冲突项（needs_choice）需要补选，其余照常进行。
先查本地（dataflow.assess_requirement），覆盖则不取数，按需补缺；
update=True 只更新已选中的项，不默认全库下载。
批量中部分成功即可查看（viewable），retry_failed 只重试失败项。

取数函数由调用方注入 fetch_fn(market, symbol, interval, start, end, adjust)
-> DataFrame（scripts/data_import.py 传它现有的 fetch），离线测试传假函数。
写入只走 datalake.write_bars，复权回退拒绝覆盖的规则与 do_import 一致。

每项带 feedback（0.4.3-05，result_feedback 结构）：成功条数、有效首尾、
缺口、真实来源、数据位置、口径、看图/查表数据与实际使用切片；
失败项保留上次成功值和原日期（last_success）。
"""
from __future__ import annotations

import csv
import re
from datetime import date, datetime, timedelta
from pathlib import Path

import pandas as pd

from . import dataflow, datalake, result_feedback
from .symbol_identity import AmbiguousSymbolError, resolve_symbol

# 粘贴文本的分隔符：换行、逗号、分号、顿号、空白
_SPLIT = re.compile(r"[\s,，;；、]+")
_INTERVAL_HINTS = [("日线", "d"), ("日K", "d"), ("日k", "d")]
_RANGE_HINTS = [  # (说法, 天数)；近一年按整年算，见 _minus_years
    ("近三年", ("years", 3)), ("最近三年", ("years", 3)), ("近3年", ("years", 3)),
    ("近两年", ("years", 2)), ("最近两年", ("years", 2)), ("近2年", ("years", 2)),
    ("近一年", ("years", 1)), ("最近一年", ("years", 1)), ("近1年", ("years", 1)),
    ("近半年", ("months", 6)), ("最近半年", ("months", 6)), ("近6个月", ("months", 6)),
    ("近三个月", ("months", 3)), ("近3个月", ("months", 3)),
    ("近一个月", ("months", 1)), ("近1个月", ("months", 1)), ("近30天", ("days", 30)),
]
SUPPORTED_INTERVALS = ("d", "1m", "5m", "15m", "30m", "60m")


def _minus_years(d: date, years: int) -> date:
    try:
        return d.replace(year=d.year - years)
    except ValueError:  # 2月29日
        return d.replace(year=d.year - years, day=28)


def _minus_months(d: date, months: int) -> date:
    y, m = divmod(d.year * 12 + d.month - 1 - months, 12)
    m += 1
    day = min(d.day, [31, 29 if y % 4 == 0 and (y % 100 != 0 or y % 400 == 0) else 28,
                      31, 30, 31, 30, 31, 31, 30, 31, 30, 31][m - 1])
    return date(y, m, day)


def _ymd(value) -> str | None:
    if value in (None, ""):
        return None
    if isinstance(value, (date, datetime)):
        return value.strftime("%Y-%m-%d")
    return pd.Timestamp(value).strftime("%Y-%m-%d")


def _phrase_hints(token: str) -> tuple[str, str | None, tuple | None]:
    """从「豆粕近一年日线」这类说法里剥出标的、周期、区间提示。"""
    s = token.strip().strip("的")
    interval = None
    m = re.search(r"(\d+)\s*分钟", s)
    if m:
        interval, s = f"{m.group(1)}m", s[: m.start()] + s[m.end():]
    for word, iv in _INTERVAL_HINTS:
        if word in s:
            interval = interval or iv
            s = s.replace(word, "")
    rng = None
    for word, spec in _RANGE_HINTS:
        if word in s:
            rng, s = spec, s.replace(word, "")
            break
    return s.strip("的 "), interval, rng


def _selection_identity(raw: str, sel) -> dict:
    """selections 补选：'stock:000001' / 'index' / {'market':..} / identity dict。"""
    if isinstance(sel, dict) and sel.get("symbol") and sel.get("exchange"):
        ident = resolve_symbol(sel["symbol"], market=sel.get("market"),
                               exchange=sel.get("exchange"))
    elif isinstance(sel, dict):
        ident = resolve_symbol(raw, market=sel.get("market"), exchange=sel.get("exchange"))
    elif ":" in str(sel) or "." in str(sel):
        ident = resolve_symbol(str(sel))
    else:  # 只给了市场，如 "stock"
        ident = resolve_symbol(raw, market=str(sel))
    return ident.to_dict()


def _one_request(raw, entry: dict, *, selections, interval, start, end, adjust,
                 today: date, source_input: str) -> dict:
    token, hint_iv, hint_range = _phrase_hints(str(raw))
    req = dict(raw=str(raw), source_input=source_input, status="ready",
               identity=None, candidates=[], error=None)
    # 优先级：本次显式参数 > 已有选择（条目字段）> 说法提示 > 默认近一年日线
    req["interval"] = interval or entry.get("interval") or hint_iv or "d"
    end_d = _ymd(end) or _ymd(entry.get("end")) or today.strftime("%Y-%m-%d")
    start_d = _ymd(start) or _ymd(entry.get("start"))
    req["explicit_start"] = bool(start_d)
    if not start_d:
        kind, n = hint_range or ("years", 1)
        end_date = date.fromisoformat(end_d)
        start_d = (_minus_years(end_date, n) if kind == "years"
                   else _minus_months(end_date, n) if kind == "months"
                   else end_date - timedelta(days=n)).strftime("%Y-%m-%d")
    req["start"], req["end"] = start_d, end_d
    if req["interval"] not in SUPPORTED_INTERVALS:
        req.update(status="error",
                   error=f"不支持的周期：{req['interval']}（支持 {'/'.join(SUPPORTED_INTERVALS)}）")
        return req
    if start_d > end_d:
        req.update(status="error", error=f"起始 {start_d} 晚于结束 {end_d}")
        return req
    adj = adjust if adjust is not None else entry.get("adjust", entry.get("adj"))
    req["adjust"] = None if adj is None else ("" if adj == "none" else str(adj))

    if not token:
        req.update(status="error", error="空输入")
        return req
    sel = (selections or {}).get(str(raw)) or (selections or {}).get(token)
    try:
        if sel is not None:
            req["identity"] = _selection_identity(token, sel)
        elif isinstance(entry.get("identity"), dict) and entry["identity"].get("symbol"):
            ident = entry["identity"]
            req["identity"] = resolve_symbol(
                ident["symbol"], market=ident.get("market"),
                exchange=ident.get("exchange")).to_dict()
        else:
            req["identity"] = resolve_symbol(
                token, market=entry.get("market"),
                exchange=entry.get("exchange")).to_dict()
    except AmbiguousSymbolError as exc:
        req.update(status="needs_choice",
                   candidates=[c.to_dict() for c in exc.candidates],
                   error=str(exc))
    except ValueError as exc:
        req.update(status="error", error=str(exc))
    return req


def parse_requests(inputs=None, *, watchlist=None, selections=None, interval=None,
                   start=None, end=None, adjust=None, today=None) -> list[dict]:
    """把各种输入统一解析成请求列表；冲突/未知只标状态，不阻断其它项。

    inputs: str（单项或粘贴多行）| list[str|dict]；watchlist: 已有自选条目列表，
    条目的 market/identity 即已有选择，冲突代码不再补选。
    """
    today = today or date.today()
    items: list[tuple[object, dict, str]] = []
    if isinstance(inputs, str):
        items += [(t, {}, "text") for t in _SPLIT.split(inputs) if t.strip()]
    elif inputs:
        for it in inputs:
            if isinstance(it, dict):
                items.append((it.get("code") or it.get("symbol") or it.get("name") or "",
                              it, "entry"))
            else:
                items += [(t, {}, "text") for t in _SPLIT.split(str(it)) if t.strip()]
    for entry in watchlist or []:
        if isinstance(entry, dict):
            items.append((entry.get("code") or entry.get("symbol") or entry.get("name") or "",
                          entry, "watchlist"))
        else:
            items.append((str(entry), {}, "watchlist"))

    reqs, seen = [], set()
    for raw, entry, src in items:
        req = _one_request(raw, entry, selections=selections, interval=interval,
                           start=start, end=end, adjust=adjust, today=today,
                           source_input=src)
        key = ((req["identity"]["vt_symbol"], req["interval"])
               if req["status"] == "ready" else (req["status"], req["raw"]))
        if key in seen:
            continue
        seen.add(key)
        reqs.append(req)
    return reqs


# ---------------- 文件输入 ----------------
_CODE_COLS = ("code", "symbol", "代码", "标的", "名称", "name")
_OHLC_COLS = {"open", "close", "开盘", "开盘价", "收盘", "收盘价"}
_DATE_COLS = {"date", "datetime", "time", "timestamp", "日期", "时间", "交易日期"}


def _file_header(path: Path) -> list[str]:
    if path.suffix.lower() in (".xlsx", ".xls"):
        return [str(c).strip() for c in pd.read_excel(path, nrows=0).columns]
    first = path.read_text(encoding="utf-8-sig", errors="replace").splitlines()
    if not first:
        return []
    return [c.strip() for c in re.split(r"[,\t;，]", first[0])]


def is_ohlc_file(path) -> bool:
    """OHLC 数据文件（走旧 import_file）还是标的清单文件（走统一取数）。"""
    cols = {c.lower() for c in _file_header(Path(path))}
    return bool(cols & _OHLC_COLS) and bool(cols & _DATE_COLS)


def parse_symbol_file(path) -> list[str]:
    """标的清单文件 -> 输入项列表。txt 每行一项；csv/xlsx 取 code/代码/名称列，
    无表头列名时取第一列。"""
    p = Path(path)
    if p.suffix.lower() in (".xlsx", ".xls"):
        df = pd.read_excel(p, dtype=str)
        col = next((c for c in df.columns if str(c).strip().lower() in _CODE_COLS),
                   df.columns[0] if len(df.columns) else None)
        return [str(v).strip() for v in df[col].dropna() if str(v).strip()] if col else []
    text = p.read_text(encoding="utf-8-sig", errors="replace")
    lines = [ln.strip() for ln in text.splitlines()
             if ln.strip() and not ln.strip().startswith("#")]
    if not lines:
        return []
    delim = "\t" if "\t" in lines[0] else (";" if ";" in lines[0] else ",")
    rows = [r for r in csv.reader(lines, delimiter=delim) if any(c.strip() for c in r)]
    header = [c.strip().lower() for c in rows[0]]
    col = next((i for i, h in enumerate(header) if h in _CODE_COLS), None)
    if col is not None:
        return [r[col].strip() for r in rows[1:] if len(r) > col and r[col].strip()]
    if len(rows[0]) == 1:  # 无表头单列清单，每行一项（可含中文名/说法）
        return [r[0].strip() for r in rows]
    return [r[0].strip() for r in rows[1:]]  # 多列无已知表头：跳过表头取第一列


# ---------------- 取数（先本地、按需补缺、只更新已选） ----------------
def _resolve_adjust(req: dict, existing: dict | None) -> str:
    if req.get("adjust") is not None:
        return req["adjust"]
    if existing and "adj" in existing:  # 已有数据集口径优先
        return str(existing.get("adj") or "")
    ident = req["identity"]
    return "qfq" if ident["market"] in ("stock", "etf") and req["interval"] == "d" else ""


def _fetch_one(req: dict, fetch_fn, *, update: bool) -> dict:
    ident = req["identity"]
    symbol, exchange, market = ident["symbol"], ident["exchange"], ident["market"]
    interval = req["interval"]
    entries = datalake.load_overview()
    existing = dataflow.find_entry(entries, symbol, exchange, interval)
    adjust = _resolve_adjust(req, existing)
    item = {**req, "adjust": adjust, "ok": False, "action": "fetch"}
    assess = dataflow.assess_requirement(
        dict(vt_symbol=ident["vt_symbol"], symbol=symbol, exchange=exchange,
             interval=interval, market=market, adjust=adjust,
             start=datetime.fromisoformat(req["start"]),
             end=datetime.fromisoformat(req["end"])), entries)
    if assess["status"] == "unsupported":
        error = "; ".join(assess["reasons"])
        feedback = result_feedback.failure_feedback(
            error, entry=existing, symbol=symbol, exchange=exchange,
            interval=interval)
        return {**item, "action": "error", "error": error,
                "feedback": feedback, "last_success": feedback["last_success"]}
    if assess["status"] in ("ok", "unknown") and not update:
        e = assess["existing"]  # 先查本地：已覆盖（或覆盖待核对）不取数
        feedback = result_feedback.feedback_for_dataset(
            symbol, exchange, interval, start=req["start"], end=req["end"],
            entry=e)
        return {**item, "ok": True, "action": "local",
                "coverage_status": assess["status"], "feedback": feedback,
                **{k: e.get(k) for k in ("count", "start", "end", "source")}}

    fetch_start, fetch_end = req["start"], req["end"]
    if existing and assess["status"] == "partial" and not update:
        # 与 ensure_config 同口径：起始不足从请求起点补；复权从已有起点全量
        # 重取；不复权只缺末端时补末端窗口合并
        if str(existing["start"])[:10] > req["start"]:
            fetch_start = req["start"]
        elif adjust:
            fetch_start = str(existing["start"])[:10]
        elif interval == "d":
            fetch_start = (pd.Timestamp(existing["end"])
                           - pd.Timedelta(days=2)).strftime("%Y-%m-%d")
        else:
            fetch_start = None
    elif existing and update and not req.get("explicit_start"):
        # 与 do_update 同口径：复权全量重取替换；不复权日线末端窗口；分钟线取近期
        if adjust:
            fetch_start = str(existing["start"])[:10]
        elif interval == "d":
            fetch_start = (pd.Timestamp(existing["end"])
                           - pd.Timedelta(days=5)).strftime("%Y-%m-%d")
        else:
            fetch_start = None

    if adjust and existing:
        # 复权写入是全量替换：取数起点不得晚于已有起点，否则静默截断历史；
        # 想只要子区间请用旧 import --replace 明确表达
        existing_start = str(existing["start"])[:10]
        if fetch_start is None or fetch_start > existing_start:
            fetch_start = existing_start
    df = fetch_fn(market, symbol, interval, fetch_start, fetch_end, adjust)
    if df is None or not len(df):
        error = "empty: 数据源没有返回数据"
        feedback = result_feedback.failure_feedback(
            error, entry=existing, symbol=symbol, exchange=exchange,
            interval=interval)
        return {**item, "error": error, "feedback": feedback,
                "last_success": feedback["last_success"]}
    actual_adj = str(df["adj"].iloc[0]) if "adj" in df.columns and len(df) else adjust
    if adjust and actual_adj != adjust:
        existing_adj = datalake.dataset_adjust(symbol, exchange, interval)
        if existing_adj:  # 回退改口径时拒绝覆盖已有复权数据（同 do_import）
            error = f"adjust fallback: {adjust}->none，拒绝覆盖已有复权数据"
            feedback = result_feedback.failure_feedback(
                error, entry=existing, symbol=symbol, exchange=exchange,
                interval=interval)
            return {**item, "error": error, "feedback": feedback,
                    "last_success": feedback["last_success"]}
    source = str(df["source"].iloc[0]) if "source" in df.columns and len(df) else "akshare"
    entry = datalake.write_bars(
        df, symbol=symbol, exchange=exchange, interval=interval, market=market,
        source=source, adjust=actual_adj,
        replace=bool(adjust and actual_adj == adjust))
    feedback = result_feedback.feedback_for_dataset(
        symbol, exchange, interval, start=req["start"], end=req["end"],
        entry=entry)
    return {**item, "ok": True, "action": "update" if update else "fetch",
            "coverage_status": (entry.get("coverage") or {}).get("status"),
            "feedback": feedback,
            "received_count": entry.get("received_count"),
            "accepted_count": entry.get("accepted_count"),
            "rejected_count": entry.get("rejected_count", 0),
            "rejected": entry.get("rejected", []),
            **{k: entry.get(k) for k in ("count", "start", "end", "source")}}


def fetch_requests(requests: list[dict], fetch_fn, *, update: bool = False) -> dict:
    """逐项取数，单项失败不影响其它项。部分成功即可查看。"""
    items = []
    for req in requests:
        if req["status"] != "ready":
            feedback = result_feedback.failure_feedback(
                req.get("error") or req["status"], symbol=req["raw"],
                interval=req["interval"])
            items.append({**req, "ok": False, "action": req["status"],
                          "feedback": feedback, "last_success": None})
            continue
        try:
            items.append(_fetch_one(req, fetch_fn, update=update))
        except Exception as exc:  # 单项失败不拖垮整批，保留上次成功值/原日期
            ident = req.get("identity") or {}
            entry = result_feedback.find_entry(
                ident.get("symbol", ""), ident.get("exchange"), req["interval"]) \
                if ident else None
            error = f"{type(exc).__name__}: {exc}"
            feedback = result_feedback.failure_feedback(
                error, entry=entry, symbol=ident.get("symbol", ""),
                exchange=ident.get("exchange", ""), interval=req["interval"])
            item = {**req, "ok": False, "action": "fetch", "error": error,
                    "feedback": feedback,
                    "last_success": feedback["last_success"]}
            if isinstance(exc, datalake.BarsRejectedError):
                item.update(received_count=exc.received_count,
                            rejected_count=exc.rejected_count,
                            rejected=exc.rejected)
            items.append(item)
    return _summarize(items)


def _summarize(items: list[dict]) -> dict:
    ok = [i for i in items if i.get("ok")]
    return dict(
        items=items, ok=len(ok), viewable=bool(ok),
        # failed 只放可重试的取数失败；不支持/解析错误重试也不会变，归 errors
        failed=[i for i in items if not i.get("ok") and i["status"] == "ready"
                and i.get("action") != "error"],
        needs_choice=[i for i in items if i["status"] == "needs_choice"],
        errors=[i for i in items if i["status"] == "error" or i.get("action") == "error"],
    )


def fetch_inputs(inputs=None, fetch_fn=None, *, watchlist=None, selections=None,
                 interval=None, start=None, end=None, adjust=None, today=None,
                 update: bool = False) -> dict:
    """单个与批量共用入口：解析 + 取数。fetch_fn 必填（调用方注入真实/假取数）。"""
    if fetch_fn is None:
        raise ValueError("fetch_fn 必填：传 scripts/data_import.py 的 fetch 或测试假函数")
    reqs = parse_requests(inputs, watchlist=watchlist, selections=selections,
                          interval=interval, start=start, end=end,
                          adjust=adjust, today=today)
    return fetch_requests(reqs, fetch_fn, update=update)


def retry_failed(result: dict, fetch_fn, *, selections=None, today=None,
                 update: bool = False) -> dict:
    """只重试失败项；needs_choice 给了补选才一并重试，已成功项不重取。"""
    reqs = []
    for item in result.get("failed", []):
        reqs.append({k: item.get(k) for k in
                     ("raw", "source_input", "status", "identity", "candidates",
                      "error", "interval", "start", "end", "adjust", "explicit_start")})
    for item in result.get("needs_choice", []):
        if selections and (item["raw"] in selections):
            reqs += parse_requests(item["raw"], selections=selections,
                                   interval=item["interval"], start=item["start"],
                                   end=item["end"], adjust=item.get("adjust"),
                                   today=today)
    return fetch_requests(reqs, fetch_fn, update=update)
