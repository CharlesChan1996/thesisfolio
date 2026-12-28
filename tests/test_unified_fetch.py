"""0.4.3-04 单个和批量取数共用一条路径：离线假取数注入，不联网。"""
import json
import sys
from datetime import date
from pathlib import Path

import pandas as pd
import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "scripts"))

from thesisfolio import datalake  # noqa: E402
from thesisfolio.symbol_identity import resolve_symbol  # noqa: E402
from thesisfolio.unified_fetch import (  # noqa: E402
    fetch_inputs,
    is_ohlc_file,
    parse_requests,
    parse_symbol_file,
    retry_failed,
)
import data_import  # noqa: E402

TODAY = date(2026, 12, 27)


@pytest.fixture()
def lake(tmp_path, monkeypatch):
    bars = tmp_path / "bars"
    monkeypatch.setattr(datalake, "BARS_DIR", bars)
    monkeypatch.setattr(datalake, "OVERVIEW_FILE", bars / "_overview.json")
    monkeypatch.setattr(datalake, "DATA_DIR", tmp_path)
    return tmp_path


def _rows(start, end, adj=""):
    # 假源也得像真源：周末日线是坏根会被写入侧拒收（0.4.3-05），挪到周五
    days = [d - pd.Timedelta(days=max(0, d.weekday() - 4))
            for d in pd.date_range(start or "2025-12-27", end or "2026-12-27", periods=3)]
    return pd.DataFrame([
        dict(datetime=d, open_price=10, high_price=11, low_price=9,
             close_price=10.5, volume=100) for d in days
    ]).assign(adj=adj, source="fake")


def _fake(calls, fail=()):
    def fetch_fn(market, symbol, interval, start, end, adjust):
        calls.append((market, symbol, interval, start, end, adjust))
        if symbol in fail:
            raise TimeoutError("fake timeout")
        return _rows(start, end, adj=adjust)
    return fetch_fn


def test_chinese_name_and_phrase_default_last_year_daily():
    assert resolve_symbol("豆粕").vt_symbol == "M0.DCE"
    assert resolve_symbol("豆粕主连").vt_symbol == "M0.DCE"
    assert resolve_symbol("平安银行").market == "stock"
    assert resolve_symbol("上证指数").market == "index"
    reqs = parse_requests("豆粕近一年日线", today=TODAY)
    assert len(reqs) == 1 and reqs[0]["status"] == "ready"
    assert reqs[0]["identity"]["vt_symbol"] == "M0.DCE"
    assert reqs[0]["interval"] == "d"
    assert reqs[0]["start"] == "2025-12-27" and reqs[0]["end"] == "2026-12-27"


def test_paste_multiline_codes_names_and_dedupe():
    reqs = parse_requests("M0\n螺纹钢，600519;M0\n", today=TODAY)
    assert [r["identity"]["symbol"] for r in reqs] == ["M0", "RB0", "600519"]
    assert all(r["status"] == "ready" for r in reqs)


def test_only_conflict_needs_choice_others_proceed(lake):
    calls = []
    res = fetch_inputs("000001\nM0", _fake(calls), today=TODAY)
    assert [c[1] for c in calls] == ["M0"]
    assert res["viewable"] is True and res["ok"] == 1
    assert [i["raw"] for i in res["needs_choice"]] == ["000001"]
    assert {c["market"] for c in res["needs_choice"][0]["candidates"]} == {"index", "stock"}
    # 补选后同一输入直接就绪
    reqs = parse_requests("000001", selections={"000001": "stock:000001"}, today=TODAY)
    assert reqs[0]["status"] == "ready" and reqs[0]["identity"]["market"] == "stock"


def test_existing_watchlist_choice_and_settings_win(lake):
    watchlist = [{"code": "000001", "market": "index", "interval": "d",
                  "start": "2024-01-01", "end": "2024-12-31"}]
    reqs = parse_requests(None, watchlist=watchlist, today=TODAY)
    assert reqs[0]["status"] == "ready"  # 已有选择优先，不再补选
    assert reqs[0]["identity"]["market"] == "index"
    assert reqs[0]["start"] == "2024-01-01" and reqs[0]["end"] == "2024-12-31"


def test_local_first_no_fetch_when_covered(lake):
    # 预置真实交易日（周五）日线；请求起止落在周末不要求周末根（0.4.3-03 复查）
    rows = pd.DataFrame([
        dict(datetime=d, open_price=10, high_price=11, low_price=9,
             close_price=10.5, volume=100)
        for d in ("2025-12-26", "2026-06-26", "2026-12-25")]).assign(adj="")
    datalake.write_bars(rows, symbol="M0", exchange="DCE",
                        interval="d", market="futures", source="fake", adjust="")
    calls = []
    res = fetch_inputs("豆粕", _fake(calls), today=TODAY)
    assert calls == []
    assert res["items"][0]["ok"] is True and res["items"][0]["action"] == "local"


def test_partial_local_fills_gap_only(lake):
    datalake.write_bars(_rows("2026-06-01", "2026-12-27"), symbol="M0", exchange="DCE",
                        interval="d", market="futures", source="fake", adjust="")
    calls = []
    res = fetch_inputs("M0", _fake(calls), today=TODAY)
    assert res["items"][0]["ok"] is True and res["items"][0]["action"] == "fetch"
    assert calls[0][3] == "2025-12-27"  # 按需补缺：从请求起点补


def test_two_of_three_viewable_retry_only_failed(lake):
    calls = []
    res = fetch_inputs("M0\nRB0\nI0", _fake(calls, fail={"RB0"}), today=TODAY)
    assert res["ok"] == 2 and res["viewable"] is True
    assert [i["identity"]["symbol"] for i in res["failed"]] == ["RB0"]
    calls.clear()
    retry = retry_failed(res, _fake(calls), today=TODAY)
    assert [c[1] for c in calls] == ["RB0"]  # 只重试第三项
    assert retry["ok"] == 1 and retry["items"][0]["ok"] is True


