# SPDX-License-Identifier: MIT
# Copyright (c) 2026 常紫薇

"""真实项目扫描：LICENSE 文件、源码头部、依赖清单。

与 `scan`（只读手工标注的依赖清单）不同，本模块直接扫描磁盘上的真实文件：
    * LICENSE / COPYING / NOTICE 文件 → 识别许可证（基于内置原文的指纹）
    * 源码文件头部 → SPDX-License-Identifier / Copyright / 许可证声明
    * 依赖清单 → requirements.txt / package.json / pyproject.toml / Cargo.toml / go.mod

原则：
    * 只报告**有证据**的结论（文件 + 行号）
    * 识别不了就是"未识别"，绝不猜测
    * 依赖的许可证若无法从清单中确定，标为"未知"，不根据包名臆测
"""

from __future__ import annotations

import fnmatch
import json
import re
from dataclasses import dataclass, field
from pathlib import Path

from .clauses import SOURCES
from .core import LINKAGE_DYNAMIC, LEVEL_FORBIDDEN, LEVEL_OK, check, normalize
from .licenses import LICENSE_DB

try:  # Python 3.11+
    import tomllib
except ModuleNotFoundError:  # pragma: no cover - Python 3.10
    tomllib = None  # type: ignore[assignment]

SKIP_DIRS = {
    ".git", ".hg", ".svn", ".idea", ".vscode", "__pycache__", ".mypy_cache",
    ".pytest_cache", ".tox", ".venv", "venv", "env", "node_modules", "site-packages",
    "dist", "build", "target", ".eggs",
}

SOURCE_EXTS = {
    ".py", ".pyi", ".js", ".jsx", ".ts", ".tsx", ".java", ".kt", ".kts",
    ".c", ".h", ".cc", ".cpp", ".hpp", ".cxx", ".go", ".rs", ".cs", ".rb",
    ".php", ".swift", ".m", ".mm", ".scala", ".sh", ".bash", ".ps1", ".lua",
    ".dart", ".ex", ".exs", ".clj", ".hs", ".sql", ".vue", ".svelte",
}

LICENSE_FILE_RE = re.compile(r"^(licen[cs]e|copying|copyright|notice)(\..*)?$", re.I)
MAX_FILES = 8000
MAX_HEADER_LINES = 80
MAX_FILE_BYTES = 2 * 1024 * 1024


@dataclass(frozen=True)
class LicenseSignature:
    license_id: str
    patterns: tuple[tuple[str, int], ...]
    threshold: int


SIGNATURES: tuple[LicenseSignature, ...] = (
    LicenseSignature("MIT", (("permission is hereby granted, free of charge", 2), ("the above copyright notice and this permission notice", 2)), 3),
    LicenseSignature("Apache-2.0", (("apache license", 1), ("version 2\\.0, january 2004", 2), ("terms and conditions for use, reproduction, and distribution", 1)), 3),
    LicenseSignature("BSD-3-Clause", (("redistribution and use in source and binary forms", 2), ("neither the name of", 2), ("this list of conditions and the following disclaimer", 1)), 4),
    LicenseSignature("GPL-3.0", (("gnu general public license", 1), ("version 3, 29 june 2007", 2), ("everyone is permitted to copy and distribute verbatim copies", 1)), 3),
    LicenseSignature("LGPL-3.0", (("gnu lesser general public license", 2), ("version 3, 29 june 2007", 1), ("additional permissions", 1)), 3),
    LicenseSignature("AGPL-3.0", (("gnu affero general public license", 3), ("version 3, 19 november 2007", 2)), 4),
    LicenseSignature("MPL-2.0", (("mozilla public license version 2\\.0", 3), ("mozilla public license", 1)), 3),
    LicenseSignature("ISC", (("permission to use, copy, modify, and/or distribute", 3),), 3),
    LicenseSignature("Unlicense", (("this is free and unencumbered software released into the public domain", 3),), 3),
    LicenseSignature("CC-BY-NC-4.0", (("creative commons attribution-noncommercial 4\\.0", 3), ("noncommercial", 1)), 4),
    LicenseSignature("PolyForm-Noncommercial-1.0.0", (("polyform noncommercial license", 3),), 3),
    LicenseSignature("BUSL-1.1", (("business source license 1\\.1", 3), ("change date", 1)), 4),
)

