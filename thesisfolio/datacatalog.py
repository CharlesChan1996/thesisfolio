"""数据源目录：把 AKShare 的常用接口适配为统一数据湖 schema（不依赖任何 API Key）。

市场：
  futures  期货主力连续 / 具体合约（日线全历史；分钟线为新浪近期数据）
  stock    A 股（日线全历史 + 复权；分钟线为东财近期数据）
  index    指数（日线全历史）
  etf      ETF（日线全历史 + 复权）
"""
from __future__ import annotations

import json
import os
import time
from datetime import date, datetime
from pathlib import Path

import pandas as pd

from . import datalake

ROOT = Path(__file__).resolve().parents[1]
CACHE_DIR = datalake.DATA_DIR / "cache"
DATA_SOURCES_FILE = Path(os.environ.get("THESISFOLIO_DATA_SOURCES", "")).expanduser() if os.environ.get("THESISFOLIO_DATA_SOURCES") else ROOT / "config" / "data_sources.toml"

DEFAULT_SOURCE_ORDER = {
    "d": {
        "futures": ["sina"],
        "stock": ["eastmoney", "sina"],
        "index": ["eastmoney", "sina"],
        "etf": ["eastmoney", "sina"],
    },
    "minute": {
        "futures": ["sina"],
        "stock": ["eastmoney"],
    },
}


def load_source_order(market: str, interval: str = "d") -> list[str]:
    """读取按市场配置的数据源降级顺序；缺失时使用默认顺序。"""
    section = "order" if interval == "d" else "order_minute"
    default = DEFAULT_SOURCE_ORDER["d" if interval == "d" else "minute"].get(market, [])
    try:
        import tomllib
        data = tomllib.loads(DATA_SOURCES_FILE.read_text(encoding="utf-8"))
        order = (data.get(section) or {}).get(market)
        if isinstance(order, list) and order:
            return [str(x).strip().lower() for x in order if str(x).strip()]
    except Exception:
        pass
    return list(default)

# ---------------- 常用品种/代码静态表（离线可用） ----------------
FUTURES_FALLBACK = [
    # (代码, 名称, 交易所)
    ("RB0", "螺纹钢", "SHFE"), ("HC0", "热卷", "SHFE"), ("I0", "铁矿石", "DCE"), ("JM0", "焦煤", "DCE"),
    ("J0", "焦炭", "DCE"), ("SF0", "硅铁", "CZCE"), ("SM0", "锰硅", "CZCE"), ("CU0", "沪铜", "SHFE"),
    ("AL0", "沪铝", "SHFE"), ("AO0", "氧化铝", "SHFE"), ("ZN0", "沪锌", "SHFE"), ("NI0", "沪镍", "SHFE"),
    ("SN0", "沪锡", "SHFE"), ("AU0", "黄金", "SHFE"), ("AG0", "白银", "SHFE"), ("SC0", "原油", "INE"),
    ("FU0", "燃料油", "SHFE"), ("BU0", "沥青", "SHFE"), ("RU0", "橡胶", "SHFE"), ("NR0", "20号胶", "INE"),
    ("SP0", "纸浆", "SHFE"), ("TA0", "PTA", "CZCE"), ("MA0", "甲醇", "CZCE"), ("PP0", "聚丙烯", "DCE"),
    ("EB0", "苯乙烯", "DCE"), ("EG0", "乙二醇", "DCE"), ("V0", "PVC", "DCE"), ("L0", "塑料", "DCE"),
    ("PG0", "液化气", "DCE"), ("CF0", "棉花", "CZCE"), ("SR0", "白糖", "CZCE"), ("OI0", "菜油", "CZCE"),
    ("RM0", "菜粕", "CZCE"), ("A0", "豆一", "DCE"), ("M0", "豆粕", "DCE"), ("Y0", "豆油", "DCE"),
    ("P0", "棕榈油", "DCE"), ("C0", "玉米", "DCE"), ("CS0", "淀粉", "DCE"), ("JD0", "鸡蛋", "DCE"),
    ("LH0", "生猪", "DCE"), ("AP0", "苹果", "CZCE"), ("FG0", "玻璃", "CZCE"), ("SA0", "纯碱", "CZCE"),
    ("UR0", "尿素", "CZCE"), ("PF0", "短纤", "CZCE"), ("PX0", "对二甲苯", "CZCE"), ("SH0", "烧碱", "CZCE"),
    ("LC0", "碳酸锂", "GFEX"), ("SI0", "工业硅", "GFEX"), ("PS0", "多晶硅", "GFEX"),
    ("IF0", "沪深300股指", "CFFEX"), ("IH0", "上证50股指", "CFFEX"), ("IC0", "中证500股指", "CFFEX"),
    ("IM0", "中证1000股指", "CFFEX"), ("T0", "10年期国债", "CFFEX"), ("TF0", "5年期国债", "CFFEX"),
    ("TS0", "2年期国债", "CFFEX"), ("TL0", "30年期国债", "CFFEX"),
]

