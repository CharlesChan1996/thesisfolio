"""0.4.4-02..06：六列目录/筛选、按类型样本、模型渐进读取、来源验证切换修复、
行情/文本/可修订指标区分。离线，不联网。"""
import json

import pytest

from thesisfolio import dataset_catalog as dc
from thesisfolio import dataset_view as dv


def _def(**kw):
    base = dict(id="soybean-import", name="豆粕进口到港量",
                description="港口大豆到港量周报", type="indicator",
                read_method="http", locator={"url": "https://example.com/soy"},
                unit="万吨", frequency="每周", aliases=("大豆到港", "soy-arrivals"),
                upstream_coverage="2020年至今（上游）", license="公开")
    base.update(kw)
    return dc.DatasetDefinition(**base)


def _market_def():
    return dc.DatasetDefinition(
        id="m0-daily", name="豆粕主连日线", description="豆粕主连日线行情",
        type="market", read_method="parquet",
        locator={"symbol": "M0", "exchange": "DCE", "interval": "d"},
        frequency="每日", aliases=("豆粕日线",), status="verified",
        upstream_coverage="近一年（上游可取）")


LOCAL = [{"symbol": "M0", "exchange": "DCE", "interval": "d", "market": "futures",
          "source": "akshare:sina", "count": 241, "start": "2025-12-29",
          "end": "2026-12-25", "version": 3, "fetched_at": "2026-12-26T09:00:00+08:00"}]


# ---- 02 六列目录与三种筛选 ----
def test_rows_six_columns_and_upstream_vs_local():
    rows = dv.build_rows([_market_def(), _def()], LOCAL, runtime={}, mine_ids={"soybean-import"})
    m = next(r for r in rows if r["id"] == "m0-daily")
    for col in ("name", "source", "coverage", "frequency", "latest", "status"):
        assert m[col]
    assert m["coverage_upstream"] == "近一年（上游可取）"
    assert m["coverage_local"] == "2025-12-29 ~ 2026-12-25"
    assert m["latest_observation"] == "2026-12-25"
    assert m["last_success_at"] == "2026-12-26T09:00:00+08:00"
    assert m["acquired"] is True and m["verified"] is True
    soy = next(r for r in rows if r["id"] == "soybean-import")
    assert soy["acquired"] is False and soy["mine"] is True
    assert soy["coverage_local"] == "" and "2020" in soy["coverage_upstream"]


def test_acquired_and_update_failed_coexist():
    runtime = {"m0-daily": {"last_success_at": "2026-12-26T09:00:00+08:00",
                            "last_failure": {"at": "2026-12-27T09:00:00+08:00", "reason": "超时"}}}
    rows = dv.build_rows([_market_def()], LOCAL, runtime=runtime)
    r = rows[0]
    assert r["acquired"] is True and r["update_failed"] is True
    assert "已获取" in r["status"] and "更新失败" in r["status"]
    assert r["primary_action"] == "retry"


def test_search_by_name_alias_code_source_and_filters():
    rows = dv.build_rows([_market_def(), _def()], LOCAL, runtime={}, mine_ids={"soybean-import"})
    assert [r["id"] for r in dv.filter_rows(rows, "豆粕日线")] == ["m0-daily"]      # 别名
    assert [r["id"] for r in dv.filter_rows(rows, "M0")] == ["m0-daily"]            # 代码
    assert [r["id"] for r in dv.filter_rows(rows, "soy-arrivals")] == ["soybean-import"]
    assert [r["id"] for r in dv.filter_rows(rows, "akshare")] == ["m0-daily"]       # 来源
    assert [r["id"] for r in dv.filter_rows(rows, "", "acquired")] == ["m0-daily"]
    assert [r["id"] for r in dv.filter_rows(rows, "", "mine")] == ["soybean-import"]
    assert len(dv.filter_rows(rows, "", "all")) == 2


def test_candidates_not_verified():
    cands = dc.import_channel_candidates()
    rows = dv.build_rows(cands, [], runtime={})
    assert len(rows) == 71
    assert not any(r["verified"] for r in rows)
    assert all("候选" in r["status"] for r in rows)
    assert all(r["primary_action"] == "trial" for r in rows)


# ---- 03 按类型真实样本 ----
def test_sample_market_trend_and_rows_capped():
    bars = [{"date": f"2026-12-{d:02d}", "open": 1, "high": 2, "low": 1,
             "close": 3000 + d, "volume": 10} for d in range(1, 9)]
    s = dv.typed_sample(_market_def(), bars=bars)
    assert s["state"] == "ok" and s["type"] == "market"
    assert len(s["rows"]) == 5 and s["rows"][-1]["close"] == 3008
    assert len(s["trend"]) == 8
    assert s["primary_action"] == "update"


