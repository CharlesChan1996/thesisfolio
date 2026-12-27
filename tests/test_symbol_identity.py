import pytest

from thesisfolio import datacatalog
from thesisfolio.symbol_identity import AmbiguousSymbolError, migrate_watchlist_entry, resolve_symbol


@pytest.mark.parametrize("raw,exchange,product", [
    ("M0", "DCE", "M"), ("SC0", "INE", "SC"), ("MA0", "CZCE", "MA"),
])
def test_main_continuous_opens_own_product(raw, exchange, product):
    ident = resolve_symbol(raw)
    assert (ident.market, ident.exchange, ident.product, ident.symbol) == ("futures", exchange, product, raw)
    assert ident.is_continuous and ident.contract is None
    assert ident.vt_symbol == f"{raw}.{exchange}"


@pytest.mark.parametrize("raw,exchange,product", [
    ("RB2510", "SHFE", "RB"), ("EC2410", "INE", "EC"), ("M2705", "DCE", "M"),
])
def test_specific_contract_preserved(raw, exchange, product):
    ident = resolve_symbol(raw)
    assert (ident.exchange, ident.product, ident.contract) == (exchange, product, raw)
    assert not ident.is_continuous


def test_unknown_futures_product_not_guessed_from_trailing_zero():
    with pytest.raises(ValueError):
        resolve_symbol("ZZ0")
    with pytest.raises(ValueError):
        resolve_symbol("ZZ2510")


def test_000001_ambiguous_requires_choice():
    with pytest.raises(AmbiguousSymbolError) as exc:
        resolve_symbol("000001")
    choices = {(c.market, c.exchange, c.name) for c in exc.value.candidates}
    assert choices == {("index", "SSE", "上证指数"), ("stock", "SZSE", "平安银行")}
    assert resolve_symbol("idx:000001").market == "index"
    assert resolve_symbol("stock:000001").exchange == "SZSE"
    assert resolve_symbol("000001", market="index").name == "上证指数"


def test_six_digit_not_inferred_by_prefix_alone():
    assert resolve_symbol("000300").market == "index"
    assert resolve_symbol("600519").market == "stock"
    assert resolve_symbol("510300").market == "etf"
    with pytest.raises(ValueError):
        resolve_symbol("123456")


def test_explicit_vt_symbol_and_exchange():
    ident = resolve_symbol("RB2510.SHFE")
    assert ident.vt_symbol == "RB2510.SHFE"
    with pytest.raises(ValueError):
        resolve_symbol("M0.SHFE")  # 豆粕不在上期所


def test_watchlist_migration_unambiguous_only():
    assert migrate_watchlist_entry({"code": "M0"})["identity"]["vt_symbol"] == "M0.DCE"
    amb = migrate_watchlist_entry({"code": "000001"})
    assert amb["needs_choice"] is True and len(amb["candidates"]) == 2
    assert "identity" not in amb


def test_datacatalog_uses_same_identity():
    assert datacatalog._parse_quote_code("M0") == ("futures", "M0", "M0")
    with pytest.raises(AmbiguousSymbolError):
        datacatalog._parse_quote_code("000001")
    rows = datacatalog.quotes(["000001"])
    assert rows[0]["needs_choice"] is True
    assert {c["market"] for c in rows[0]["candidates"]} == {"index", "stock"}
