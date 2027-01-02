"""数据集定义（0.4.4-01）：目录定义与运行结果分开存放。

- 定义只描述“是什么、怎么读、地址/定位参数在哪”，按数据集存一份：
  `<数据根目录>/sources/<id>.toml`，路径跟随 THESISFOLIO_DATA_DIR。
- 最近获取、覆盖范围、样本运行结果等不写回定义；行情仍由 datalake 的
  bars/_overview.json 等记录，研究数据仍由 research.db 记录。
- 公开源表 research_desk/channels.tsv 的 71 项（41 RSS、24 网页、6 AKShare）
  导入后只是候选（status="candidate"），不标为已验证来源；候选真源仍是 TSV，
  不复制成 71 份定义文件。
- 现有行情降级顺序仍由 config/data_sources.toml 与 datacatalog.load_source_order 管理。
"""
from __future__ import annotations

import csv
import hashlib
import io
import json
import math
import os
import re
import tempfile
import tomllib
from dataclasses import dataclass, field, fields
from pathlib import Path
from typing import Any, Mapping

from . import paths

ROOT = Path(__file__).resolve().parents[1]
CHANNELS_FILE = ROOT / "research_desk" / "channels.tsv"

ID_PATTERN = re.compile(r"^[a-z][a-z0-9._-]{0,63}$")

READ_METHODS = ("parquet", "rss", "html", "akshare", "http", "file")
TYPES = ("market", "news", "indicator", "calendar", "subscription")
STATUSES = ("candidate", "verified", "disabled")

DEFAULT_TYPE_BY_READ_METHOD = {
    "parquet": "market",
    "rss": "subscription",
    "html": "subscription",
    "http": "subscription",
    "akshare": "news",
    "file": "indicator",
}

_REQUIRED_FIELDS = ("id", "name", "description", "read_method", "locator")


