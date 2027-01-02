"""0.4.4-01 数据集定义：定义读写、候选导入、稳定 ID 与目录边界。"""
from __future__ import annotations

import shutil
from collections import Counter
from pathlib import Path

import pytest

from thesisfolio import datacatalog, dataset_catalog
from thesisfolio.dataset_catalog import DatasetDefinition

ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture()
def data_dir(tmp_path, monkeypatch):
    root = tmp_path / "custom-data"
    monkeypatch.setenv("THESISFOLIO_DATA_DIR", str(root))
    return root


def test_minimal_subscription_roundtrip_follows_data_dir(data_dir):
    definition = DatasetDefinition(
        id="demo-subscription",
        name="示例订阅",
        description="只包含 ID、名称、描述、读取方式和订阅地址",
        read_method="rss",
        locator={"url": "https://example.com/feed.xml"},
    )
    assert definition.type == "subscription"
    assert definition.status == "candidate"
    assert definition.is_verified is False

    path = dataset_catalog.save_definition(definition)
    assert path == data_dir / "sources" / "demo-subscription.toml"
    assert path.exists()

    loaded = dataset_catalog.load_definition("demo-subscription")
    assert loaded.id == "demo-subscription"
    assert loaded.name == "示例订阅"
    assert loaded.description == "只包含 ID、名称、描述、读取方式和订阅地址"
    assert loaded.read_method == "rss"
    assert loaded.locator == {"url": "https://example.com/feed.xml"}
    assert loaded.type == "subscription"
    assert loaded.status == "candidate"
    assert loaded.is_verified is False


def test_handwritten_minimal_subscription_toml_is_readable(data_dir):
    sources = data_dir / "sources"
    sources.mkdir(parents=True)
    (sources / "handwritten-sub.toml").write_text(
        'id = "handwritten-sub"\n'
        'name = "手写订阅"\n'
        'description = "磁盘上只保存这五项信息"\n'
        'read_method = "rss"\n'
        '\n[locator]\n'
        'url = "https://example.org/rss.xml"\n',
        encoding="utf-8",
    )

    loaded = dataset_catalog.load_definition("handwritten-sub")
    assert loaded.type == "subscription"
    assert loaded.status == "candidate"
    assert loaded.is_verified is False
    assert loaded.locator["url"] == "https://example.org/rss.xml"


def test_typed_market_definition_roundtrips_metadata_and_sample(data_dir):
    definition = DatasetDefinition(
        id="market-cn-futures-m0-daily",
        name="豆粕主连日线",
        description="大商所豆粕主力连续日线行情",
        type="market",
        read_method="parquet",
        locator={"symbol": "M0", "exchange": "DCE", "interval": "d"},
        category="行情",
        unit="元/吨",
        frequency="1d",
        market="futures",
        timezone="Asia/Shanghai",
        license="交易所公开行情，遵循 AKShare 来源条款",
        aliases=("豆粕", "豆粕主连", "M0"),
        sample=[{"datetime": "2026-12-25", "close": 3100.0}],
    )
    dataset_catalog.save_definition(definition)

    loaded = dataset_catalog.load_definition("market-cn-futures-m0-daily")
    assert loaded.type == "market"
    assert loaded.read_method == "parquet"
    assert loaded.locator == {"symbol": "M0", "exchange": "DCE", "interval": "d"}
    assert loaded.unit == "元/吨"
    assert loaded.frequency == "1d"
    assert loaded.market == "futures"
    assert loaded.timezone == "Asia/Shanghai"
    assert "AKShare" in loaded.license
    assert loaded.aliases == ("豆粕", "豆粕主连", "M0")
    assert loaded.sample == [{"datetime": "2026-12-25", "close": 3100.0}]

    listed = dataset_catalog.list_definitions()
    assert [d.id for d in listed] == ["market-cn-futures-m0-daily"]


def test_example_subscription_file_loads_by_stable_id(data_dir, tmp_path):
    example = ROOT / "configs" / "examples" / "sources" / "example-subscription.toml"
    sources = data_dir / "sources"
    sources.mkdir(parents=True)
    shutil.copyfile(example, sources / "example-subscription.toml")

    loaded = dataset_catalog.load_definition("example-subscription")
    assert loaded.id == "example-subscription"
    assert loaded.name
    assert loaded.description
    assert loaded.read_method == "rss"
    assert loaded.locator["url"].startswith("https://")
    assert loaded.type == "subscription"
    assert loaded.status == "candidate" and not loaded.is_verified


def test_definition_id_must_be_stable_and_path_safe(data_dir):
    for bad in ("", "../escape", "a/b", "Upper", "中文", ".hidden"):
        with pytest.raises(ValueError):
            dataset_catalog.definition_path(bad)
        with pytest.raises(ValueError):
            dataset_catalog.load_definition(bad)

    first = DatasetDefinition(
        id="stable-id", name="名称一", description="描述", read_method="rss",
        locator={"url": "https://example.com/a.xml"},
    )
    path = dataset_catalog.save_definition(first)
    assert path.parent == data_dir / "sources"

    # 同名覆盖同一路径，不产生第二份定义
    updated = DatasetDefinition(
        id="stable-id", name="名称二", description="描述", read_method="rss",
        locator={"url": "https://example.com/a.xml"},
    )
    dataset_catalog.save_definition(updated)
    assert sorted(p.name for p in (data_dir / "sources").glob("*.toml")) == ["stable-id.toml"]
    assert dataset_catalog.load_definition("stable-id").name == "名称二"


