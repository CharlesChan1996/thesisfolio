"""统一标的身份（0.4.3-01）：市场、交易所、品种、主连/具体合约共同确定对象。

研究、行情、数据、验证器、导出共用 resolve_symbol 的结果。
不再仅凭 endswith("0") 判断主连（须命中品种注册表），
不再仅按六位代码推断市场（须命中注册表或明确的股票代码段规则）；
000001 这类多市场同号代码抛 AmbiguousSymbolError，要求用户选择。
"""
from __future__ import annotations

import re
from dataclasses import asdict, dataclass

# ---------------- 常用品种/代码静态表（离线可用） ----------------
FUTURES_MAIN = [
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

INDEXES = [
    ("000001", "上证指数", "SSE"), ("399001", "深证成指", "SZSE"), ("000300", "沪深300", "SSE"),
    ("000905", "中证500", "SSE"), ("000852", "中证1000", "SSE"), ("000016", "上证50", "SSE"),
    ("399006", "创业板指", "SZSE"), ("000688", "科创50", "SSE"),
]
ETFS = [
    ("510300", "沪深300ETF", "SSE"), ("510050", "上证50ETF", "SSE"), ("510500", "中证500ETF", "SSE"),
    ("159915", "创业板ETF", "SZSE"), ("512100", "中证1000ETF", "SSE"), ("588000", "科创50ETF", "SSE"),
    ("518880", "黄金ETF", "SSE"), ("513100", "纳指ETF", "SSE"),
]


# 注册表外但已知的期货品种（具体合约解析用，如 EC2410 集运指数，INE）
EXTRA_FUTURES_PRODUCTS = [("EC", "集运指数", "INE")]

# 同号多市场：裸代码必须让用户选择，显式前缀 idx:/stock: 或 market 参数消歧
COLLISIONS = {
    "000001": [
        ("index", "SSE", "上证指数"),
        ("stock", "SZSE", "平安银行"),
    ],
}

# A股代码段规则（交易所公开编码段，非任意六位推断）
_STOCK_SEGMENTS = [
    (("600", "601", "603", "605", "688", "689"), "SSE"),
    (("000", "001", "002", "003", "300", "301"), "SZSE"),
    (("920", "43", "83", "87", "88"), "BSE"),
]


@dataclass(frozen=True)
class SymbolIdentity:
    market: str            # futures / stock / index / etf
    exchange: str
    symbol: str            # 规范代码，如 M0 / RB2510 / 000001
    name: str = ""
    product: str = ""      # 期货品种，如 M / RB / EC
    contract: str | None = None   # 具体合约；主连为 None
    is_continuous: bool = False   # 期货主连

    @property
    def vt_symbol(self) -> str:
        return f"{self.symbol}.{self.exchange}"

    def to_dict(self) -> dict:
        return {**asdict(self), "vt_symbol": self.vt_symbol}


class AmbiguousSymbolError(ValueError):
    """裸代码有多个市场含义，需要用户选择。candidates 为候选身份列表。"""

    def __init__(self, raw: str, candidates: list[SymbolIdentity]):
        self.raw = raw
        self.candidates = candidates
        opts = "、".join(f"{c.market}:{c.symbol}（{c.name}，{c.exchange}）" for c in candidates)
        super().__init__(f"代码 {raw} 有多个含义，请选择：{opts}")


def _futures_products() -> dict[str, tuple[str, str]]:
    out = {}
    for code, name, ex in FUTURES_MAIN:
        out[code[:-1]] = (name, ex)  # M0 -> M
    for product, name, ex in EXTRA_FUTURES_PRODUCTS:
        out.setdefault(product, (name, ex))
    return out


def _resolve_futures(code: str, exchange: str | None) -> SymbolIdentity:
    products = _futures_products()
    m = re.fullmatch(r"([A-Z]+)(\d+)", code)
    if not m:
        raise ValueError(f"无法识别的期货代码：{code}")
    product, digits = m.groups()
    if product not in products:
        raise ValueError(f"未知期货品种：{product}（{code}），不在注册表中，不按后缀猜测")
    name, ex = products[product]
    if exchange and exchange.upper() != ex:
        raise ValueError(f"{code} 属于 {ex}，不是 {exchange.upper()}")
    if digits == "0":
        return SymbolIdentity("futures", ex, code, name, product, None, True)
    if len(digits) not in (3, 4) or not (1 <= int(digits[-2:]) <= 12):
        raise ValueError(f"具体合约月份不合法：{code}")
    return SymbolIdentity("futures", ex, code, name, product, code, False)


def _resolve_numeric(code: str, market: str | None, exchange: str | None) -> SymbolIdentity:
    if code in COLLISIONS and market is None:
        candidates = [SymbolIdentity(mk, ex, code, name)
                      for mk, ex, name in COLLISIONS[code]]
        if exchange:  # vt_symbol 形式自带交易所，能唯一消歧时不再要求补选
            matches = [c for c in candidates
                       if c.exchange == exchange.upper()]
            if len(matches) == 1:
                return matches[0]
            if not matches:
                raise ValueError(
                    f"{code} 不在 {exchange.upper()}，候选为"
                    + "、".join(c.vt_symbol for c in candidates))
        raise AmbiguousSymbolError(code, candidates)
    for table, mk in ((INDEXES, "index"), (ETFS, "etf")):
        for c, name, ex in table:
            if c == code and market in (None, mk):
                if exchange and exchange.upper() != ex:
                    raise ValueError(f"{code} 属于 {ex}，不是 {exchange.upper()}")
                return SymbolIdentity(mk, ex, code, name)
    if market in (None, "stock"):
        for prefixes, ex in _STOCK_SEGMENTS:
            if code.startswith(prefixes):
                if exchange and exchange.upper() != ex:
                    raise ValueError(f"{code} 属于 {ex}，不是 {exchange.upper()}")
                name = next((n for mk, e, n in COLLISIONS.get(code, []) if mk == "stock"), "")
                return SymbolIdentity("stock", ex, code, name)
    raise ValueError(f"无法识别的六位代码：{code}，不在注册表或股票代码段内，不按前缀猜测")


def _resolve_name(name: str, market: str | None, exchange: str | None) -> SymbolIdentity:
    """中文名解析（0.4.3-04）：注册表内名称精确匹配，可带主连/主力后缀。

    注册表外的股票中文名不猜（无离线全量股票名表），请用代码。
    同名多市场抛 AmbiguousSymbolError 让用户选择。
    """
    s = name.strip()
    for suffix in ("主力连续", "主连", "主力", "连续"):
        if s.endswith(suffix) and len(s) > len(suffix):
            s = s[: -len(suffix)]
            break
    hits: list[SymbolIdentity] = []
    for table, mk in ((FUTURES_MAIN, "futures"), (INDEXES, "index"), (ETFS, "etf")):
        for code, nm, ex in table:
            if nm == s and market in (None, mk) and (not exchange or exchange.upper() == ex):
                hits.append(SymbolIdentity(mk, ex, code, nm,
                                           code[:-1] if mk == "futures" else "",
                                           None, mk == "futures"))
    for product, nm, ex in EXTRA_FUTURES_PRODUCTS:
        if nm == s and market in (None, "futures") and (not exchange or exchange.upper() == ex):
            hits.append(SymbolIdentity("futures", ex, f"{product}0", nm, product, None, True))
    for code, cands in COLLISIONS.items():
        for mk, ex, nm in cands:
            if nm == s and market in (None, mk) and (not exchange or exchange.upper() == ex):
                if not any(h.market == mk and h.symbol == code for h in hits):
                    hits.append(SymbolIdentity(mk, ex, code, nm))
    if not hits:
        raise ValueError(f"无法识别的名称：{name}，不在注册表中；股票请用六位代码")
    if len(hits) > 1:
        raise AmbiguousSymbolError(name, hits)
    return hits[0]


def resolve_symbol(raw: str, market: str | None = None, exchange: str | None = None) -> SymbolIdentity:
    """把用户输入解析为唯一标的身份。歧义抛 AmbiguousSymbolError，未知抛 ValueError。

    支持：M0 / RB2510 / EC2410、RB2510.SHFE、idx:000001、stock:000001、
    futures:M0、000300（指数注册表）、600519（股票代码段）、510300（ETF 注册表）、
    中文名（豆粕 / 豆粕主连 / 上证指数 / 平安银行，注册表内精确匹配）。
    """
    s = str(raw).strip()
    if not s:
        raise ValueError("空代码")
    if any(ord(ch) > 127 for ch in s):
        return _resolve_name(s, market, exchange)
    low = s.lower()
    for prefix, mk in (("idx:", "index"), ("index:", "index"), ("stock:", "stock"),
                       ("etf:", "etf"), ("futures:", "futures")):
        if low.startswith(prefix):
            market, s = mk, s[len(prefix):]
            break
    if "." in s:  # vt_symbol 形式 SYMBOL.EXCHANGE
        s, _, ex = s.rpartition(".")
        exchange = exchange or ex
    if s.isdigit():
        if len(s) != 6:
            raise ValueError(f"数字代码须为六位：{raw}")
        return _resolve_numeric(s, market, exchange)
    if market not in (None, "futures"):
        raise ValueError(f"{raw} 不是 {market} 市场代码")
    return _resolve_futures(s.upper(), exchange)


def migrate_watchlist_entry(entry: dict) -> dict:
    """旧自选条目迁移：无歧义映射补 identity；歧义标 needs_choice + candidates，不猜。"""
    out = dict(entry)
    code = str(entry.get("code") or entry.get("symbol") or "")
    try:
        ident = resolve_symbol(code, market=entry.get("market"), exchange=entry.get("exchange"))
    except AmbiguousSymbolError as exc:
        out["needs_choice"] = True
        out["candidates"] = [c.to_dict() for c in exc.candidates]
        return out
    except ValueError as exc:
        out["needs_choice"] = True
        out["candidates"] = []
        out["error"] = str(exc)
        return out
    out["identity"] = ident.to_dict()
    return out