SPDX_RE = re.compile(r"SPDX-License-Identifier:\s*([^\r\n*]+)", re.I)
#: 合法的 SPDX 表达式（用于排除代码里的正则/示例字符串被误判）
SPDX_VALUE_RE = re.compile(r"^[A-Za-z0-9.\-+]+(?:\s+(?:OR|AND|WITH)\s+[A-Za-z0-9.\-+]+)*$", re.I)
COPYRIGHT_RE = re.compile(r"copyright\s*(?:\(c\)|©)?\s*\d{4}[^\r\n]*", re.I)
LICENSE_URL_HINTS = (
    (re.compile(r"apache\.org/licenses/LICENSE-2\.0", re.I), "Apache-2.0"),
    (re.compile(r"gnu\.org/licenses/agpl", re.I), "AGPL-3.0"),
    (re.compile(r"gnu\.org/licenses/lgpl", re.I), "LGPL-3.0"),
    (re.compile(r"gnu\.org/licenses/gpl", re.I), "GPL-3.0"),
    (re.compile(r"opensource\.org/licenses/mit", re.I), "MIT"),
    (re.compile(r"mozilla\.org/MPL/2\.0", re.I), "MPL-2.0"),
)


@dataclass(frozen=True)
class LicenseFile:
    path: str
    detected: str | None
    score: int
    evidence: str
    sha256: str


@dataclass(frozen=True)
class SourceFinding:
    path: str
    line: int
    kind: str
    value: str
    license_id: str | None
    note: str = ""


@dataclass(frozen=True)
class Dependency:
    name: str
    version: str
    license_raw: str
    license_id: str | None
    manifest: str
    line: int
    note: str = ""


@dataclass
class ProjectReport:
    root: str
    files_scanned: int
    project_license: str | None
    project_license_source: str
    license_files: tuple[LicenseFile, ...]
    source_findings: tuple[SourceFinding, ...]
    dependencies: tuple[Dependency, ...]
    conflicts: tuple[tuple[Dependency, object], ...]
    source_conflicts: tuple[tuple[SourceFinding, object], ...]
    warnings: tuple[str, ...]
    manifests_found: tuple[str, ...]


@dataclass
class FileReport:
    path: str
    size: int
    lines: int
    detected: str | None
    findings: tuple[SourceFinding, ...]
    warnings: tuple[str, ...]


def _norm(text: str) -> str:
    return re.sub(r"\s+", " ", text).lower()


_THRESHOLDS = {sig.license_id: sig.threshold for sig in SIGNATURES}
_DATA_DIR = Path(__file__).resolve().parent / "data"
_TEXT_DIR = _DATA_DIR / "licenses"
_CANON_CACHE: dict[str, set[tuple[str, ...]]] = {}


def detect_header_license(text: str) -> tuple[str | None, int, str]:
    """源码头部识别：基于许可证的典型语句特征。"""
    normalized = _norm(text)
    scores: dict[str, tuple[int, list[str]]] = {}
    for sig in SIGNATURES:
        score = 0
        hits: list[str] = []
        for pattern, weight in sig.patterns:
            if re.search(pattern, normalized, re.I):
                score += weight
                hits.append(pattern)
        scores[sig.license_id] = (score, hits)

    best_id: str | None = None
    best_score = 0
    best_hits: list[str] = []
    for license_id, (score, hits) in scores.items():
        if score >= _THRESHOLDS[license_id] and score > best_score:
            best_id, best_score, best_hits = license_id, score, hits
    return best_id, best_score, "；".join(best_hits)


