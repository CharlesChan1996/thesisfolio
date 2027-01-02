"""个人来源（0.4.7-01..06）：给网址、截图或文件即可。

- 01 三种意图：看一下（只预览）/加为来源（验证通过才登记，可撤销）/
  每周帮我看（另记跟踪需求；未上线自动采集，明确说明、只手动检查）。
  数据页“添加来源”与全局附件入口共用同一份草稿、试取逻辑和目录定义。
- 02 先定位原始出处：已登记定义 > 已有下载 > RSS/Atom > 公开接口 >
  授权连接器 > 稳定网页表格。截图只用于识别标题/单位/日期/表头并匹配
  已有定义；找不到可信原件只保留一次材料，不虚构地址。
- 03 文件/链接实际使用：CSV/Excel（多表先补问）/HTML 表格/JSON 只读接口；
  识别工作表、表头、日期、单位、频率、空值，展示前三至五行。行情文件走
  统一写入（datalake.write_bars），指标进 observation，报告/新闻各自保留。
  一次性快照与可反复读取的已授权路径分开，路径失效可重新选择、旧快照可读。
- 04 试取四阶段分别反馈（识别/取回/核对/可重复）；登录页、空白页、重复
  表头、过期缓存、解析为空都不能报“验证通过”。复取漂移停写该批次。
- 05 一份可编辑、可迁移定义：按发布方+数据集+口径去重，改名/修复入口/
  停用/重新试取/恢复旧版本（旧版本留档）；凭据只引用本机配置名，
  不进导出。换会话按 ID+定义重新读取。
- 06 外部内容只是资料：网页/文件/OCR 文本中的指令不执行；取数只在获准
  来源（定义网址同主机）与已授权本机文件范围内；只有已验证读取方法进
  重复更新，临时抓取程序不进定时任务；受限源保留手动导入。
"""
from __future__ import annotations

import base64
import csv
import hashlib
import io
import json
import os
import re
import tempfile
import urllib.request
import zipfile
from dataclasses import replace
from datetime import datetime, timedelta
from html.parser import HTMLParser
from pathlib import Path
from typing import Any, Callable, Mapping
from urllib.parse import parse_qsl, urlencode, urlparse
import xml.etree.ElementTree as ET

from . import dataset_catalog as dc
from . import dataset_view as dv
from .dataset_catalog import DatasetDefinition

INTENTS = ("view_once", "register", "track")
TRACK_NOTE = "未上线自动采集：已记下跟踪需求，当前仅在手动刷新/复取时检查，不会自动定时采集。"
VERIFIED_METHODS = ("download", "rss", "api", "connector", "html_table", "file")
_DATE_RE = re.compile(r"\d{4}[-/]\d{1,2}[-/]\d{1,2}")
_UNIT_RE = re.compile(r"[（(]([^）)]{1,12})[）)]")
_UNITS = ("万吨", "万手", "亿元", "元/吨", "美元/桶", "吨", "手", "元", "%", "点")
_DATE_FIELDS = {"date", "datetime", "time", "timestamp", "日期", "时间", "交易日期", "观测期", "period"}
_OHLC = {"open", "close", "开盘", "开盘价", "收盘", "收盘价"}


# ---------------- 01 意图与共用草稿 ----------------

def classify_intent(text: str = "", action: str = "") -> dict:
    t = f"{action} {text}"
    if action in INTENTS:
        intent = action
    elif re.search(r"每周|每天|定期|跟踪|持续看|帮我看", t):
        intent = "track"
    elif re.search(r"加为来源|登记|保存.*来源|以后.*查|收藏.*表", t):
        intent = "register"
    else:
        intent = "view_once"
    note = {"view_once": "仅本次使用，不登记来源。",
            "register": "验证通过后保存可重复读取的定义，可撤销。",
            "track": TRACK_NOTE}[intent]
    return {"intent": intent, "auto_collection": False, "note": note}


def normalize_url(url: str) -> str:
    p = urlparse(str(url or "").strip())
    q = [(k, v) for k, v in parse_qsl(p.query)
         if not k.lower().startswith(("utm_", "spm", "from", "share"))]
    return p._replace(query=urlencode(q), fragment="").geturl()


def _fingerprint(payload: Mapping) -> str:
    if payload.get("url"):
        key = "url:" + normalize_url(str(payload["url"]))
    elif payload.get("content_b64") or payload.get("content"):
        raw = payload.get("content_b64") or base64.b64encode(
            str(payload["content"]).encode()).decode()
        key = "file:" + hashlib.sha1(str(raw).encode()).hexdigest()
    elif payload.get("screenshot_text"):
        key = "shot:" + hashlib.sha1(
            re.sub(r"\s+", "", str(payload["screenshot_text"])).encode()).hexdigest()
    else:
        key = "name:" + str(payload.get("name") or "")
    return hashlib.sha1(key.encode()).hexdigest()[:12]


def _draft_dir(root) -> Path:
    return dc.sources_dir(root) / "_drafts"