@dataclass(frozen=True)
class DatasetDefinition:
    """单个数据集的稳定定义；运行结果不在此处保存。"""

    id: str
    name: str
    description: str
    read_method: str
    locator: dict[str, Any]
    type: str = ""
    status: str = "candidate"
    category: str = ""
    unit: str = ""
    frequency: str = ""
    market: str = ""
    timezone: str = ""
    license: str = ""
    aliases: tuple[str, ...] = ()
    sample: Any = field(default_factory=list)
    version: int = 1
    upstream_coverage: str = ""
    publisher: str = ""
    fields: tuple[str, ...] = ()
    credential_ref: str = ""  # 只引用本机配置名，凭据值不进定义/导出/日志

    def __post_init__(self):
        _validate_id(self.id)
        for name in ("name", "description"):
            value = getattr(self, name)
            if not isinstance(value, str) or not value.strip():
                raise ValueError(f"数据集定义缺少 {name}")
        read_method = _as_text(self.read_method, "read_method").lower()
        if read_method not in READ_METHODS:
            raise ValueError(f"未知读取方式：{self.read_method}（支持 {', '.join(READ_METHODS)}）")
        dataset_type = _as_text(self.type, "type").lower() if self.type else DEFAULT_TYPE_BY_READ_METHOD[read_method]
        if dataset_type not in TYPES:
            raise ValueError(f"未知数据集类型：{self.type}（支持 {', '.join(TYPES)}）")
        status = _as_text(self.status, "status").lower() if self.status else "candidate"
        if status not in STATUSES:
            raise ValueError(f"未知状态：{self.status}（支持 {', '.join(STATUSES)}）")

        locator = _normalize_locator(self.locator)
        _reject_credential_values(locator)
        if read_method in ("rss", "html", "http"):
            url = locator.get("url")
            if not isinstance(url, str) or not url.strip():
                raise ValueError(f"{read_method} 定义必须在 locator 中提供 url")
        if read_method == "file" and not (locator.get("path") or locator.get("snapshot")):
            raise ValueError("file 定义必须在 locator 中提供 path（已授权路径）或 snapshot（一次性快照）")
        if self.credential_ref and not re.fullmatch(r"[A-Za-z0-9._-]{1,64}", str(self.credential_ref)):
            raise ValueError("credential_ref 只能是本机配置名，不能是凭据值")
        aliases = _normalize_aliases(self.aliases)

        for name in ("category", "unit", "frequency", "market", "timezone", "license", "upstream_coverage", "publisher", "credential_ref"):
            value = getattr(self, name)
            if value is not None and not isinstance(value, str):
                raise ValueError(f"{name} 必须是字符串")
        if not isinstance(dataset_type, str) or not dataset_type.strip():
            raise ValueError("type 不能为空")

        object.__setattr__(self, "name", self.name.strip())
        object.__setattr__(self, "description", self.description.strip())
        object.__setattr__(self, "read_method", read_method)
        object.__setattr__(self, "type", dataset_type)
        object.__setattr__(self, "status", status)
        object.__setattr__(self, "locator", locator)
        object.__setattr__(self, "aliases", aliases)
        if not isinstance(self.version, int) or isinstance(self.version, bool) or self.version < 1:
            raise ValueError("version 必须是 >=1 的整数（定义版本，与资料版本分开）")
        for name in ("category", "unit", "frequency", "market", "timezone", "license", "upstream_coverage", "publisher", "credential_ref"):
            value = getattr(self, name)
            object.__setattr__(self, name, value.strip() if isinstance(value, str) else "")
        object.__setattr__(self, "fields", _normalize_aliases(self.fields))

    @property
    def is_verified(self) -> bool:
        return self.status == "verified"

    @property
    def is_candidate(self) -> bool:
        return self.status == "candidate"

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "name": self.name,
            "description": self.description,
            "type": self.type,
            "read_method": self.read_method,
            "status": self.status,
            "locator": dict(self.locator),
            "category": self.category,
            "unit": self.unit,
            "frequency": self.frequency,
            "market": self.market,
            "timezone": self.timezone,
            "license": self.license,
            "aliases": list(self.aliases),
            "sample": self.sample,
            "version": self.version,
            "upstream_coverage": self.upstream_coverage,
            "publisher": self.publisher,
            "fields": list(self.fields),
            "credential_ref": self.credential_ref,
        }

    @classmethod
    def from_mapping(cls, data: Mapping[str, Any]) -> "DatasetDefinition":
        if not isinstance(data, Mapping):
            raise ValueError("数据集定义必须是映射")
        known = {f.name for f in fields(cls)}
        unknown = sorted(set(data) - known)
        if unknown:
            raise ValueError(
                f"定义包含未知字段 {unknown}；最近获取、覆盖范围等运行结果请另记，不写入定义文件"
            )
        missing = [name for name in _REQUIRED_FIELDS if name not in data]
        if missing:
            raise ValueError(f"数据集定义缺少必填字段：{', '.join(missing)}")
        return cls(
            id=data["id"],
            name=data["name"],
            description=data["description"],
            read_method=data["read_method"],
            locator=data["locator"],
            type=data.get("type", ""),
            status=data.get("status", "candidate"),
            category=data.get("category", ""),
            unit=data.get("unit", ""),
            frequency=data.get("frequency", ""),
            market=data.get("market", ""),
            timezone=data.get("timezone", ""),
            license=data.get("license", ""),
            aliases=data.get("aliases", ()),
            sample=data.get("sample", []),
            version=data.get("version", 1),
            upstream_coverage=data.get("upstream_coverage", ""),
            publisher=data.get("publisher", ""),
            fields=data.get("fields", ()),
            credential_ref=data.get("credential_ref", ""),
        )


def _as_text(value: Any, name: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"{name} 必须是非空字符串")
    return value.strip()


def _validate_id(dataset_id: str) -> None:
    if not isinstance(dataset_id, str) or not ID_PATTERN.fullmatch(dataset_id):
        raise ValueError(
            f"数据集 ID 不合法：{dataset_id!r}（须为小写字母开头，仅含 a-z0-9._-，最长 64 字符）"
        )


_CREDENTIAL_KEYS = {"password", "passwd", "token", "secret", "api_key", "apikey",
                    "access_key", "authorization", "cookie", "credential"}


def _reject_credential_values(locator: Mapping[str, Any]) -> None:
    for key in locator:
        if str(key).strip().lower() in _CREDENTIAL_KEYS:
            raise ValueError(
                f"locator.{key} 不能存凭据值；凭据只用 credential_ref 引用本机配置")


def _normalize_locator(locator: Any) -> dict[str, Any]:
    if not isinstance(locator, Mapping) or not locator:
        raise ValueError("数据集定义必须在 locator 中提供定位参数")
    out: dict[str, Any] = {}
    for key, value in locator.items():
        if not isinstance(key, str) or not key.strip():
            raise ValueError("locator 参数名必须是非空字符串")
        if value is None or (isinstance(value, str) and not value.strip()):
            raise ValueError(f"locator.{key} 不能为空")
        out[key.strip()] = value.strip() if isinstance(value, str) else value
    return out


