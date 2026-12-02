# SPDX-License-Identifier: MIT
# Copyright (c) 2026 常紫薇

"""许可证原文与条款索引。

数据来源：SPDX license-list-data 官方仓库的许可证原文（已随项目内置）。
    license_lens/data/licenses/*.txt   —— 完整原文
    license_lens/data/sources.json     —— 原文地址与 SHA-256
    license_lens/data/clauses.json     —— 条款切片（含起止偏移，quote 为原文精确子串）

设计原则：
    * 不转述、不臆造：quote 直接来自内置原文
    * 可核验：记录偏移量、原文 SHA-256 与来源 URL
    * 可复现：scripts/build_license_data.py 可重新生成
"""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass
from pathlib import Path

_DATA_DIR = Path(__file__).resolve().parent / "data"
_TEXT_DIR = _DATA_DIR / "licenses"


@dataclass(frozen=True)
class Clause:
    """一条从原文中精确截取的条款。"""

    license_id: str
    section: str
    heading: str
    start: int
    end: int
    quote: str
    text_file: str
    source_url: str
    text_sha256: str


def _load() -> tuple[dict[str, tuple[Clause, ...]], dict[str, dict]]:
    clauses_raw = json.loads((_DATA_DIR / "clauses.json").read_text(encoding="utf-8"))
    sources_raw = json.loads((_DATA_DIR / "sources.json").read_text(encoding="utf-8"))

    grouped: dict[str, list[Clause]] = {}
    for item in clauses_raw["clauses"]:
        clause = Clause(
            license_id=item["license_id"],
            section=item["section"],
            heading=item["heading"],
            start=item["start"],
            end=item["end"],
            quote=item["quote"],
            text_file=item["text_file"],
            source_url=item["source_url"],
            text_sha256=item["text_sha256"],
        )
        grouped.setdefault(clause.license_id, []).append(clause)
    return {k: tuple(v) for k, v in grouped.items()}, sources_raw["sources"]


CLAUSES, SOURCES = _load()


def clauses_for(license_id: str) -> tuple[Clause, ...]:
    return CLAUSES.get(license_id, ())


def source_for(license_id: str) -> dict | None:
    return SOURCES.get(license_id)


def text_path(clause: Clause) -> Path:
    """条款对应的原文文件路径。"""
    return _TEXT_DIR / Path(clause.text_file).name


def verify_integrity() -> list[str]:
    """校验所有原文的 SHA-256，以及每条条款是否仍能在记录位置精确命中。"""
    problems: list[str] = []

    for license_id, source in SOURCES.items():
        path = _TEXT_DIR / Path(source["file"]).name
        if not path.exists():
            problems.append(f"{license_id}: 缺少原文文件 {path}")
            continue
        raw = path.read_text(encoding="utf-8")
        digest = hashlib.sha256(raw.encode("utf-8")).hexdigest()
        if digest != source["sha256"]:
            problems.append(f"{license_id}: SHA-256 不匹配（记录 {source['sha256'][:12]}…，实际 {digest[:12]}…）")

    for license_id, items in CLAUSES.items():
        for clause in items:
            path = text_path(clause)
            if not path.exists():
                problems.append(f"{license_id} {clause.section}: 缺少原文文件")
                continue
            raw = path.read_text(encoding="utf-8")
            if raw[clause.start:clause.end].strip() != clause.quote:
                problems.append(f"{license_id} {clause.section}: 条款与原文偏移不一致")

    return problems


def render_citations(license_id: str) -> str:
    """输出某许可证的全部原文条款与可核验信息。"""
    items = clauses_for(license_id)
    source = source_for(license_id)
    if not items or not source:
        return f"（{license_id} 暂无内置原文条款）"

    lines = [
        f"# {license_id} 原文条款（关键摘录）",
        "",
        f"> 以下内容为 SPDX 官方原文的**精确截取**（保留原始换行），"
        f"共 {len(items)} 条。",
        f"> 原文文件：`{source['file']}`（{source['bytes']} 字节）",
        f"> 原文 SHA-256：`{source['sha256']}`",
        f"> 来源：{source['source_url']}",
        "",
    ]
    for clause in items:
        lines += [
            f"## {clause.section} {clause.heading}",
            "",
            "```text",
            clause.quote,
            "```",
            "",
            f"- 原文偏移：`{clause.start}-{clause.end}`",
            f"- 来源：{clause.source_url}",
            "",
        ]
    lines.append("> 校验命令：`python -m license_lens citations " + license_id + " --verify`")
    return "\n".join(lines)


def render_clause_summary(license_id: str, max_quotes: int = 2) -> str:
    """给 scope 命令用的简短原文摘录。"""
    items = clauses_for(license_id)
    if not items:
        return ""
    lines = ["", "## 原文条款（精确摘录）", ""]
    for clause in items[:max_quotes]:
        preview = " ".join(clause.quote.split())
        if len(preview) > 260:
            preview = preview[:258] + "…"
        lines.append(f"**{clause.section} {clause.heading}**")
        lines.append("")
        lines.append(f"> {preview}")
        lines.append("")
    if len(items) > max_quotes:
        lines.append(f"其余 {len(items) - max_quotes} 条：`python -m license_lens citations {license_id}`")
        lines.append("")
    return "\n".join(lines)