INDEX_DEFAULTS = [
    ("000001", "上证指数", "SSE"), ("399001", "深证成指", "SZSE"), ("000300", "沪深300", "SSE"),
    ("000905", "中证500", "SSE"), ("000852", "中证1000", "SSE"), ("000016", "上证50", "SSE"),
    ("399006", "创业板指", "SZSE"), ("000688", "科创50", "SSE"),
]
ETF_DEFAULTS = [
    ("510300", "沪深300ETF", "SSE"), ("510050", "上证50ETF", "SSE"), ("510500", "中证500ETF", "SSE"),
    ("159915", "创业板ETF", "SZSE"), ("512100", "中证1000ETF", "SSE"), ("588000", "科创50ETF", "SSE"),
    ("518880", "黄金ETF", "SSE"), ("513100", "纳指ETF", "SSE"),
]


def _exchange_of_futures(symbol: str) -> str:
    code = "".join(c for c in symbol.upper() if c.isalpha())
    for k, v in _FUT_EX.items():
        if code in v:
            return k
    return ""


def _build_static_maps():
    fut = {}
    for code, name, ex in FUTURES_FALLBACK:
        fut.setdefault(ex, set()).add("".join(c for c in code if c.isalpha()))
    return fut


_FUT_EX = _build_static_maps()


def futures_main_list(refresh: bool = True) -> list[dict]:
    """期货主力连续列表（AKShare 实时列表优先，失败用静态表）。"""
    if refresh:
        cache = CACHE_DIR / "futures_main_list.json"
        try:
            import akshare as ak
            df = ak.futures_display_main_sina()
            out = [dict(symbol=str(r["symbol"]), name=str(r["name"]).replace("连续", ""), exchange=str(r["exchange"]).upper())
                   for _, r in df.iterrows()]
            if out:
                CACHE_DIR.mkdir(parents=True, exist_ok=True)
                cache.write_text(json.dumps(out, ensure_ascii=False), encoding="utf-8")
                return out
        except Exception:
            if cache.exists():
                try:
                    return json.loads(cache.read_text(encoding="utf-8"))
                except Exception:
                    pass
    return [dict(symbol=c, name=n, exchange=e) for c, n, e in FUTURES_FALLBACK]


def futures_exchange(symbol: str) -> str:
    sym = symbol.upper()
    for item in futures_main_list(refresh=False):
        if item["symbol"].upper() == sym:
            return item["exchange"]
    return _exchange_of_futures(sym)


def stock_exchange(symbol: str) -> str:
    s = str(symbol)
    if s.startswith(("92", "4", "8")):
        return "BSE"
    if s.startswith(("6", "5", "9")):
        return "SSE"
    if s.startswith(("0", "3", "1", "2")):
        return "SZSE"
    return "SSE"


def index_exchange(symbol: str) -> str:
    for code, _, ex in INDEX_DEFAULTS:
        if code == symbol:
            return "SSE" if ex == "CSI" else ex
    return "SSE" if symbol.startswith("000") else "SZSE"


def _ymd(s: str | date | datetime | None, default: str) -> str:
    if not s:
        return default
    if isinstance(s, (date, datetime)):
        return s.strftime("%Y%m%d")
    return str(s).replace("-", "")[:8]