def _shingles(text: str, n: int = 5) -> set[tuple[str, ...]]:
    words = re.findall(r"[a-z0-9]+", _norm(text))
    if len(words) < n:
        return set()
    return {tuple(words[i:i + n]) for i in range(len(words) - n + 1)}


def _canonical_shingles(license_id: str) -> set[tuple[str, ...]]:
    if license_id not in _CANON_CACHE:
        source = SOURCES.get(license_id)
        if not source:
            return set()
        path = _TEXT_DIR / Path(source["file"]).name
        _CANON_CACHE[license_id] = _shingles(path.read_text(encoding="utf-8"))
    return _CANON_CACHE[license_id]


def detect_license_text(text: str) -> tuple[str | None, int, str]:
    """识别 LICENSE 文件：与内置原文做 5-gram Jaccard 相似度比对。

    返回 (license_id, 相似度百分比, 依据)。
    相似度 < 90% 时不给出结论（避免把 BSD-2 误判成 BSD-3 之类的错误）。
    """
    candidate = _shingles(text)
    if not candidate:
        return None, 0, ""

    scored: list[tuple[float, str]] = []
    for license_id in SOURCES:
        canonical = _canonical_shingles(license_id)
        if not canonical:
            continue
        union = len(candidate | canonical)
        if union:
            scored.append((len(candidate & canonical) / union, license_id))
    if not scored:
        return None, 0, ""

    scored.sort(reverse=True)
    best_sim, best_id = scored[0]
    percent = round(best_sim * 100)

    if best_sim >= 0.90:
        return best_id, percent, f"与内置 {best_id} 原文相似度 {percent}%"
    if best_sim >= 0.50:
        return None, percent, f"最接近 {best_id}（{percent}%），低于 90% 置信阈值，需人工确认"
    return None, percent, f"与已知原文相似度均低于 50%（最高 {best_id} {percent}%），无法确认"


def _read_text(path: Path) -> str | None:
    try:
        if path.stat().st_size > MAX_FILE_BYTES:
            return None
        data = path.read_bytes()
    except OSError:
        return None
    if b"\x00" in data[:4096]:
        return None
    return data.decode("utf-8", errors="replace")


def _comment_text(lines: list[str]) -> str:
    """只保留注释行，用于识别源码头部的许可证声明。"""
    markers = ("#", "//", "/*", "*", "--", "<!--", "REM ", ";")
    kept = []
    for line in lines:
        stripped = line.strip()
        if stripped.startswith(markers):
            kept.append(stripped)
    return "\n".join(kept)


def _line_of(text: str, needle: str) -> int:
    idx = text.find(needle)
    if idx < 0:
        return 0
    return text.count("\n", 0, idx) + 1