def test_update_only_selected_not_whole_lake(lake):
    for sym, ex in (("M0", "DCE"), ("RB0", "SHFE"), ("I0", "DCE")):
        datalake.write_bars(_rows("2025-12-27", "2026-12-27"), symbol=sym, exchange=ex,
                            interval="d", market="futures", source="fake", adjust="")
    calls = []
    res = fetch_inputs(["M0"], _fake(calls), today=TODAY, update=True)
    assert [c[1] for c in calls] == ["M0"]
    assert res["items"][0]["action"] == "update" and res["items"][0]["ok"] is True


def test_default_adjust_and_existing_dataset_adjust_wins(lake):
    calls = []
    fetch_inputs("600519\nM0", _fake(calls), today=TODAY)
    by_sym = {c[1]: c[5] for c in calls}
    assert by_sym == {"600519": "qfq", "M0": ""}
    # 已有数据集是不复权时，补缺沿用已有口径，不默认改 qfq
    datalake.write_bars(_rows("2026-06-01", "2026-12-27"), symbol="000002", exchange="SZSE",
                        interval="d", market="stock", source="fake", adjust="")
    calls.clear()
    fetch_inputs("000002", _fake(calls), today=TODAY)
    assert calls[0][5] == ""


def test_symbol_list_file_and_ohlc_file_detection(tmp_path):
    txt = tmp_path / "list.txt"
    txt.write_text("豆粕\n600519\n", encoding="utf-8")
    assert parse_symbol_file(txt) == ["豆粕", "600519"]
    csv = tmp_path / "list.csv"
    csv.write_text("code,name\nM0,豆粕\nRB0,螺纹钢\n", encoding="utf-8")
    assert parse_symbol_file(csv) == ["M0", "RB0"]
    ohlc = tmp_path / "bars.csv"
    ohlc.write_text("date,open,high,low,close,volume\n2026-01-02,10,11,9,10.5,100\n",
                    encoding="utf-8")
    assert is_ohlc_file(ohlc) is True and is_ohlc_file(csv) is False


def test_cli_fetch_chinese_batch_partial_and_watchlist(lake, monkeypatch, capsys):
    calls = []
    monkeypatch.setattr(data_import, "fetch", _fake(calls, fail={"RB0"}))
    # 明确对象无模型也能取；两项中一项失败仍可查看（退出码 0），失败项单列
    assert data_import.main(["fetch", "豆粕", "RB0"]) == 0
    out = capsys.readouterr().out
    assert "M0" in out and "RB0" in out
    # 已有自选走同一路径
    (lake / "watchlist.json").write_text(
        json.dumps([{"code": "000001", "market": "index"}]), encoding="utf-8")
    calls.clear()
    assert data_import.main(["fetch", "--watchlist"]) == 0
    assert [c[0] for c in calls] == ["index"]


def test_adjusted_fetch_never_truncates_existing_history(lake):
    datalake.write_bars(_rows("2024-01-02", "2026-12-27", adj="qfq"), symbol="600519",
                        exchange="SSE", interval="d", market="stock",
                        source="fake", adjust="qfq")
    calls = []
    # 显式只要近一段也不能把已有历史 replace 掉：起点自动扩到已有起点
    res = fetch_inputs("600519", _fake(calls), today=TODAY,
                       start="2026-01-01", update=True)
    assert res["items"][0]["ok"] is True
    assert calls[0][3] == "2024-01-02"


def test_invalid_interval_and_range_are_item_errors_not_batch_crash(lake):
    reqs = parse_requests("M0近一年7分钟\nRB0", today=TODAY)
    assert reqs[0]["status"] == "error" and reqs[1]["status"] == "ready"
    reqs = parse_requests("M0", start="2026-12-27", end="2025-01-01", today=TODAY)
    assert reqs[0]["status"] == "error"
    # 不支持的组合（指数分钟线）归 errors，不进可重试清单
    calls = []
    res = fetch_inputs("idx:000001", _fake(calls), today=TODAY, interval="5m")
    assert calls == [] and res["failed"] == [] and len(res["errors"]) == 1


def test_cli_fetch_symbol_file_and_old_cli_kept(lake, monkeypatch, tmp_path):
    calls = []
    monkeypatch.setattr(data_import, "fetch", _fake(calls))
    lst = tmp_path / "list.txt"
    lst.write_text("M0\n600519\n", encoding="utf-8")
    assert data_import.main(["fetch", "--file", str(lst)]) == 0
    assert [c[1] for c in calls] == ["M0", "600519"]
    # 旧 OHLC 文件导入能力保留（经 fetch --file 与旧 file 子命令都行）
    ohlc = tmp_path / "bars.csv"
    ohlc.write_text("date,open,high,low,close,volume\n2026-01-02,10,11,9,10.5,100\n",
                    encoding="utf-8")
    assert data_import.main(["fetch", "--file", str(ohlc),
                             "--symbol", "MY", "--exchange", "CUSTOM"]) == 0
    assert datalake.query_bars(symbol="MY", interval="d").shape[0] == 1
    assert data_import.main(["file", "--path", str(ohlc),
                             "--symbol", "MY2", "--exchange", "CUSTOM"]) == 0
    # 旧 import 子命令保留
    calls.clear()
    assert data_import.main(["import", "--market", "futures", "--symbols", "I0",
                             "--interval", "d", "--adjust", "none"]) == 0
    assert [c[1] for c in calls] == ["I0"]