def _default_end() -> str:
    return datetime.now().strftime("%Y%m%d")


FULL_HISTORY_START = "19900101"


def _default_start() -> str:
    """日线默认从最早可取日期开始，与 README 的“日线全历史”保持一致。"""
    return FULL_HISTORY_START


def _empty() -> pd.DataFrame:
    return pd.DataFrame(columns=datalake.SCHEMA)


# ---------------- 各市场取数 ----------------
def fetch_futures_daily(symbol: str, start: str | None = None, end: str | None = None) -> pd.DataFrame:
    """期货日线：主力连续用 futures_main_sina；具体合约（如 RB2510）用 futures_zh_daily_sina。"""
    import akshare as ak
    sym = symbol.upper()
    s, e = _ymd(start, _default_start()), _ymd(end, _default_end())
    if sym.endswith("0"):
        df = ak.futures_main_sina(symbol=sym, start_date=s, end_date=e)
        if df is None or not len(df):
            return _empty()
        out = pd.DataFrame({
            "datetime": pd.to_datetime(df["日期"]),
            "open_price": df["开盘价"], "high_price": df["最高价"], "low_price": df["最低价"], "close_price": df["收盘价"],
            "volume": df["成交量"], "open_interest": df["持仓量"], "turnover": 0.0,
        })
    else:
        df = ak.futures_zh_daily_sina(symbol=sym)
        if df is None or not len(df):
            return _empty()
        out = pd.DataFrame({
            "datetime": pd.to_datetime(df["date"]),
            "open_price": df["open"], "high_price": df["high"], "low_price": df["low"], "close_price": df["close"],
            "volume": df["volume"], "open_interest": df["hold"], "turnover": 0.0,
        })
    out = out[(out["datetime"] >= pd.Timestamp(s)) & (out["datetime"] <= pd.Timestamp(e))]
    out["exchange"] = futures_exchange(sym)
    out["symbol"] = sym
    out["interval"] = "d"
    out["market"] = "futures"
    out["source"] = "akshare:sina"
    out["adj"] = ""
    return datalake.normalize(out)


def fetch_futures_minute(symbol: str, period: str = "5", start: str | None = None, end: str | None = None) -> pd.DataFrame:
    """期货分钟线（新浪，近期数据；symbol 如 IF2506 或 RB0 若源站支持）。"""
    import akshare as ak
    df = ak.futures_zh_min_sina(symbol=symbol.upper(), period=str(period))
    if df is None or not len(df):
        return _empty()
    out = pd.DataFrame({
        "datetime": pd.to_datetime(df["datetime"]),
        "open_price": df["open"], "high_price": df["high"], "low_price": df["low"], "close_price": df["close"],
        "volume": df["volume"], "open_interest": df["hold"], "turnover": 0.0,
    })
    if start:
        out = out[out["datetime"] >= pd.Timestamp(start)]
    if end:
        out = out[out["datetime"] <= pd.Timestamp(end) + pd.Timedelta(days=1)]
    out["exchange"] = futures_exchange(symbol)
    out["symbol"] = symbol.upper()
    out["interval"] = f"{period}m"
    out["market"] = "futures"
    out["source"] = "akshare:sina"
    out["adj"] = ""
    return datalake.normalize(out)


def _sina_prefix(symbol: str, market: str) -> str:
    sym = str(symbol)
    if market == "index":
        return ("sh" if sym.startswith("000") else "sz") + sym
    if market == "etf":
        return ("sh" if sym.startswith("5") else "sz") + sym
    if sym.startswith(("92", "4", "8")):
        return "bj" + sym
    if sym.startswith(("6", "9")):
        return "sh" + sym
    return "sz" + sym