def scan_file(path: str | Path) -> FileReport:
    """扫描单个文件：SPDX、版权声明、许可证提示。"""
    p = Path(path)
    text = _read_text(p)
    if text is None:
        raise ValueError(f"无法读取文件（不存在、二进制或超过 {MAX_FILE_BYTES // 1024 // 1024}MB）：{p}")

    findings: list[SourceFinding] = []
    lines = text.splitlines()
    header = "\n".join(lines[:MAX_HEADER_LINES])

    for offset, line in enumerate(lines[:MAX_HEADER_LINES], start=1):
        m = SPDX_RE.search(line)
        if m:
            raw = m.group(1).strip()
            if not SPDX_VALUE_RE.match(raw):
                continue
            ids = [normalize(part.strip(" ()")) for part in re.split(r"\s+(?:OR|AND|WITH)\s+", raw, flags=re.I)]
            resolved = [i for i in ids if i]
            findings.append(SourceFinding(str(p), offset, "SPDX", raw, resolved[0] if len(resolved) == 1 else None,
                                          "SPDX 表达式，包含多个许可" if len(resolved) > 1 else ("无法识别的 SPDX 标识" if not resolved else "")))

    for offset, line in enumerate(lines[:MAX_HEADER_LINES], start=1):
        m = COPYRIGHT_RE.search(line)
        if m:
            findings.append(SourceFinding(str(p), offset, "Copyright", m.group(0).strip(), None, "版权声明（权利人需人工核对）"))
            break

    # 许可证文件用"与原文相似度"识别；源码文件只认注释区的头部声明
    if LICENSE_FILE_RE.match(p.name):
        header_license, score, hits = detect_license_text(text)
    else:
        header_license, score, hits = detect_header_license(_comment_text(lines[:MAX_HEADER_LINES]))
        # 文件名不规范（如 MIT.txt）时，再尝试按许可证全文做相似度识别
        if header_license is None and len(text) >= 200:
            header_license, score, hits = detect_license_text(text)
    if header_license:
        findings.append(SourceFinding(str(p), 0, "Notice", "许可证声明片段", header_license, f"命中指纹：{hits}"))
    else:
        for pattern, lid in LICENSE_URL_HINTS:
            if pattern.search(header):
                findings.append(SourceFinding(str(p), 0, "URL", "许可证链接", lid, pattern.pattern))
                break

    spdx_ids = [f.license_id for f in findings if f.kind == "SPDX" and f.license_id]
    detected = spdx_ids[0] if len(spdx_ids) == 1 else header_license
    warnings: list[str] = []
    if not findings:
        warnings.append("未在文件头部发现 SPDX、版权声明或许可证提示")
    if len(set(spdx_ids)) > 1:
        warnings.append("文件内出现多个不同的 SPDX 许可，需确认是否为双许可/组合")

    return FileReport(str(p), len(text.encode("utf-8")), len(lines), detected, tuple(findings), tuple(warnings))


# --------------------------------------------------------------------------- #
# 依赖清单解析
# --------------------------------------------------------------------------- #
def _dep(name: str, version: str, raw: str, manifest: str, line: int, note: str = "") -> Dependency:
    raw = raw.strip().strip("()")
    lid = normalize(raw) if raw else None
    return Dependency(name, version, raw, lid, manifest, line, note)


def parse_requirements(path: Path) -> list[Dependency]:
    deps: list[Dependency] = []
    for no, line in enumerate(_read_text(path).splitlines(), start=1):
        s = line.strip()
        if not s or s.startswith("#") or s.startswith("-"):
            continue
        raw_license = ""
        if "#" in s:
            body, raw_license = s.split("#", 1)
        else:
            body = s
        body = body.strip()
        m = re.match(r"^([A-Za-z0-9][A-Za-z0-9._\-\[\]]*)\s*(?:(?:==|>=|<=|~=|!=|>|<)\s*([^\s;]+))?", body)
        if not m:
            continue
        deps.append(_dep(m.group(1), (m.group(2) or "").strip(), raw_license, str(path), no,
                         "" if raw_license else "清单未声明许可证，需人工确认"))
    return deps


def parse_package_json(path: Path) -> tuple[list[Dependency], str | None]:
    text = _read_text(path) or ""
    try:
        data = json.loads(text)
    except json.JSONDecodeError:
        return [], None
    project_license = data.get("license")
    if isinstance(project_license, dict):
        project_license = project_license.get("type")
    deps: list[Dependency] = []
    for section in ("dependencies", "devDependencies", "peerDependencies", "optionalDependencies"):
        block = data.get(section) or {}
        for name, version in block.items():
            line = _line_of(text, f'"{name}"')
            deps.append(_dep(name, str(version), "", str(path), line, "package.json 未声明该依赖的许可证，需人工确认"))
    return deps, project_license if isinstance(project_license, str) else None


def _toml_project_license(data: dict, text: str) -> str | None:
    project = data.get("project") or {}
    lic = project.get("license")
    if isinstance(lic, dict):
        lic = lic.get("text") or lic.get("file")
    if isinstance(lic, str):
        return lic
    poetry = (data.get("tool") or {}).get("poetry") or {}
    lic = poetry.get("license")
    return lic if isinstance(lic, str) else None