def test_runtime_fields_are_rejected_from_definition_file(data_dir):
    sources = data_dir / "sources"
    sources.mkdir(parents=True)
    (sources / "bad-runtime.toml").write_text(
        'id = "bad-runtime"\n'
        'name = "带运行结果的错误定义"\n'
        'description = "运行结果须另记"\n'
        'read_method = "rss"\n'
        'last_fetch = "2026-12-27T10:00:00"\n'
        '[locator]\n'
        'url = "https://example.com/feed.xml"\n',
        encoding="utf-8",
    )
    with pytest.raises(ValueError) as exc:
        dataset_catalog.load_definition("bad-runtime")
    assert "last_fetch" in str(exc.value)


def test_missing_required_fields_rejected(data_dir):
    sources = data_dir / "sources"
    sources.mkdir(parents=True)
    (sources / "incomplete.toml").write_text(
        'id = "incomplete"\nname = "缺少描述"\nread_method = "rss"\n[locator]\nurl = "https://example.com/a"\n',
        encoding="utf-8",
    )
    with pytest.raises(ValueError):
        dataset_catalog.load_definition("incomplete")

    with pytest.raises(ValueError):
        DatasetDefinition(id="no-locator", name="无地址", description="缺少地址", read_method="rss", locator={})

    with pytest.raises(ValueError):
        DatasetDefinition(id="bad-method", name="未知读取方式", description="x", read_method="carrier-pigeon", locator={"url": "x"})


def test_public_channels_import_as_71_candidates_not_verified(data_dir):
    candidates = dataset_catalog.import_channel_candidates()
    assert len(candidates) == 71
    assert Counter(c.read_method for c in candidates) == {"rss": 41, "html": 24, "akshare": 6}
    assert len({c.id for c in candidates}) == 71
    assert all(c.status == "candidate" and not c.is_verified for c in candidates)
    assert all(c.name and c.description and c.locator for c in candidates)
    assert Counter(c.type for c in candidates) == {"subscription": 65, "news": 6}

    by_name = {c.name: c for c in candidates}
    pbc = by_name["中国人民银行"]
    assert pbc.read_method == "html" and pbc.type == "subscription"
    assert pbc.locator == {"url": "https://www.pbc.gov.cn/goutongjiaoliu/113456/113469/index.html"}

    cls = by_name["财联社"]
    assert cls.read_method == "akshare" and cls.type == "news"
    assert cls.locator["endpoint"] == "stock_news_global_cls"
    assert cls.locator["url"] == "https://www.cls.cn/telegraph"

    # 导入候选不落盘，候选真源仍是 channels.tsv，避免双真源
    assert not (data_dir / "sources").exists()


def test_candidate_ids_stable_across_row_order_and_bad_table_rejected(tmp_path):
    header = "kind\tcategory\tname\tendpoint\n"
    row_a = "rss\t宏观\t源 A\thttps://example.com/a.xml\n"
    row_b = "html\t行业\t源 B\thttps://example.com/b\n"
    p1 = tmp_path / "one.tsv"
    p2 = tmp_path / "two.tsv"
    p1.write_text(header + row_a + row_b, encoding="utf-8")
    p2.write_text(header + row_b + row_a, encoding="utf-8")

    one = {c.name: c.id for c in dataset_catalog.import_channel_candidates(p1)}
    two = {c.name: c.id for c in dataset_catalog.import_channel_candidates(p2)}
    assert one == two
    assert len(set(one.values())) == 2

    bad = tmp_path / "bad.tsv"
    bad.write_text(header + "ftp\t其他\t坏来源\tftp://example.com\n", encoding="utf-8")
    with pytest.raises(ValueError):
        dataset_catalog.import_channel_candidates(bad)


def test_get_definition_reads_saved_or_candidate_by_id(data_dir):
    dataset_catalog.save_definition(
        DatasetDefinition(
            id="my-feed", name="我的订阅", description="个人定义", read_method="rss",
            locator={"url": "https://example.com/me.xml"},
        )
    )
    assert dataset_catalog.get_definition("my-feed").name == "我的订阅"

    candidate = dataset_catalog.import_channel_candidates()[0]
    loaded = dataset_catalog.get_definition(candidate.id)
    assert loaded.id == candidate.id
    assert loaded.status == "candidate" and not loaded.is_verified

    with pytest.raises(FileNotFoundError):
        dataset_catalog.get_definition("does-not-exist")


def test_existing_source_order_config_remains_authoritative(data_dir):
    config_file = ROOT / "config" / "data_sources.toml"
    before = config_file.read_bytes()
    dataset_catalog.save_definition(
        DatasetDefinition(
            id="local-note", name="备注", description="不碰行情降级顺序", read_method="rss",
            locator={"url": "https://example.com/note.xml"},
        )
    )
    assert config_file.read_bytes() == before
    assert datacatalog.load_source_order("futures", "d") == ["sina"]
    assert datacatalog.load_source_order("stock", "d") == ["eastmoney", "sina"]
    assert datacatalog.load_source_order("stock", "1m") == ["eastmoney"]