def test_sample_news_and_indicator_shapes():
    news = dc.DatasetDefinition(id="cls-wire", name="财联社快讯", description="快讯",
                                type="news", read_method="akshare",
                                locator={"endpoint": "stock_news_global_cls"})
    items = [{"title": f"标题{i}", "publisher": "财联社",
              "published_at": "2026-12-18T15:20:00+08:00"} for i in range(7)]
    s = dv.typed_sample(news, news_items=items)
    assert len(s["rows"]) == 5 and s["rows"][0]["publisher"] == "财联社"
    ind = [{"period": "2026-W51", "value": 172, "unit": "万吨",
            "revision": "revised", "published_at": "2026-12-18T15:20:00+08:00"}]
    s2 = dv.typed_sample(_def(), indicator_rows=ind)
    assert s2["rows"][0]["value"] == 172 and s2["rows"][0]["revision"] == "revised"
    assert len(s2["rows"]) == 1  # 少于五条如实显示


def test_sample_empty_permission_connector_states_single_action():
    assert dv.typed_sample(_def())["state"] == "no_sample"
    s = dv.typed_sample(_def(), permission_ok=False)
    assert s["state"] == "no_permission" and s["message"]
    s = dv.typed_sample(_def(), connector_available=False)
    assert s["state"] == "no_connector" and s["message"]
    for st in (dv.typed_sample(_def()), s):
        assert isinstance(st["primary_action"], str) and st["primary_action"]


# ---- 04 模型渐进读取 ----
def test_summary_is_progressive_no_locator_or_sample():
    out = dv.catalog_summary([_market_def(), _def()], LOCAL, runtime={}, query="豆粕")
    assert out and all("locator" not in r and "sample" not in r for r in out)
    assert all({"id", "name", "purpose", "coverage", "permission"} <= set(r) for r in out)


def test_resolve_chinese_alias_id_same_dataset():
    defs = [_market_def(), _def()]
    for ref in ("豆粕进口到港量", "大豆到港", "soybean-import"):
        assert dv.resolve_ref(defs, ref).id == "soybean-import"
    with pytest.raises(LookupError):
        dv.resolve_ref(defs, "不存在的东西")


def test_detail_has_fields_sample_range_versions_locator_time():
    bars = [{"date": f"2026-12-{d:02d}", "close": 3000 + d} for d in range(1, 9)]
    d = dv.dataset_detail([_market_def()], "豆粕日线", LOCAL, runtime={},
                          bars=bars, start="2026-12-03", end="2026-12-05")
    assert d["id"] == "m0-daily"
    assert [r["date"] for r in d["range_rows"]] == ["2026-12-03", "2026-12-04", "2026-12-05"]
    assert d["definition_version"] >= 1 and d["data_version"] == 3
    assert d["locator"]["symbol"] == "M0"          # 原文/定位
    assert d["last_success_at"] and d["fields"]     # 时间与字段


# ---- 05 验证、切换与修复 ----
def test_verify_only_after_sample_match(tmp_path):
    d = _def()
    dc.save_definition(d, root=tmp_path)
    bad = dv.verify_source(tmp_path, d, actual=[{"period": "2026-W51", "value": 999}],
                           expected=[{"period": "2026-W51", "value": 172}],
                           at="2026-12-28T10:00:00+08:00")
    assert bad["verified"] is False
    assert dc.load_definition(d.id, root=tmp_path).status == "candidate"
    good = dv.verify_source(tmp_path, d, actual=[{"period": "2026-W51", "value": 172}],
                            expected=[{"period": "2026-W51", "value": 172}],
                            at="2026-12-28T11:00:00+08:00")
    assert good["verified"] is True
    saved = dc.load_definition(d.id, root=tmp_path)
    assert saved.status == "verified" and saved.version > d.version
    rt = dv.load_runtime(tmp_path)[d.id]
    assert rt["verified_at"] and rt["pinned_sample"][0]["value"] == 172
    assert rt["last_failure"]["reason"]  # 失败原因与复查入口保留


def test_definition_edit_disable_keeps_pinned_sample(tmp_path):
    d = _def()
    dc.save_definition(d, root=tmp_path)
    dv.verify_source(tmp_path, d, actual=[{"value": 172}], expected=[{"value": 172}],
                     at="2026-12-28T11:00:00+08:00")
    pinned_before = dv.load_runtime(tmp_path)[d.id]["pinned_sample"]
    disabled = dv.set_definition_status(tmp_path, d.id, "disabled")
    assert disabled.status == "disabled" and disabled.version > 1
    assert dv.load_runtime(tmp_path)[d.id]["pinned_sample"] == pinned_before
    restored = dv.set_definition_status(tmp_path, d.id, "verified")
    assert restored.status == "verified"
    assert dv.load_runtime(tmp_path)[d.id]["pinned_sample"] == pinned_before


def test_drift_stops_write():
    d = _def()
    assert dv.check_drift(d, {"fields": ["period", "value"], "unit": "万吨",
                              "frequency": "每周"}, expected_fields=["period", "value"]) == []
    drift = dv.check_drift(d, {"fields": ["period", "amount"], "unit": "吨",
                               "frequency": "每日"}, expected_fields=["period", "value"])
    assert len(drift) == 3
    with pytest.raises(dv.DriftError):
        dv.guard_batch(d, {"unit": "吨"})