def parse_pyproject(path: Path) -> tuple[list[Dependency], str | None]:
    text = _read_text(path) or ""
    if tomllib is None:  # pragma: no cover
        m = re.search(r'^\s*license\s*=\s*"([^"]+)"', text, re.M)
        return [], m.group(1) if m else None
    try:
        data = tomllib.loads(text)
    except Exception:
        return [], None
    project_license = _toml_project_license(data, text)
    deps: list[Dependency] = []
    project = data.get("project") or {}
    for item in project.get("dependencies") or []:
        name = re.split(r"[<>=!~\[; ]", str(item), maxsplit=1)[0]
        deps.append(_dep(name, "", "", str(path), _line_of(text, name), "pyproject 依赖未声明许可证，需人工确认"))
    for group, items in (project.get("optional-dependencies") or {}).items():
        for item in items:
            name = re.split(r"[<>=!~\[; ]", str(item), maxsplit=1)[0]
            deps.append(_dep(name, "", "", str(path), _line_of(text, name), f"可选依赖组 {group}，许可证需人工确认"))
    poetry = (data.get("tool") or {}).get("poetry") or {}
    for name in (poetry.get("dependencies") or {}):
        if name.lower() != "python":
            deps.append(_dep(name, "", "", str(path), _line_of(text, name), "poetry 依赖未声明许可证，需人工确认"))
    return deps, project_license


def parse_cargo(path: Path) -> tuple[list[Dependency], str | None]:
    text = _read_text(path) or ""
    if tomllib is None:  # pragma: no cover
        return [], None
    try:
        data = tomllib.loads(text)
    except Exception:
        return [], None
    package = data.get("package") or {}
    project_license = package.get("license") if isinstance(package.get("license"), str) else None
    deps: list[Dependency] = []
    for section in ("dependencies", "dev-dependencies", "build-dependencies"):
        for name, spec in (data.get(section) or {}).items():
            deps.append(_dep(name, "", "", str(path), _line_of(text, name), "Cargo 依赖未声明许可证，需人工确认"))
    return deps, project_license


def parse_go_mod(path: Path) -> list[Dependency]:
    deps: list[Dependency] = []
    for no, line in enumerate(_read_text(path).splitlines(), start=1):
        m = re.match(r"^\s*(?:require\s+)?([a-z0-9.\-]+\.[a-z]{2,}/[^\s]+)\s+(v[^\s]+)", line, re.I)
        if m:
            deps.append(_dep(m.group(1), m.group(2), "", str(path), no, "go.mod 未声明许可证，需人工确认"))
    return deps


def parse_pom(path: Path) -> list[Dependency]:
    text = _read_text(path) or ""
    deps: list[Dependency] = []
    for m in re.finditer(r"<dependency>(.*?)</dependency>", text, re.S):
        block = m.group(1)
        art = re.search(r"<artifactId>(.*?)</artifactId>", block)
        ver = re.search(r"<version>(.*?)</version>", block)
        if art:
            line = text.count("\n", 0, m.start()) + 1
            deps.append(_dep(art.group(1).strip(), ver.group(1).strip() if ver else "", "", str(path), line, "pom.xml 未声明许可证，需人工确认"))
    return deps


def _load_ignore(root: Path) -> list[str]:
    """.license-lens-ignore：每行一个路径前缀或 glob，支持 # 注释。"""
    path = root / ".license-lens-ignore"
    if not path.exists():
        return []
    patterns = []
    for line in path.read_text(encoding="utf-8", errors="replace").splitlines():
        line = line.strip()
        if line and not line.startswith("#"):
            patterns.append(line)
    return patterns


def _is_ignored(relative: str, patterns: list[str]) -> bool:
    rel = relative.replace("\\", "/")
    for pattern in patterns:
        if fnmatch.fnmatch(rel, pattern):
            return True
        if rel == pattern or rel.startswith(pattern.rstrip("/") + "/"):
            return True
    return False