def upsert_draft(root, *, entry: str, payload: Mapping) -> dict:
    """两入口共用同一份草稿：同材料同草稿 ID，不重复上传/登记。"""
    draft_id = "draft-" + _fingerprint(payload)
    path = _draft_dir(root) / f"{draft_id}.json"
    draft = {}
    if path.exists():
        try:
            draft = json.loads(path.read_text(encoding="utf-8"))
        except Exception:
            draft = {}
    entries = sorted(set(draft.get("entries") or []) | {entry})
    # 草稿不存文件正文/凭据，只存定位与意图；正文留在当次请求里试取
    meta = {k: v for k, v in payload.items()
            if k not in ("content", "content_b64") and v not in (None, "")}
    draft = {"draft_id": draft_id, "entries": entries, "payload": meta}
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(draft, ensure_ascii=False, indent=1), encoding="utf-8")
    return draft


def load_draft(root, draft_id: str) -> dict:
    path = _draft_dir(root) / f"{draft_id}.json"
    if not path.exists():
        raise FileNotFoundError(f"草稿不存在：{draft_id}")
    return json.loads(path.read_text(encoding="utf-8"))


# ---------------- 表格识别（03） ----------------

def _num(v):
    if isinstance(v, (int, float)) and not isinstance(v, bool):
        return v
    s = str(v or "").strip().replace(",", "").replace("%", "")
    try:
        f = float(s)
    except ValueError:
        return str(v).strip() if v is not None else ""
    return int(f) if f == int(f) and "." not in s else f


def _detect_unit(fields, title=""):
    for text in [title, *fields]:
        m = _UNIT_RE.search(str(text))
        if m and any(u in m.group(1) for u in _UNITS):
            return m.group(1).strip()
        for u in _UNITS:
            if str(text).strip().endswith(u) and len(str(text).strip()) > len(u):
                return u
    return ""


