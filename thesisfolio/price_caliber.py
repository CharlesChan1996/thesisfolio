"""统一价格、单位和复权口径（0.4.3-02）。

每个价格都要能回答：是什么价（最新/收盘/结算/延迟）、哪个交易所、
什么币种和单位、原始发布方是谁、实际经哪个渠道拿到、复权口径是什么。
主连拼接规则未知时如实标 unknown，不虚构。口径不能确认的批次隔离，
不写入正式数据集；回退导致口径改变时阻断混写。
"""
from __future__ import annotations

from dataclasses import asdict, dataclass

PRICE_KINDS = ("latest", "close", "settlement", "delayed")
ADJUSTS = ("", "qfq", "hfq")

# 交易所 -> (原始发布方, 币种)
EXCHANGE_PUBLISHER = {
    "SSE": ("上海证券交易所", "CNY"), "SZSE": ("深圳证券交易所", "CNY"),
    "BSE": ("北京证券交易所", "CNY"), "SHFE": ("上海期货交易所", "CNY"),
    "DCE": ("大连商品交易所", "CNY"), "CZCE": ("郑州商品交易所", "CNY"),
    "CFFEX": ("中国金融期货交易所", "CNY"), "INE": ("上海国际能源交易中心", "CNY"),
    "GFEX": ("广州期货交易所", "CNY"),
}
# 市场 -> 默认单位（期货按品种不同，未知时标 unknown 不猜）
MARKET_UNIT = {"stock": "元/股", "etf": "元/份", "index": "点", "futures": "unknown"}


class CaliberError(ValueError):
    """口径不能确认或批次内口径混杂。"""


@dataclass(frozen=True)
class PriceCaliber:
    price_kind: str        # latest / close / settlement / delayed
    exchange: str
    currency: str
    unit: str              # 未知标 unknown，不猜
    publisher: str         # 原始发布方
    channel: str           # 实际渠道，如 akshare-em / akshare-sina / lake
    adjust: str = ""       # "" 不复权 / qfq 前复权 / hfq 后复权
    continuous_rule: str = ""  # 主连拼接规则；未知标 unknown，具体合约为空

    def __post_init__(self):
        if self.price_kind not in PRICE_KINDS:
            raise CaliberError(f"未知价格种类：{self.price_kind}，须为 {PRICE_KINDS}")
        if self.adjust not in ADJUSTS:
            raise CaliberError(f"未知复权口径：{self.adjust}，须为 {ADJUSTS}")
        for field in ("exchange", "currency", "unit", "publisher", "channel"):
            if not str(getattr(self, field) or "").strip():
                raise CaliberError(f"口径字段 {field} 不能为空，不能确认的批次应隔离")

    def to_dict(self) -> dict:
        return asdict(self)


def caliber_for_identity(ident, *, price_kind: str, channel: str,
                         publisher: str | None = None, adjust: str = "",
                         unit: str | None = None) -> PriceCaliber:
    """由标的身份生成口径；发布方/币种按交易所注册表，主连拼接规则未知如实标。"""
    pub, currency = EXCHANGE_PUBLISHER.get(ident.exchange, ("unknown", "unknown"))
    return PriceCaliber(
        price_kind=price_kind, exchange=ident.exchange, currency=currency,
        unit=unit or MARKET_UNIT.get(ident.market, "unknown"),
        publisher=publisher or pub, channel=channel, adjust=adjust,
        continuous_rule="unknown" if getattr(ident, "is_continuous", False) else "",
    )


def check_batch_caliber(df, *, adjust: str) -> None:
    """批次内复权口径必须单一且与声明一致，否则隔离。"""
    if adjust not in ADJUSTS:
        raise CaliberError(f"复权口径不能确认：{adjust!r}")
    if "adj" in df.columns:
        seen = {str(v or "") for v in df["adj"].dropna().unique()}
        if len(seen) > 1 or (seen and seen != {adjust}):
            raise CaliberError(f"批次内复权口径混杂：{sorted(seen)}，声明为 {adjust or '不复权'}")