def _collect(root: Path, include_nested_manifests: bool = False) -> tuple[list[Path], list[Path], list[Path]]:
    """收集文件。

    * 许可证文件：根目录，或 vendor / third_party / licenses 目录下的；
    * 依赖清单：默认只扫根目录（--all-manifests 才递归到 examples 等子目录）。
    """
    license_files: list[Path] = []
    source_files: list[Path] = []
    manifests: list[Path] = []
    ignore = _load_ignore(root)
    vendor_dirs = {"vendor", "vendors", "third_party", "third-party", "licenses", "licences"}
    count = 0
    for path in sorted(root.rglob("*")):
        if count >= MAX_FILES:
            break
        if path.is_dir():
            continue
        if any(part in SKIP_DIRS for part in path.parts):
            continue
        if _is_ignored(str(path.relative_to(root)), ignore):
            continue
        count += 1
        name = path.name
        relative = path.relative_to(root)
        parts = relative.parts
        depth = len(parts) - 1
        if LICENSE_FILE_RE.match(name):
            in_vendor = any(part.lower() in vendor_dirs for part in parts[:-1])
            if depth == 0 or in_vendor:
                license_files.append(path)
        elif name in {"requirements.txt", "package.json", "pyproject.toml", "Cargo.toml", "go.mod", "pom.xml"} or re.match(r"^requirements.*\.txt$", name):
            if depth == 0 or include_nested_manifests:
                manifests.append(path)
        elif path.suffix.lower() in SOURCE_EXTS:
            source_files.append(path)
    return license_files, source_files, manifests