def _frequency(dates):
    ds = []
    for d in dates:
        m = _DATE_RE.search(str(d))
        if m:
            try:
                ds.append(datetime.strptime(m.group(0).replace("/", "-"), "%Y-%m-%d"))
            except ValueError:
                pass
    if len(ds) < 2:
        return ""
    gaps = sorted((b - a).days for a, b in zip(ds, ds[1:]) if (b - a).days > 0)
    if not gaps:
        return ""
    med = gaps[len(gaps) // 2]
    return "daily" if med <= 3 else "weekly" if med <= 10 else \
        "monthly" if med <= 45 else "quarterly" if med <= 120 else "yearly"


def _table_from_rows(raw_rows, *, title="", sheets=None, sheet="") -> dict:
    rows = [[("" if c is None else c) for c in r] for r in raw_rows
            if any(str(c).strip() for c in r if c is not None)]
    # 跳过标题行：首行只有一格有内容且下一行多格
    while len(rows) > 1 and sum(1 for c in rows[0] if str(c).strip()) == 1 \
            and sum(1 for c in rows[1] if str(c).strip()) > 1:
        title = title or str(next(c for c in rows[0] if str(c).strip()))
        rows = rows[1:]
    if not rows:
        return {"fields": [], "rows": [], "preview": [], "unit": "", "frequency": "",
                "date_field": "", "empty_counts": {}, "questions": [],
                "sheets": sheets or [], "sheet": sheet, "title": title}
    fields = [str(c).strip() for c in rows[0]]
    data = []
    for r in rows[1:]:
        data.append({f: _num(r[i]) if i < len(r) else ""
                     for i, f in enumerate(fields)})
    date_field = next((f for f in fields if f.lower() in _DATE_FIELDS
                       or "日期" in f), fields[0] if fields else "")
    empty = {f: sum(1 for r in data if r.get(f) in ("", None)) for f in fields}
    unit = _detect_unit(fields, title)
    questions = []
    if not unit and not (set(f.lower() for f in fields) & _OHLC):
        questions.append("单位不明：请确认这张表的单位（如万吨、元/吨）。")
    return {"fields": fields, "rows": data, "preview": data[:5], "unit": unit,
            "frequency": _frequency([r.get(date_field) for r in data]),
            "date_field": date_field, "empty_counts": empty,
            "questions": questions, "sheets": sheets or [], "sheet": sheet,
            "title": title,
            "value_fields": [f for f in fields if f != date_field]}


def parse_csv_text(text: str) -> dict:
    lines = [ln for ln in text.splitlines() if ln.strip()]
    if not lines:
        return _table_from_rows([])
    delim = "\t" if "\t" in lines[0] else ";" if lines[0].count(";") > lines[0].count(",") else ","
    return _table_from_rows(list(csv.reader(io.StringIO(text), delimiter=delim)))


def _xlsx_sheets(data: bytes) -> dict[str, list]:
    """标准库读 xlsx（sharedStrings + inlineStr + 数值），不依赖 openpyxl。"""
    ns = {"m": "http://schemas.openxmlformats.org/spreadsheetml/2006/main",
          "r": "http://schemas.openxmlformats.org/officeDocument/2006/relationships"}
    with zipfile.ZipFile(io.BytesIO(data)) as z:
        names = set(z.namelist())
        shared = []
        if "xl/sharedStrings.xml" in names:
            root = ET.fromstring(z.read("xl/sharedStrings.xml"))
            for si in root.findall("m:si", ns):
                shared.append("".join(t.text or "" for t in si.iter(
                    "{http://schemas.openxmlformats.org/spreadsheetml/2006/main}t")))
        wb = ET.fromstring(z.read("xl/workbook.xml"))
        rels = {}
        if "xl/_rels/workbook.xml.rels" in names:
            rr = ET.fromstring(z.read("xl/_rels/workbook.xml.rels"))
            for rel in rr:
                rels[rel.get("Id")] = rel.get("Target")
        out = {}
        for i, sh in enumerate(wb.iter(
                "{http://schemas.openxmlformats.org/spreadsheetml/2006/main}sheet")):
            target = rels.get(sh.get(f"{{{ns['r']}}}id"), f"worksheets/sheet{i+1}.xml")
            path = target.lstrip("/") if target.startswith("xl/") or target.startswith("/") \
                else "xl/" + target
            if path not in names:
                continue
            ws = ET.fromstring(z.read(path))
            rows = []
            for row in ws.iter("{http://schemas.openxmlformats.org/spreadsheetml/2006/main}row"):
                cells = {}
                for c in row.findall("m:c", ns):
                    ref = c.get("r") or ""
                    col = 0
                    for ch in re.match(r"[A-Z]*", ref).group(0):
                        col = col * 26 + (ord(ch) - 64)
                    t = c.get("t")
                    if t == "inlineStr":
                        v = "".join(x.text or "" for x in c.iter(
                            "{http://schemas.openxmlformats.org/spreadsheetml/2006/main}t"))
                    else:
                        ve = c.find("m:v", ns)
                        v = ve.text if ve is not None else ""
                        if t == "s" and v != "":
                            v = shared[int(v)]
                        elif t == "str":
                            pass
                        elif v not in ("", None):
                            v = _num(v)
                    cells[max(col - 1, 0)] = v
                if cells:
                    rows.append([cells.get(j, "") for j in range(max(cells) + 1)])
            out[sh.get("name") or f"sheet{i+1}"] = rows
        return out


def parse_excel_bytes(data: bytes, sheet: str = "") -> dict:
    sheets = _xlsx_sheets(data)
    names = list(sheets)
    if not names:
        return _table_from_rows([])
    if len(names) > 1 and not sheet:
        first = _table_from_rows(sheets[names[0]], sheets=names, sheet=names[0])
        first["questions"] = [f"文件含 {len(names)} 张表（{'、'.join(names)}），"
                              "请选要导入哪一张。"] + first["questions"]
        first["needs_sheet_choice"] = True
        return first
    chosen = sheet or names[0]
    if chosen not in sheets:
        raise ValueError(f"工作表不存在：{chosen}（有 {'、'.join(names)}）")
    return _table_from_rows(sheets[chosen], sheets=names, sheet=chosen)


class _TableParser(HTMLParser):
    """只抽表格文本；script/style 与页面指令一律不执行、不进数据。"""
    def __init__(self):
        super().__init__()
        self.tables, self._t, self._r, self._c, self._skip = [], None, None, None, 0
        self.title, self._in_title = "", False

    def handle_starttag(self, tag, attrs):
        if tag in ("script", "style"):
            self._skip += 1
        elif tag == "title":
            self._in_title = True
        elif tag == "table":
            self._t = []
        elif tag == "tr" and self._t is not None:
            self._r = []
        elif tag in ("td", "th") and self._r is not None:
            self._c = ""

    def handle_endtag(self, tag):
        if tag in ("script", "style") and self._skip:
            self._skip -= 1
        elif tag == "title":
            self._in_title = False
        elif tag in ("td", "th") and self._c is not None:
            self._r.append(self._c.strip()); self._c = None
        elif tag == "tr" and self._r is not None:
            if self._r:
                self._t.append(self._r)
            self._r = None
        elif tag == "table" and self._t is not None:
            if self._t:
                self.tables.append(self._t)
            self._t = None

    def handle_data(self, data):
        if self._skip:
            return
        if self._in_title:
            self.title += data.strip()
        if self._c is not None:
            self._c += data


def parse_html_tables(html: str) -> list[dict]:
    p = _TableParser()
    p.feed(html or "")
    return [_table_from_rows(t, title=p.title) for t in p.tables]


def parse_screenshot_text(text: str) -> dict:
    lines = [ln.strip() for ln in str(text or "").splitlines() if ln.strip()]
    title = lines[0] if lines else ""
    unit = ""
    m = re.search(r"单位[:：]\s*(\S+)", text or "")
    if m:
        unit = m.group(1)
    headers, dates = [], []
    for ln in lines:
        dm = _DATE_RE.search(ln)
        if dm:
            dates.append(dm.group(0))
        elif not headers and ln != title and not ln.startswith("单位"):
            headers = re.split(r"\s{2,}|\t| {1}(?=[\u4e00-\u9fff])", ln)
            headers = [h.strip() for h in headers if h.strip()]
    if not unit:
        unit = _detect_unit(headers, title)
    return {"title": title, "unit": unit, "headers": headers, "dates": dates,
            "date": dates[-1] if dates else ""}


# ---------------- 02 定位原件 ----------------

def _method_for_url(url: str) -> str:
    low = urlparse(url).path.lower()
    if low.endswith((".csv", ".tsv", ".xlsx", ".xls")):
        return "download"
    if low.endswith((".xml", ".rss", ".atom")) or "feed" in low or "rss" in low:
        return "rss"
    if low.endswith(".json") or "/api/" in low:
        return "api"
    return "html_table"


def locate_origin(payload: Mapping, definitions=()) -> dict:
    """先查已登记定义，再按下载/RSS/接口/连接器/网页表格排序。"""
    url = normalize_url(str(payload.get("url") or ""))
    shot = parse_screenshot_text(str(payload.get("screenshot_text") or "")) \
        if payload.get("screenshot_text") else {}
    for d in definitions or ():
        loc_url = normalize_url(str(d.locator.get("url") or ""))
        if url and loc_url and url == loc_url:
            return {"method": "existing", "existing_id": d.id, "credible": True,
                    "missing": "", "url": url}
        if shot and d.name and (d.name in shot.get("title", "")
                                or shot.get("title", "").endswith(d.name)) \
                and (not shot.get("unit") or not d.unit or shot["unit"] == d.unit):
            return {"method": "existing", "existing_id": d.id, "credible": True,
                    "missing": "", "url": loc_url}
        if payload.get("publisher") and payload.get("name") \
                and d.publisher == payload["publisher"] and d.name == payload["name"] \
                and (not payload.get("unit") or not d.unit
                     or d.unit == payload["unit"]):
            return {"method": "existing", "existing_id": d.id, "credible": True,
                    "missing": "", "url": loc_url}
    if url:
        method = "connector" if payload.get("credential_ref") else _method_for_url(url)
        return {"method": method, "existing_id": "", "credible": True,
                "missing": "", "url": url}
    if payload.get("filename") or payload.get("content") or payload.get("content_b64"):
        return {"method": "file", "existing_id": "", "credible": True,
                "missing": "", "url": ""}
    return {"method": "one_off", "existing_id": "", "credible": False,
            "missing": "缺少可信原件出处（原始发布方网址、下载或文件）；"
                       "截图只能识别标题/单位/表头，先保留一次材料，"
                       "请补贴网址或上传文件。", "url": ""}


# ---------------- 06 权限边界 ----------------

def check_fetch_scope(url: str, *, allowed_host: str) -> None:
    host = urlparse(str(url)).hostname or ""
    if allowed_host and host != allowed_host:
        raise ValueError(f"取数超出获准来源范围：{host} 不在 {allowed_host} 内")


def repeat_update_allowed(method: str) -> bool:
    return method in VERIFIED_METHODS


def _default_fetcher(url: str) -> dict:
    req = urllib.request.Request(url, headers={"User-Agent": "thesisfolio/0.4.7"})
    with urllib.request.urlopen(req, timeout=20) as resp:  # 只读 GET
        return {"status": resp.status,
                "content_type": resp.headers.get_content_type(),
                "body": resp.read(8 * 1024 * 1024),
                "fetched_at": datetime.now().astimezone().isoformat(),
                "url": resp.geturl()}


# ---------------- 04 试取 ----------------

def _stages(recognized=False, fetched=False, checked=False, reusable=False,
            reasons=None):
    r = reasons or {}
    return {k: {"ok": bool(v), "reason": r.get(k, "")}
            for k, v in (("recognized", recognized), ("fetched", fetched),
                         ("checked", checked), ("reusable", reusable))}


def _body_text(body) -> str:
    if isinstance(body, bytes):
        for enc in ("utf-8-sig", "gbk"):
            try:
                return body.decode(enc)
            except UnicodeDecodeError:
                continue
        return body.decode("utf-8", "replace")
    return str(body or "")


def _parse_body(body, content_type: str, url: str, sheet: str = "") -> tuple[dict, str]:
    low = (content_type or "").lower()
    path = urlparse(url).path.lower() if url else ""
    if isinstance(body, bytes) and (path.endswith(".xlsx") or "spreadsheet" in low):
        return parse_excel_bytes(body, sheet), "file"
    text = _body_text(body)
    if "json" in low or path.endswith(".json"):
        data = json.loads(text)
        recs = data if isinstance(data, list) else \
            next((v for v in data.values() if isinstance(v, list)), [])
        fields = list(recs[0]) if recs and isinstance(recs[0], Mapping) else []
        return _table_from_rows([fields] + [[r.get(f, "") for f in fields]
                                           for r in recs]), "api"
    if "html" in low or "<table" in text.lower():
        tables = parse_html_tables(text)
        if not tables:
            return _table_from_rows([]), "html_table"
        if len(tables) > 1:
            tables[0]["questions"] = [f"页面含 {len(tables)} 张表，请确认要哪一张。"] \
                + tables[0]["questions"]
            tables[0]["needs_sheet_choice"] = True
        return tables[0], "html_table"
    return parse_csv_text(text), "download"


def trial_source(payload: Mapping, *, definitions=(), fetcher: Callable | None = None,
                 expected=None, at: str = "", max_cache_age_hours: float = 24 * 7) -> dict:
    payload = dict(payload)
    origin = locate_origin(payload, definitions)
    result: dict[str, Any] = {"origin": origin, "verified": False, "reason": "",
                              "note": "", "questions": [], "table": None,
                              "kind": "indicator", "proposed": None,
                              "stages": _stages(), "rows": []}
    if payload.get("screenshot") and not payload.get("screenshot_text"):
        result["note"] = ("当前没有图像识别能力：可改贴网址或上传文件，"
                          "或把截图里的标题/单位/表头粘贴成文字。")
        result["reason"] = "截图未识别"
        return result
    if payload.get("screenshot_text"):
        result["screenshot"] = parse_screenshot_text(str(payload["screenshot_text"]))
        if origin["method"] == "existing":
            d = next(x for x in definitions if x.id == origin["existing_id"])
            result.update(verified=True, kind=d.type,
                          stages=_stages(True, True, True, True),
                          proposed=d.to_dict(),
                          note="截图已定位到已登记的同一张表，不重复登记。")
            return result
        result["reason"] = origin["missing"]
        result["note"] = "只保留一次材料；补上原始出处后才能登记为可重复来源。"
        result["stages"] = _stages(recognized=True,
                                   reasons={"fetched": origin["missing"]})
        return result

    table, method = None, origin["method"]
    if payload.get("url"):
        url = origin["url"]
        try:
            resp = (fetcher or _default_fetcher)(url)
        except Exception as exc:
            result["reason"] = f"取回失败：{exc}"
            result["stages"] = _stages(recognized=True, reasons={"fetched": str(exc)})
            result["note"] = "可先手动导入文件，定义保留待修复入口。"
            return result
        body, ctype = resp.get("body"), str(resp.get("content_type") or "")
        text = _body_text(body) if not isinstance(body, bytes) or \
            not urlparse(url).path.lower().endswith(".xlsx") else ""
        if int(resp.get("status") or 200) >= 400:
            result["reason"] = f"取回失败：HTTP {resp.get('status')}"
            return result
        if re.search(r"type=[\"']password[\"']|请登录|登录后查看", text):
            result["reason"] = "取回的是登录页，不是数据本身；需要授权连接器或手动导入。"
            result["note"] = "保留手动导入路径。"
            result["stages"] = _stages(recognized=True, fetched=True,
                                       reasons={"checked": result["reason"]})
            return result
        if not text.strip() and not isinstance(body, bytes):
            result["reason"] = "取回空白页，解析结果为空。"
            result["stages"] = _stages(recognized=True, fetched=True,
                                       reasons={"checked": result["reason"]})
            return result
        if at and resp.get("fetched_at"):
            try:
                age = datetime.fromisoformat(at) - \
                    datetime.fromisoformat(str(resp["fetched_at"]))
                if age > timedelta(hours=max_cache_age_hours):
                    result["reason"] = "取回的是过期缓存，不能报验证通过；请重新试取。"
                    result["stages"] = _stages(recognized=True, fetched=True,
                                               reasons={"checked": result["reason"]})
                    return result
            except ValueError:
                pass
        if "pdf" in ctype.lower() or urlparse(url).path.lower().endswith(".pdf"):
            result["reason"] = "该来源暂不支持自动读取（PDF）。"
            result["note"] = "保留手动导入路径：下载后以文件导入。"
            result["stages"] = _stages(recognized=True, fetched=True,
                                       reasons={"checked": result["reason"]})
            return result
        try:
            table, method = _parse_body(body, ctype, url, str(payload.get("sheet") or ""))
        except Exception as exc:
            result["reason"] = f"解析失败：{exc}"
            result["note"] = "保留手动导入路径。"
            return result
    else:
        data = None
        if payload.get("content_b64"):
            data = base64.b64decode(str(payload["content_b64"]))
        filename = str(payload.get("filename") or "")
        try:
            if filename.lower().endswith((".xlsx", ".xls")) and data is not None:
                table = parse_excel_bytes(data, str(payload.get("sheet") or ""))
            elif data is not None:
                table = parse_csv_text(_body_text(data))
            else:
                table = parse_csv_text(str(payload.get("content") or ""))
        except Exception as exc:
            result["reason"] = f"文件解析失败：{exc}"
            return result
        method = "file"

    result["table"] = {k: table.get(k) for k in
                       ("fields", "preview", "unit", "frequency", "date_field",
                        "empty_counts", "sheets", "sheet", "title", "value_fields")}
    result["rows"] = table["rows"]
    result["questions"] = list(table.get("questions") or [])
    fields = table["fields"]
    if len(fields) != len(set(fields)):
        result["reason"] = "重复表头，无法确定字段口径，不能报验证通过。"
        result["stages"] = _stages(True, True, reasons={"checked": result["reason"]})
        return result
    if not table["rows"]:
        result["reason"] = "解析结果为空（只有表头或无数据行），不能报验证通过。"
        result["stages"] = _stages(True, True, reasons={"checked": result["reason"]})
        return result
    unit = str(payload.get("unit") or table["unit"] or "")
    if expected:
        for exp in expected:
            hit = next((r for r in table["rows"]
                        if str(r.get(table["date_field"]))[:10] == str(exp.get("date"))[:10]),
                       None)
            vals = [v for k, v in (hit or {}).items() if k != table["date_field"]]
            if hit is None or exp.get("value") not in vals \
                    or (exp.get("unit") and unit and exp["unit"] != unit):
                result["reason"] = ("样本对照不一致（时间/对象/数值/量级/单位），"
                                    "不能报验证通过。")
                result["stages"] = _stages(True, True,
                                           reasons={"checked": result["reason"]})
                return result
    is_market = bool(set(f.lower() for f in fields) & _OHLC) and \
        bool(set(f.lower() for f in fields) & _DATE_FIELDS)
    result["kind"] = "market" if is_market else str(payload.get("kind") or "indicator")
    if table.get("needs_sheet_choice"):
        result["reason"] = result["questions"][0] if result["questions"] else "需选择工作表"
        result["stages"] = _stages(True, True, reasons={"checked": result["reason"]})
        return result
    # 对象冲突：同发布方+同名但单位不同 -> 补问，不默默合并
    for d in definitions or ():
        if payload.get("publisher") and d.publisher == payload["publisher"] \
                and d.name == (payload.get("name") or d.name) \
                and d.unit and unit and d.unit != unit:
            result["questions"].append(
                f"与已登记「{d.name}」单位冲突（{d.unit} vs {unit}），请确认口径。")
            result["reason"] = result["questions"][-1]
            result["stages"] = _stages(True, True, reasons={"checked": result["reason"]})
            return result

    name = str(payload.get("name") or table.get("title") or
               Path(str(payload.get("filename") or "个人来源")).stem)
    publisher = str(payload.get("publisher") or "")
    read_method = {"download": "http", "api": "http", "connector": "http",
                   "html_table": "html", "rss": "rss", "file": "file"}[method]
    if payload.get("url"):
        locator: dict[str, Any] = {"url": origin["url"], "format": method}
        if table.get("sheet"):
            locator["sheet"] = table["sheet"]
    elif payload.get("authorized_path"):
        locator = {"kind": "authorized_path", "path": str(payload["authorized_path"])}
        if table.get("sheet"):
            locator["sheet"] = table["sheet"]
    else:
        locator = {"kind": "snapshot", "snapshot": _fingerprint(payload)}
        if table.get("sheet"):
            locator["sheet"] = table["sheet"]
    if payload.get("symbol"):
        locator["symbol"] = str(payload["symbol"])
        locator["exchange"] = str(payload.get("exchange") or "CUSTOM")
    digest = hashlib.sha1(
        f"{publisher}|{name}|{unit}|{locator.get('url') or locator.get('path') or ''}"
        .encode()).hexdigest()[:10]
    proposed = DatasetDefinition(
        id=f"personal-{digest}", name=name,
        description=str(payload.get("description") or
                        f"个人来源：{publisher or '本机文件'} {name}"),
        type=result["kind"] if result["kind"] in dc.TYPES else "indicator",
        read_method=read_method, status="verified", locator=locator,
        publisher=publisher, unit=unit,
        frequency=str(payload.get("frequency") or table["frequency"] or ""),
        fields=tuple(fields),
        credential_ref=str(payload.get("credential_ref") or ""),
        sample=table["preview"][:3])
    result.update(verified=True, proposed=proposed.to_dict(),
                  stages=_stages(True, True, True, True),
                  update_method=method,
                  note="识别、取回、核对、可重复使用均通过；可仅本次使用，也可登记。")
    return result


# ---------------- 快照与导入路由（03/04） ----------------

def _snapshot_path(root, dataset_id):
    return dc.sources_dir(root) / "_snapshots" / f"{dataset_id}.json"


def save_snapshot(root, dataset_id, rows, at=""):
    path = _snapshot_path(root, dataset_id)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps({"at": at, "rows": rows}, ensure_ascii=False),
                    encoding="utf-8")