def fetch_stock_daily(symbol: str, start: str | None = None, end: str | None = None, adjust: str = "qfq") -> pd.DataFrame:
    import akshare as ak
    s, e = _ymd(start, _default_start()), _ymd(end, _default_end())
    requested_adjust = "" if adjust in ("", "none") else adjust
    last_err: Exception | None = None
    for provider in load_source_order("stock", "d"):
        try:
            if provider == "eastmoney":
                df = ak.stock_zh_a_hist_em(symbol=str(symbol), period="daily", start_date=s, end_date=e,
                                           adjust=requested_adjust)
                if df is None or not len(df):
                    continue
                out = pd.DataFrame({
                    "datetime": pd.to_datetime(df["日期"]),
                    "open_price": df["开盘"], "high_price": df["最高"], "low_price": df["最低"], "close_price": df["收盘"],
                    "volume": df["成交量"], "turnover": df["成交额"], "open_interest": 0.0,
                })
                actual_adjust = requested_adjust
            elif provider == "sina":
                # 新浪全历史不复权——元数据必须如实标记为不复权
                df = ak.stock_zh_a_hist_sina(symbol=_sina_prefix(symbol, "stock"))
                if df is None or not len(df):
                    continue
                out = pd.DataFrame({
                    "datetime": pd.to_datetime(df["date"]),
                    "open_price": df["open"], "high_price": df["high"], "low_price": df["low"], "close_price": df["close"],
                    "volume": df["volume"], "turnover": df.get("amount", 0.0), "open_interest": 0.0,
                })
                out = out[(out["datetime"] >= pd.Timestamp(s)) & (out["datetime"] <= pd.Timestamp(e))]
                actual_adjust = ""
            else:
                continue
            out["exchange"] = stock_exchange(symbol)
            out["symbol"] = str(symbol)
            out["interval"] = "d"
            out["market"] = "stock"
            out["source"] = f"akshare:{provider}"
            out["adj"] = actual_adjust
            return datalake.normalize(out)
        except Exception as exc:
            last_err = exc
            continue
    if last_err is not None:
        raise last_err
    return _empty()


def fetch_stock_minute(symbol: str, period: str = "5", start: str | None = None, end: str | None = None,
                       adjust: str = "qfq") -> pd.DataFrame:
    import akshare as ak
    kw = dict(symbol=str(symbol), period=str(period), adjust="" if adjust in ("", "none") else adjust)
    if start:
        kw["start_date"] = pd.Timestamp(start).strftime("%Y-%m-%d %H:%M:%S")
    if end:
        kw["end_date"] = (pd.Timestamp(end) + pd.Timedelta(days=1)).strftime("%Y-%m-%d %H:%M:%S")
    df = ak.stock_zh_a_hist_min_em(**kw)
    if df is None or not len(df):
        return _empty()
    out = pd.DataFrame({
        "datetime": pd.to_datetime(df["时间"]),
        "open_price": df["开盘"], "high_price": df["最高"], "low_price": df["最低"], "close_price": df["收盘"],
        "volume": df["成交量"], "turnover": df["成交额"], "open_interest": 0.0,
    })
    out["exchange"] = stock_exchange(symbol)
    out["symbol"] = str(symbol)
    out["interval"] = f"{period}m"
    out["market"] = "stock"
    out["source"] = "akshare:eastmoney"
    out["adj"] = adjust
    return datalake.normalize(out)


def fetch_index_daily(symbol: str, start: str | None = None, end: str | None = None) -> pd.DataFrame:
    import akshare as ak
    s, e = _ymd(start, _default_start()), _ymd(end, _default_end())
    last_err: Exception | None = None
    for provider in load_source_order("index", "d"):
        try:
            if provider == "eastmoney":
                df = ak.index_zh_hist_em(symbol=str(symbol), period="daily", start_date=s, end_date=e)
                if df is None or not len(df):
                    continue
                out = pd.DataFrame({
                    "datetime": pd.to_datetime(df["日期"]),
                    "open_price": df["开盘"], "high_price": df["最高"], "low_price": df["最低"], "close_price": df["收盘"],
                    "volume": df["成交量"], "turnover": df["成交额"], "open_interest": 0.0,
                })
            elif provider == "sina":
                df = ak.index_zh_daily_sina(symbol=_sina_prefix(symbol, "index"))
                if df is None or not len(df):
                    continue
                out = pd.DataFrame({
                    "datetime": pd.to_datetime(df["date"]),
                    "open_price": df["open"], "high_price": df["high"], "low_price": df["low"], "close_price": df["close"],
                    "volume": df["volume"], "turnover": 0.0, "open_interest": 0.0,
                })
                out = out[(out["datetime"] >= pd.Timestamp(s)) & (out["datetime"] <= pd.Timestamp(e))]
            else:
                continue
            if not len(out):
                continue
            out["exchange"] = index_exchange(symbol)
            out["symbol"] = str(symbol)
            out["interval"] = "d"
            out["market"] = "index"
            out["source"] = f"akshare:{provider}"
            out["adj"] = ""
            return datalake.normalize(out)
        except Exception as exc:
            last_err = exc
            continue
    if last_err is not None:
        raise last_err
    return _empty()