def test_fallback_to_verified_same_caliber_and_actual_channel(tmp_path):
    primary = _def(id="soy-primary", status="verified")
    alt = _def(id="soy-alt", name="豆粕到港备选", status="verified",
               locator={"url": "https://example.com/alt"})
    unverified = _def(id="soy-cand", name="候选备选",
                      locator={"url": "https://example.com/c"})
    other_unit = _def(id="soy-tons", name="吨口径", unit="吨", status="verified",
                      locator={"url": "https://example.com/t"})
    defs = [primary, alt, unverified, other_unit]
    assert [a.id for a in dv.find_alternatives(primary, defs)] == ["soy-alt"]

    def fetch(defn):
        if defn.id == "soy-primary":
            raise RuntimeError("通道超时")
        return [{"value": 172}]

    out = dv.fetch_with_fallback(tmp_path, primary, defs, fetch,
                                 at="2026-12-28T12:00:00+08:00")
    assert out["channel"] == "soy-alt" and out["rows"][0]["value"] == 172
    rt = dv.load_runtime(tmp_path)
    assert rt["soy-primary"]["last_failure"]["reason"]
    assert rt["soy-alt"]["last_success_at"]


# ---- 06 行情/文本/可修订指标 ----
def test_indicator_revisions_coexist_and_asof_read(tmp_path):
    from thesisfolio.research_store import ResearchStore
    store = ResearchStore(tmp_path / "research.db", tmp_path / "research")
    try:
        # 样例 A：同一观测期预估 180 -> 修订 172 -> 实到 168 并存
        dv.record_indicator(store, indicator="大豆到港量", subject="港口",
                            period="2026-W51", value=180, unit="万吨",
                            published_at="2026-12-11T15:00:00+08:00",
                            revision="estimate", source="港口周报")
        dv.record_indicator(store, indicator="大豆到港量", subject="港口",
                            period="2026-W51", value=172, unit="万吨",
                            published_at="2026-12-18T15:20:00+08:00",
                            revision="revised", source="港口周报")
        dv.record_indicator(store, indicator="大豆到港量", subject="港口",
                            period="2026-W51", value=168, unit="万吨",
                            published_at="2026-12-21T10:00:00+08:00",
                            revision="actual", source="港口周报")
        rows = dv.query_indicator(store, "大豆到港量", subject="港口", period="2026-W51")
        assert [r["value"] for r in rows] == [180, 172, 168]
        assert [r["revision"] for r in rows] == ["estimate", "revised", "actual"]
        # 12/18 收盘前只能看到预估（发布时间过滤，无前视）
        asof = dv.query_indicator(store, "大豆到港量", period="2026-W51",
                                  published_before="2026-12-18T15:00:00+08:00")
        assert [r["value"] for r in asof] == [180]
        # 库存与到港量是不同指标，不串
        dv.record_indicator(store, indicator="港口库存", subject="港口",
                            period="2026-W51", value=700, unit="万吨",
                            published_at="2026-12-18T15:20:00+08:00",
                            revision="actual", source="港口周报")
        assert len(dv.query_indicator(store, "大豆到港量", period="2026-W51")) == 3
    finally:
        store.close()


def test_indicator_original_unit_and_conversion_basis(tmp_path):
    from thesisfolio.research_store import ResearchStore
    store = ResearchStore(tmp_path / "research.db", tmp_path / "research")
    try:
        rec = dv.record_indicator(
            store, indicator="大豆到港量", subject="港口", period="2026-W51",
            value=1720000, unit="吨", published_at="2026-12-18T15:20:00+08:00",
            revision="revised", source="港口周报",
            convert_to="万吨", convert_factor=0.0001,
            conversion_basis="1 万吨 = 10000 吨")
        rows = dv.query_indicator(store, "大豆到港量")
        r = rows[0]
        assert r["original_value"] == 1720000 and r["original_unit"] == "吨"
        assert r["value"] == 172 and r["unit"] == "万吨"
        assert "10000" in r["conversion_basis"]
        assert rec["version"] == 1
    finally:
        store.close()


def test_workspace_catalog_includes_candidates_unverified(tmp_path, monkeypatch):
    monkeypatch.setenv("THESISFOLIO_DATA_DIR", str(tmp_path / "data"))
    monkeypatch.setenv("THESISFOLIO_RESEARCH_DIR", str(tmp_path / "research"))
    import importlib
    import scripts.workbench_data as wd
    importlib.reload(wd)
    ws = wd.build_workspace(limit=200)
    cands = [r for r in ws["catalog"] if r.get("definition_status") == "candidate"]
    assert len(cands) == 71
    assert not any(r["verified"] for r in cands)
    assert all(r["search_text"] for r in ws["catalog"])