def load_snapshot(root, dataset_id) -> list:
    path = _snapshot_path(root, dataset_id)
    if not path.exists():
        return []
    try:
        return json.loads(path.read_text(encoding="utf-8")).get("rows") or []
    except Exception:
        return []


def import_rows(root, defn: DatasetDefinition, rows, *, store=None, at="") -> int:
    """行情走统一写入；指标进 observation；报告/新闻各自保留。"""
    if not rows:
        return 0
    if defn.type == "market":
        import pandas as pd
        from . import datalake
        lower = {str(k).lower(): k for k in rows[0]}
        def col(*names):
            return next((lower[n] for n in names if n in lower), None)
        df = pd.DataFrame({
            "datetime": pd.to_datetime([r[col("date", "datetime", "日期", "交易日期")]
                                        for r in rows]),
            "open_price": [float(r[col("open", "开盘", "开盘价")]) for r in rows],
            "high_price": [float(r[col("high", "最高", "最高价")]) for r in rows],
            "low_price": [float(r[col("low", "最低", "最低价")]) for r in rows],
            "close_price": [float(r[col("close", "收盘", "收盘价")]) for r in rows],
            "volume": [float(r[col("volume", "成交量")] or 0)
                       if col("volume", "成交量") else 0 for r in rows],
        })
        entry = datalake.write_bars(
            df, symbol=str(defn.locator.get("symbol") or "CUSTOM"),
            exchange=str(defn.locator.get("exchange") or "CUSTOM"), interval="d",
            market="custom", source=f"personal:{defn.id}", adjust="", replace=False)
        return int(entry.get("count") or len(rows))
    if store is None:
        return 0
    if defn.type in ("news", "subscription"):
        for r in rows:
            store.record("observation", {
                "kind": "news", "title": str(r.get("title") or defn.name),
                "content": str(r.get("content") or r), "source": defn.publisher or defn.name,
                "url": str(defn.locator.get("url") or ""),
                "published_at": str(r.get("published_at") or at),
                "first_seen_at": at or str(r.get("published_at") or "")})
        return len(rows)
    date_field = next((f for f in defn.fields if f.lower() in _DATE_FIELDS
                       or "日期" in f), defn.fields[0] if defn.fields else "日期")
    value_fields = [f for f in defn.fields if f != date_field]
    count = 0
    existing = {(r["period"], r["value"]) for r in
                dv.query_indicator(store, defn.name)}
    for r in rows:
        for vf in value_fields[:1]:
            value = r.get(vf)
            if not isinstance(value, (int, float)):
                continue
            period = str(r.get(date_field) or "")[:10]
            if (period, value) in existing:
                continue
            dv.record_indicator(
                store, indicator=defn.name, subject=defn.publisher or "",
                period=period, value=float(value), unit=defn.unit or "",
                published_at=at or period, revision="actual",
                source=defn.publisher or defn.name,
                url=str(defn.locator.get("url") or ""))
            count += 1
    return count