def fetch_etf_daily(symbol: str, start: str | None = None, end: str | None = None, adjust: str = "qfq") -> pd.DataFrame:
    import akshare as ak
    s, e = _ymd(start, _default_start()), _ymd(end, _default_end())
    requested_adjust = "" if adjust in ("", "none") else adjust
    last_err: Exception | None = None
    for provider in load_source_order("etf", "d"):
        try:
            if provider == "eastmoney":
                df = ak.fund_etf_hist_em(symbol=str(symbol), period="daily", start_date=s, end_date=e,
                                         adjust=requested_adjust)
                if df is None or not len(df):
                    continue
                out = pd.DataFrame({
                    "datetime": pd.to_datetime(df["日期"]),
                    "open_price": df["开盘"], "high_price": df["最高"], "low_price": df["最低"], "close_price": df["收盘"],
                    "volume": df["成交量"], "turnover": df["成交额"], "open_interest": 0.0,
                })
                actual_adjust = requested_adjust
            elif provider == "sina":
                df = ak.fund_etf_hist_sina(symbol=_sina_prefix(symbol, "etf"))
                if df is None or not len(df):
                    continue
                out = pd.DataFrame({
                    "datetime": pd.to_datetime(df["date"]),
                    "open_price": df["open"], "high_price": df["high"], "low_price": df["low"], "close_price": df["close"],
                    "volume": df["volume"], "turnover": df.get("amount", 0.0), "open_interest": 0.0,
                })
                out = out[(out["datetime"] >= pd.Timestamp(s)) & (out["datetime"] <= pd.Timestamp(e))]
                actual_adjust = ""
            else:
                continue
            if not len(out):
                continue
            out["exchange"] = "SSE" if str(symbol).startswith("5") else "SZSE"
            out["symbol"] = str(symbol)
            out["interval"] = "d"
            out["market"] = "etf"
            out["source"] = f"akshare:{provider}"
            out["adj"] = actual_adjust
            return datalake.normalize(out)
        except Exception as exc:
            last_err = exc
            continue
    if last_err is not None:
        raise last_err
    return _empty()


# ---------------- 实时行情（自选股用，多源回退） ----------------
_QUOTE_CACHE = {"ts": 0.0, "data": {}}


def _load_spot_stock(pool: dict) -> None:
    import akshare as ak
    try:
        df = ak.stock_zh_a_spot_em()
        for _, r in df.iterrows():
            code = str(r["代码"])
            pool[code] = dict(code=code, name=str(r.get("名称", "")), price=_f(r.get("最新价")),
                              change_pct=_f(r.get("涨跌幅")), change=_f(r.get("涨跌额")), source="em")
        return
    except Exception:
        pass
    try:
        df = ak.stock_zh_a_spot_sina()
        for _, r in df.iterrows():
            c = str(r["代码"])
            code = "".join(ch for ch in c if ch.isdigit())
            pool[code] = dict(code=code, name=str(r.get("名称", "")), price=_f(r.get("最新价")),
                              change_pct=_f(r.get("涨跌幅")), change=_f(r.get("涨跌额")), source="sina")
    except Exception:
        pass


def _f(v) -> float:
    try:
        return float(v)
    except Exception:
        return 0.0