def scan_project(root: str | Path, project_license: str | None = None, linkage: str = LINKAGE_DYNAMIC,
                 all_manifests: bool = False) -> ProjectReport:
    """扫描真实项目目录。"""
    base = Path(root)
    if not base.is_dir():
        raise ValueError(f"不是目录：{base}")

    license_files, source_files, manifests = _collect(base, include_nested_manifests=all_manifests)
    warnings: list[str] = []

    findings_license: list[LicenseFile] = []
    for path in license_files:
        text = _read_text(path)
        if text is None:
            continue
        import hashlib

        detected, score, evidence = detect_license_text(text)
        findings_license.append(
            LicenseFile(str(path.relative_to(base)), detected, score, evidence,
                        hashlib.sha256(text.encode("utf-8")).hexdigest())
        )

    source_findings: list[SourceFinding] = []
    for path in source_files[:2000]:
        report = scan_file(path)
        for finding in report.findings:
            source_findings.append(
                SourceFinding(str(Path(finding.path).relative_to(base)), finding.line, finding.kind,
                              finding.value, finding.license_id, finding.note)
            )

    dependencies: list[Dependency] = []
    manifest_license: str | None = None
    manifest_license_source = ""
    for path in manifests:
        rel = str(path.relative_to(base))
        name = path.name
        if name == "package.json":
            deps, lic = parse_package_json(path)
            dependencies += deps
            if lic and not manifest_license:
                manifest_license, manifest_license_source = lic, rel
        elif name == "pyproject.toml":
            deps, lic = parse_pyproject(path)
            dependencies += deps
            if lic and not manifest_license:
                manifest_license, manifest_license_source = lic, rel
        elif name == "Cargo.toml":
            deps, lic = parse_cargo(path)
            dependencies += deps
            if lic and not manifest_license:
                manifest_license, manifest_license_source = lic, rel
        elif name == "go.mod":
            dependencies += parse_go_mod(path)
        elif name == "pom.xml":
            dependencies += parse_pom(path)
        else:
            dependencies += parse_requirements(path)

    root_license_files = [f for f in findings_license if "/" not in f.path and "\\" not in f.path]
    if project_license and normalize(project_license):
        resolved_project = normalize(project_license)
        source = "命令行 --project-license"
    elif manifest_license and normalize(manifest_license):
        resolved_project = normalize(manifest_license)
        source = f"清单字段 {manifest_license_source}"
    elif root_license_files:
        detected = next((f.detected for f in root_license_files if f.detected), None)
        resolved_project = detected
        source = f"LICENSE 文件 {root_license_files[0].path}" if detected else "未能从 LICENSE 文件识别"
    else:
        resolved_project, source = None, "未找到项目级许可证"

    if not root_license_files:
        warnings.append("未找到根目录 LICENSE / COPYING 文件")
    elif not resolved_project:
        warnings.append("根目录有 LICENSE 文件，但未能识别出许可证类型")
    if len({f.detected for f in root_license_files if f.detected}) > 1:
        warnings.append("根目录存在多个不同的许可证文件，需确认是否为双许可")

    conflicts: list[tuple[Dependency, object]] = []
    for dep in dependencies:
        if dep.license_id and resolved_project:
            verdict = check(dep.license_id, resolved_project, linkage=linkage)
            if verdict.level == LEVEL_FORBIDDEN:
                conflicts.append((dep, verdict))

    for lic_file in findings_license:
        if "/" not in lic_file.path and "\\" not in lic_file.path:
            continue
        if lic_file.detected and resolved_project:
            verdict = check(lic_file.detected, resolved_project, linkage=linkage)
            if verdict.level == LEVEL_FORBIDDEN:
                warnings.append(
                    f"{lic_file.path} 识别为 {lic_file.detected}，与项目许可 {resolved_project} 冲突"
                )

    source_conflicts: list[tuple[SourceFinding, object]] = []
    for finding in source_findings:
        if finding.kind == "SPDX" and finding.license_id and resolved_project:
            verdict = check(finding.license_id, resolved_project, linkage=linkage)
            if verdict.level == LEVEL_FORBIDDEN:
                source_conflicts.append((finding, verdict))

    if source_findings:
        spdx_by_file = {}
        for f in source_findings:
            if f.kind == "SPDX" and f.license_id:
                spdx_by_file.setdefault(f.path, set()).add(f.license_id)
        mixed = [p for p, ids in spdx_by_file.items() if len(ids) > 1]
        if mixed:
            warnings.append("以下文件同时声明了多个 SPDX 许可：" + "、".join(mixed[:5]))

    return ProjectReport(
        root=str(base.resolve()),
        files_scanned=len(source_files) + len(license_files) + len(manifests),
        project_license=resolved_project,
        project_license_source=source,
        license_files=tuple(findings_license),
        source_findings=tuple(source_findings),
        dependencies=tuple(dependencies),
        conflicts=tuple(conflicts),
        source_conflicts=tuple(source_conflicts),
        warnings=tuple(warnings),
        manifests_found=tuple(str(p.relative_to(base)) for p in manifests),
    )


def render_file_report(report: FileReport) -> str:
    lines = [
        "# 单文件许可证扫描",
        "",
        f"- 文件：`{report.path}`",
        f"- 大小：{report.size} 字节 ｜ 行数：{report.lines}",
        f"- 识别结果：**{report.detected or '未识别'}**",
        "",
        "## 证据",
        "",
    ]
    if report.findings:
        lines += ["| 行号 | 类型 | 值 | 解析许可 | 说明 |", "|------|------|----|----------|------|"]
        for f in report.findings:
            lines.append(f"| {f.line or '—'} | {f.kind} | {f.value} | {f.license_id or '—'} | {f.note or '—'} |")
    else:
        lines.append("- 未发现 SPDX、版权声明或许可证提示")
    if report.warnings:
        lines += ["", "## 提示", ""] + [f"- {w}" for w in report.warnings]
    lines += ["", "> 未识别不代表没有许可证，只代表工具没有找到可核验的证据。"]
    return "\n".join(lines)