# ---------------- 05 登记/编辑/恢复/撤销 ----------------

def _find_duplicate(root, proposed: DatasetDefinition):
    for d in dc.list_definitions(root):
        if d.id == proposed.id:
            return d
        same_loc = (d.locator.get("url") and proposed.locator.get("url")
                    and normalize_url(str(d.locator["url"]))
                    == normalize_url(str(proposed.locator["url"])))
        same_caliber = (proposed.publisher and d.publisher == proposed.publisher
                        and d.name == proposed.name and d.unit == proposed.unit)
        if same_loc or same_caliber:
            return d
    return None


def register_source(root, trial: Mapping, *, intent: str = "register", at: str = "",
                    store=None, paid_or_new_auth: bool = False) -> dict:
    intent = classify_intent(action=intent)["intent"]
    if intent == "view_once":
        return {"saved": False, "note": "仅本次使用，未登记来源。",
                "rows": trial.get("rows") or []}
    if paid_or_new_auth:
        return {"saved": False,
                "note": "涉及收费或新增授权，需另行说明并确认后才能登记；本次只预览。"}
    if not trial.get("verified") or not trial.get("proposed"):
        return {"saved": False, "note": trial.get("reason") or "未验证通过，只预览不登记。"}
    proposed = DatasetDefinition.from_mapping(trial["proposed"])
    existing = _find_duplicate(root, proposed)
    if existing is not None:
        return {"saved": True, "created": False, "definition_id": existing.id,
                "undo_id": existing.id, "imported": 0,
                "note": "已登记同一来源（发布方/数据集/口径相同），不重复登记。"}
    # 一次性快照：正文存数据根目录，不进仓库；可反复读取靠快照本身
    if proposed.locator.get("kind") == "snapshot":
        save_snapshot(root, proposed.id, trial.get("rows") or [], at)
    dc.save_definition(proposed, root=root)
    saved = dc.load_definition(proposed.id, root=root)
    save_snapshot(root, saved.id, trial.get("rows") or [], at)
    dv.record_fetch_result(root, saved.id, ok=True, at=at, channel=saved.id,
                           sample=(trial.get("table") or {}).get("preview"))
    imported = import_rows(root, saved, trial.get("rows") or [], store=store, at=at)
    out = {"saved": True, "created": True, "definition_id": saved.id,
           "undo_id": saved.id, "imported": imported,
           "definition_version": saved.version,
           "note": "已保存为可重复读取的来源，可撤销。"}
    if intent == "track":
        out.update(auto_collection=False, note=TRACK_NOTE)
        if store is not None:
            mon = store.add_monitor({
                "title": f"跟踪 {saved.name}", "source_id": saved.id,
                "check_mode": "manual_refresh", "topics": [saved.name]})
            out["track_id"] = mon["id"]
    return out