def _normalize_aliases(aliases: Any) -> tuple[str, ...]:
    if aliases is None:
        return ()
    if isinstance(aliases, str):
        aliases = [aliases]
    if not isinstance(aliases, (list, tuple)):
        raise ValueError("aliases 必须是字符串列表")
    out: list[str] = []
    for item in aliases:
        if not isinstance(item, str) or not item.strip():
            raise ValueError("aliases 每项必须是非空字符串")
        value = item.strip()
        if value not in out:
            out.append(value)
    return tuple(out)


def sources_dir(root: Path | None = None) -> Path:
    base = Path(root).expanduser().resolve() if root is not None else paths.data_root()
    return base / "sources"


def definition_path(dataset_id: str, root: Path | None = None) -> Path:
    _validate_id(dataset_id)
    return sources_dir(root) / f"{dataset_id}.toml"


def _toml_key(key: str) -> str:
    return key if re.fullmatch(r"[A-Za-z0-9_-]+", key) else json.dumps(key, ensure_ascii=False)


def _toml_value(value: Any) -> str:
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, int):
        return str(value)
    if isinstance(value, float):
        if not math.isfinite(value):
            raise ValueError("定义中的浮点数必须是有限值")
        return repr(value)
    if isinstance(value, str):
        return json.dumps(value, ensure_ascii=False)
    if isinstance(value, (list, tuple)):
        return "[" + ", ".join(_toml_value(item) for item in value) + "]"
    if isinstance(value, Mapping):
        parts = [f"{_toml_key(str(k))} = {_toml_value(v)}" for k, v in value.items()]
        return "{ " + ", ".join(parts) + " }"
    raise ValueError(f"无法写入 TOML 的定义值类型：{type(value).__name__}")


def _is_table_sample(sample: Any) -> bool:
    return isinstance(sample, Mapping) or (
        isinstance(sample, (list, tuple))
        and bool(sample)
        and all(isinstance(item, Mapping) for item in sample)
    )


def serialize_definition(definition: DatasetDefinition) -> str:
    if not isinstance(definition, DatasetDefinition):
        raise TypeError("serialize_definition 需要 DatasetDefinition")
    lines: list[str] = [
        f"id = {_toml_value(definition.id)}",
        f"name = {_toml_value(definition.name)}",
        f"description = {_toml_value(definition.description)}",
        f"type = {_toml_value(definition.type)}",
        f"read_method = {_toml_value(definition.read_method)}",
        f"status = {_toml_value(definition.status)}",
        f"version = {_toml_value(definition.version)}",
    ]
    if definition.upstream_coverage:
        lines.append(f"upstream_coverage = {_toml_value(definition.upstream_coverage)}")
    for name in ("category", "unit", "frequency", "market", "timezone", "license", "publisher", "credential_ref"):
        value = getattr(definition, name)
        if value:
            lines.append(f"{name} = {_toml_value(value)}")
    if definition.fields:
        lines.append(f"fields = {_toml_value(list(definition.fields))}")
    if definition.aliases:
        lines.append(f"aliases = {_toml_value(list(definition.aliases))}")
    sample = definition.sample
    if sample not in (None, [], (), "") and not _is_table_sample(sample):
        lines.append(f"sample = {_toml_value(sample)}")

    lines.append("")
    lines.append("[locator]")
    for key in sorted(definition.locator):
        lines.append(f"{_toml_key(key)} = {_toml_value(definition.locator[key])}")

    if _is_table_sample(sample):
        if isinstance(sample, Mapping):
            lines.append("")
            lines.append("[sample]")
            for key in sorted(sample):
                lines.append(f"{_toml_key(str(key))} = {_toml_value(sample[key])}")
        else:
            for item in sample:
                lines.append("")
                lines.append("[[sample]]")
                for key in sorted(item):
                    lines.append(f"{_toml_key(str(key))} = {_toml_value(item[key])}")
    return "\n".join(lines) + "\n"


def save_definition(definition: DatasetDefinition, root: Path | None = None) -> Path:
    """按稳定 ID 写入一份定义（`<数据根>/sources/<id>.toml`），原子替换旧文件。"""
    if isinstance(definition, Mapping):
        definition = DatasetDefinition.from_mapping(definition)
    if not isinstance(definition, DatasetDefinition):
        raise TypeError("save_definition 需要 DatasetDefinition")
    path = definition_path(definition.id, root)
    if path.exists():
        try:
            existing = load_definition(definition.id, root)
        except Exception:
            existing = None
        if existing is not None and existing != definition:
            from dataclasses import replace as _replace
            definition = _replace(definition, version=max(definition.version, existing.version + 1))
    text = serialize_definition(definition)
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(prefix=f".{definition.id}.", suffix=".tmp", dir=path.parent)
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as fh:
            fh.write(text)
        os.replace(tmp_name, path)
    except Exception:
        try:
            os.unlink(tmp_name)
        except OSError:
            pass
        raise
    return path