def render_project_report(report: ProjectReport) -> str:
    lines = [
        "# 项目许可证扫描报告",
        "",
        f"- 扫描目录：`{report.root}`",
        f"- 扫描文件：{report.files_scanned}",
        f"- 项目许可证：**{report.project_license or '未识别'}**（来源：{report.project_license_source}）",
        f"- 依赖条目：{len(report.dependencies)}",
        f"- 冲突：{len(report.conflicts)}",
        "",
        "## 1. 许可证文件",
        "",
    ]
    if report.license_files:
        lines += ["| 文件 | 识别结果 | 置信分 | 命中依据 |", "|------|----------|:------:|----------|"]
        for f in report.license_files:
            lines.append(f"| {f.path} | {f.detected or '未识别'} | {f.score} | {f.evidence or '—'} |")
    else:
        lines.append("- 未找到 LICENSE / COPYING / NOTICE 文件")

    lines += ["", "## 2. 源码头部声明", ""]
    if report.source_findings:
        lines += ["| 文件:行 | 类型 | 值 | 解析许可 |", "|---------|------|----|----------|"]
        for f in report.source_findings[:60]:
            lines.append(f"| {f.path}:{f.line or '—'} | {f.kind} | {f.value} | {f.license_id or '—'} |")
        if len(report.source_findings) > 60:
            lines.append(f"| … | 其余 {len(report.source_findings) - 60} 条省略 | | |")
    else:
        lines.append("- 未在源码头部发现 SPDX / Copyright / 许可证声明")

    lines += ["", "## 3. 依赖清单", ""]
    if report.manifests_found:
        lines.append("发现的清单：" + "、".join(f"`{m}`" for m in report.manifests_found))
        lines.append("")
    if report.dependencies:
        lines += ["| 依赖 | 版本 | 声明许可 | 解析 | 位置 |", "|------|------|----------|------|------|"]
        for d in report.dependencies[:80]:
            lines.append(f"| {d.name} | {d.version or '—'} | {d.license_raw or '未声明'} | {d.license_id or '❓ 未知'} | {d.manifest}:{d.line or '—'} |")
        if len(report.dependencies) > 80:
            lines.append(f"| … | 其余 {len(report.dependencies) - 80} 条省略 | | | |")
    else:
        lines.append("- 未解析到依赖")

    lines += ["", "## 4. 冲突与风险", ""]
    if report.conflicts:
        for dep, verdict in report.conflicts:
            lines.append(f"- ❌ **{dep.name}**（{dep.license_id}，{dep.manifest}:{dep.line}）：{verdict.reason}")
    if report.source_conflicts:
        for finding, verdict in report.source_conflicts:
            lines.append(f"- ❌ **源码 {finding.path}:{finding.line}** 声明 {finding.license_id}：{verdict.reason}")
    if not report.conflicts and not report.source_conflicts:
        lines.append("- 未发现明确的许可证冲突")

    unknown_deps = [d for d in report.dependencies if not d.license_id]
    if unknown_deps:
        lines.append(f"- ⚠️ {len(unknown_deps)} 个依赖的许可证未知，需人工补全（工具不会根据包名猜测）")

    if report.warnings:
        lines += ["", "## 5. 提示", ""] + [f"- {w}" for w in report.warnings]

    lines += ["", "## 结论", ""]
    if report.conflicts or report.source_conflicts:
        lines.append(f"❌ 发现 {len(report.conflicts) + len(report.source_conflicts)} 个许可证冲突，当前组合不能直接对外发布。")
    elif report.project_license is None:
        lines.append("⚠️ 未能确定项目许可证，建议先补充根目录 LICENSE 文件。")
    elif unknown_deps:
        lines.append("⚠️ 未发现明确冲突，但有依赖的许可证未知，补齐后才能给出最终结论。")
    else:
        lines.append(f"✅ 未发现冲突：项目以 {report.project_license} 发布，所有已识别依赖均兼容。")
    lines += ["", "> 本报告只基于扫描到的证据；未识别不等于没有许可证，不构成法律意见。"]
    return "\n".join(lines)