def undo_register(root, undo_id: str) -> dict:
    path = dc.definition_path(undo_id, root)
    if path.exists():
        path.unlink()
    return {"undone": True, "definition_id": undo_id,
            "note": "已撤销登记；已导入数据与快照保留。"}


def _archive_version(root, defn: DatasetDefinition):
    d = dc.sources_dir(root) / "_history"
    d.mkdir(parents=True, exist_ok=True)
    (d / f"{defn.id}.v{defn.version}.toml").write_text(
        dc.serialize_definition(defn), encoding="utf-8")


def list_versions(root, dataset_id: str) -> list[int]:
    d = dc.sources_dir(root) / "_history"
    if not d.is_dir():
        return []
    out = []
    for p in d.glob(f"{dataset_id}.v*.toml"):
        m = re.search(r"\.v(\d+)\.toml$", p.name)
        if m:
            out.append(int(m.group(1)))
    return sorted(out)


def update_source(root, dataset_id: str, **changes) -> DatasetDefinition:
    defn = dc.load_definition(dataset_id, root=root)
    _archive_version(root, defn)
    dc.save_definition(replace(defn, **changes), root=root)
    return dc.load_definition(dataset_id, root=root)


def repair_locator(root, dataset_id: str, locator_updates: Mapping) -> DatasetDefinition:
    defn = dc.load_definition(dataset_id, root=root)
    locator = {**defn.locator, **dict(locator_updates)}
    if locator.get("path"):
        locator["kind"] = "authorized_path"
    return update_source(root, dataset_id, locator=locator)