def _load_spot_index(pool: dict) -> None:
    import akshare as ak
    try:
        df = ak.index_zh_spot_sina()
        for _, r in df.iterrows():
            raw = str(r["代码"])
            code = "".join(ch for ch in raw if ch.isdigit())
            pool[f"idx:{code}"] = dict(code=code, name=str(r.get("名称", "")), price=_f(r.get("最新价")),
                                       change_pct=_f(r.get("涨跌幅")), change=_f(r.get("涨跌额")), source="sina")
    except Exception:
        pass


# 000001 同时是上证指数和平安银行：裸代码按股票处理，指数需写 idx:000001
_STOCK_INDEX_COLLISIONS = {"000001"}


def _is_index_code(code: str) -> bool:
    return any(c == code for c, _, _ in INDEX_DEFAULTS) and code not in _STOCK_INDEX_COLLISIONS


def _parse_quote_code(raw: str) -> tuple[str, str, str]:
    """返回 (market, code, display)。显式前缀优先：idx:000001 / stock:000001。"""
    s = str(raw).strip()
    low = s.lower()
    if low.startswith("idx:"):
        num = s.split(":", 1)[1]
        return "index", num, s
    if low.startswith("stock:"):
        num = s.split(":", 1)[1]
        return "stock", num, s
    if s.isdigit() and len(s) == 6:
        if _is_index_code(s):
            return "index", s, s
        return "stock", s, s
    return "futures", s.upper(), s.upper()


def quotes(codes: list[str]) -> list[dict]:
    """实时/最近行情。支持：6 位数字=A股/指数，idx:代码=指数，stock:代码=A股，字母数字=期货（取数据湖最近两日）。"""
    now = time.time()
    cache_f = CACHE_DIR / "quotes_cache.json"
    cache = _QUOTE_CACHE
    if cache["ts"] and now - cache["ts"] < 15:
        pool = cache["data"]
    elif cache_f.exists() and now - cache_f.stat().st_mtime < 15:
        try:
            pool = json.loads(cache_f.read_text(encoding="utf-8"))
            cache["data"], cache["ts"] = pool, now
        except Exception:
            pool = {}
    else:
        pool = {}
        parsed = [_parse_quote_code(c) for c in codes]
        need_stock = [code for market, code, _ in parsed if market == "stock"]
        need_index = [code for market, code, _ in parsed if market == "index"]
        if need_stock:
            _load_spot_stock(pool)
        if need_index:
            _load_spot_index(pool)
        try:
            CACHE_DIR.mkdir(parents=True, exist_ok=True)
            cache_f.write_text(json.dumps(pool, ensure_ascii=False), encoding="utf-8")
        except Exception:
            pass
        cache["data"], cache["ts"] = pool, now

    out = []
    for raw in codes:
        if not str(raw).strip():
            continue
        market, code, display = _parse_quote_code(raw)
        if market == "index":
            row = pool.get(f"idx:{code}")
            out.append(dict(row, code=display) if row else _lake_quote(code, "index", display))
        elif market == "stock":
            row = pool.get(code)
            out.append(dict(row, code=display) if row else _lake_quote(code, "stock", display))
        else:
            out.append(_lake_quote(code, "futures", display))
    return out


def _lake_quote(symbol: str, market: str, display: str) -> dict:
    """数据湖最近两日日线折算涨跌幅（离线兜底）。"""
    try:
        df = datalake.query_bars(symbol=symbol, interval="d", market=market)
        if len(df) >= 1:
            last = df.iloc[-1]
            prev = df.iloc[-2] if len(df) >= 2 else last
            chg = float(last["close_price"]) - float(prev["close_price"])
            pct = chg / float(prev["close_price"]) * 100 if float(prev["close_price"]) else 0.0
            return dict(code=display, name=symbol, price=float(last["close_price"]), change=round(chg, 4),
                        change_pct=round(pct, 2), source="lake", time=str(last["datetime"])[:10])
    except Exception:
        pass
    return dict(code=display, name=symbol, price=0.0, change=0.0, change_pct=0.0, source="none")