def load_definition(dataset_id: str, root: Path | None = None) -> DatasetDefinition:
    path = definition_path(dataset_id, root)
    if not path.exists():
        raise FileNotFoundError(f"数据集定义不存在：{dataset_id}（{path}）")
    try:
        data = tomllib.loads(path.read_text(encoding="utf-8"))
    except tomllib.TOMLDecodeError as exc:
        raise ValueError(f"无法解析数据集定义 {path}：{exc}") from exc
    definition = DatasetDefinition.from_mapping(data)
    if definition.id != dataset_id:
        raise ValueError(f"定义 ID {definition.id!r} 与文件名 {dataset_id!r} 不一致")
    return definition


def list_definitions(root: Path | None = None) -> list[DatasetDefinition]:
    directory = sources_dir(root)
    if not directory.is_dir():
        return []
    return [load_definition(path.stem, root) for path in sorted(directory.glob("*.toml"))]


_CHANNEL_KINDS = {
    "rss": ("rss", "subscription"),
    "html": ("html", "subscription"),
    "ak": ("akshare", "news"),
}


def import_channel_candidates(path: str | Path | None = None) -> list[DatasetDefinition]:
    """把公开源表导入为候选定义（只读 TSV，不写盘、不标已验证）。

    候选真源仍是 research_desk/channels.tsv；候选 ID 由 kind+endpoint 哈希生成，
    与行顺序无关，入口不变则 ID 稳定。
    """
    source = Path(path) if path is not None else CHANNELS_FILE
    text = source.read_text(encoding="utf-8-sig")
    rows = [row for row in csv.reader(io.StringIO(text), delimiter="\t") if any(cell.strip() for cell in row)]
    if not rows:
        raise ValueError(f"公开源表为空：{source}")
    header = [cell.strip() for cell in rows[0]]
    required = ("kind", "category", "name", "endpoint")
    if any(name not in header for name in required):
        raise ValueError(f"公开源表缺少必需列 {required}：{source}")
    index = {name: header.index(name) for name in required}

    out: list[DatasetDefinition] = []
    seen_ids: set[str] = set()
    for lineno, row in enumerate(rows[1:], start=2):
        if len(row) != len(header):
            raise ValueError(f"公开源表第 {lineno} 行列数与表头不一致：{source}")
        kind = row[index["kind"]].strip().lower()
        category = row[index["category"]].strip()
        name = row[index["name"]].strip()
        endpoint = row[index["endpoint"]].strip()
        if kind not in _CHANNEL_KINDS:
            raise ValueError(f"公开源表第 {lineno} 行未知 kind：{kind!r}")
        if not name or not endpoint:
            raise ValueError(f"公开源表第 {lineno} 行缺少 name 或 endpoint")
        read_method, dataset_type = _CHANNEL_KINDS[kind]
        if kind == "ak":
            fn, sep, url = endpoint.partition("|")
            locator: dict[str, Any] = {"endpoint": fn.strip()}
            if sep and url.strip():
                locator["url"] = url.strip()
            if not locator["endpoint"]:
                raise ValueError(f"公开源表第 {lineno} 行缺少 AKShare 入口名")
        else:
            locator = {"url": endpoint}

        digest = hashlib.sha1(f"{kind}\t{endpoint}".encode("utf-8")).hexdigest()[:8]
        dataset_id = f"channel-{kind}-{digest}"
        if dataset_id in seen_ids:
            raise ValueError(f"公开源表第 {lineno} 行入口重复：{endpoint}")
        seen_ids.add(dataset_id)
        description = f"{category}类公开来源候选：{name}" if category else f"公开来源候选：{name}"
        out.append(
            DatasetDefinition(
                id=dataset_id,
                name=name,
                description=description,
                type=dataset_type,
                read_method=read_method,
                status="candidate",
                category=category,
                locator=locator,
            )
        )
    return out


def get_definition(dataset_id: str, root: Path | None = None) -> DatasetDefinition:
    """按稳定 ID 读取定义：先查数据根目录下的定义文件，再查公开源表候选。"""
    path = definition_path(dataset_id, root)
    if path.exists():
        return load_definition(dataset_id, root)
    for candidate in import_channel_candidates():
        if candidate.id == dataset_id:
            return candidate
    raise FileNotFoundError(f"数据集定义不存在：{dataset_id}")