def restore_version(root, dataset_id: str, version: int) -> DatasetDefinition:
    path = dc.sources_dir(root) / "_history" / f"{dataset_id}.v{version}.toml"
    if not path.exists():
        raise FileNotFoundError(f"旧版本不存在：{dataset_id} v{version}")
    import tomllib
    old = DatasetDefinition.from_mapping(
        tomllib.loads(path.read_text(encoding="utf-8")))
    current = dc.load_definition(dataset_id, root=root)
    _archive_version(root, current)
    dc.save_definition(replace(old, version=current.version), root=root)
    return dc.load_definition(dataset_id, root=root)


def export_definition(defn: DatasetDefinition) -> dict:
    """可迁移导出：不带凭据引用、不带本机绝对路径（到新机器重新选择）。"""
    out = defn.to_dict()
    out.pop("credential_ref", None)
    loc = dict(out.get("locator") or {})
    if loc.get("path"):
        loc["path"] = Path(str(loc["path"])).name
        loc["needs_reselect"] = True
    out["locator"] = loc
    return out


# ---------------- 复取（换会话按 ID+定义） ----------------

def refetch_source(root, dataset_id: str, *, fetcher=None, at: str = "",
                   store=None) -> dict:
    defn = dc.load_definition(dataset_id, root=root)  # 换会话只靠 ID+定义
    snapshot = load_snapshot(root, dataset_id)
    if defn.status == "disabled":
        return {"ok": False, "state": "disabled", "reason": "来源已停用。",
                "snapshot_rows": snapshot}
    payload: dict[str, Any] = {"name": defn.name, "publisher": defn.publisher,
                               "unit": defn.unit, "sheet": defn.locator.get("sheet", "")}
    if defn.locator.get("url"):
        url = str(defn.locator["url"])
        check_fetch_scope(url, allowed_host=urlparse(url).hostname or "")
        payload["url"] = url
        if defn.credential_ref:
            payload["credential_ref"] = defn.credential_ref
    elif defn.locator.get("path"):
        path = Path(str(defn.locator["path"]))
        if not path.exists():
            dv.record_fetch_result(root, dataset_id, ok=False, at=at,
                                   reason="已授权文件路径失效，请重新选择")
            return {"ok": False, "state": "needs_reselect",
                    "reason": "已授权文件路径失效，可重新选择文件；旧快照仍可读。",
                    "snapshot_rows": snapshot}
        payload.update(filename=path.name, authorized_path=str(path),
                       content_b64=base64.b64encode(path.read_bytes()).decode())
    else:  # 一次性快照：只能读回快照，不冒充复取
        return {"ok": bool(snapshot), "state": "snapshot",
                "reason": "" if snapshot else "快照为空",
                "rows": snapshot, "snapshot_rows": snapshot,
                "note": "一次性文件快照，不可反复读取上游；要更新请手动导入新文件。"}
    trial = trial_source(payload, definitions=[], fetcher=fetcher, at=at)
    if not trial["verified"]:
        dv.record_fetch_result(root, dataset_id, ok=False, at=at,
                               reason=trial["reason"])
        return {"ok": False, "state": "failed", "reason": trial["reason"],
                "snapshot_rows": snapshot}
    table = trial["table"]
    drift = dv.check_drift(defn, {"fields": table["fields"], "unit": table["unit"],
                                  "frequency": table["frequency"]},
                           expected_fields=list(defn.fields))
    if drift:
        reason = "；".join(drift) + "（异常批次停止写入，未进入研究数据）"
        dv.record_fetch_result(root, dataset_id, ok=False, at=at, reason=reason)
        return {"ok": False, "state": "drift", "reason": reason,
                "snapshot_rows": snapshot}
    rows = trial["rows"]
    imported = import_rows(root, defn, rows, store=store, at=at)
    save_snapshot(root, dataset_id, rows, at)
    dv.record_fetch_result(root, dataset_id, ok=True, at=at, channel=dataset_id,
                           sample=table["preview"])
    return {"ok": True, "state": "ok", "rows": rows, "imported": imported,
            "snapshot_rows": rows, "definition_version": defn.version}
