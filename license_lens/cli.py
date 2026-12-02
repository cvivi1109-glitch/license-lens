# SPDX-License-Identifier: MIT
# Copyright (c) 2026 常紫薇

"""license-lens 命令行界面。

用法：python -m license_lens <子命令> [参数]

退出码（便于接入 CI）：
    0 = 允许    1 = 有条件 / 有未识别项    2 = 禁止    3 = 未知/用法错误
"""

from __future__ import annotations

import argparse
import sys

from . import __version__
from .core import (
    ALL_LICENSES,
    CORE_IDS,
    LINKAGE_CHOICES,
    LINKAGE_DYNAMIC,
    adaptations,
    build_report,
    check,
    commercial_advice,
    normalize,
    obligations,
    render_adaptations,
    render_commercial,
    render_matrix,
    render_report,
    render_scope,
    scan_text,
)
from .clauses import render_citations, verify_integrity
from .project_scan import render_file_report, render_project_report, scan_file, scan_project


def _ensure_utf8_output() -> None:
    """保证在 Windows 控制台也能输出中文与符号。"""
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8", errors="replace")
        except (AttributeError, ValueError, OSError):  # pragma: no cover - 环境相关
            pass


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="license-lens",
        description="开源许可证合规扫描器：查兼容性、看适用范围、评估商用、给适配方案。",
        epilog="示例：python -m license_lens adapt GPL-3.0 MIT",
    )
    parser.add_argument("--version", action="version", version=f"license-lens {__version__}")
    sub = parser.add_subparsers(dest="command", metavar="<子命令>")

    p_list = sub.add_parser("list", help="列出知识库中的全部许可证")
    p_list.add_argument("--all", action="store_true", help="连可选的扩展许可一起列出")

    p_show = sub.add_parser("show", help="查看某种许可证的详情与义务")
    p_show.add_argument("license", help="许可证名称，例如 MIT / GPL-3.0 / Apache 2.0")

    p_scope = sub.add_parser("scope", help="查看适用范围、商用边界与判定依据")
    p_scope.add_argument("license", help="许可证名称")

    p_cit = sub.add_parser("citations", help="查看许可证原文条款（精确摘录，可校验）")
    p_cit.add_argument("license", help="许可证名称")
    p_cit.add_argument("--verify", action="store_true", help="校验全部原文的 SHA-256 与条款偏移")

    p_ob = sub.add_parser("obligations", help="只输出义务清单（便于贴进 README）")
    p_ob.add_argument("license", help="许可证名称")

    p_check = sub.add_parser("check", help="判断一个依赖许可能否用于某种项目许可")
    p_check.add_argument("inbound", help="上游依赖的许可证")
    p_check.add_argument("outbound", help="你的项目要采用的许可证")
    p_check.add_argument(
        "--linkage",
        choices=LINKAGE_CHOICES,
        default=LINKAGE_DYNAMIC,
        help="链接方式：dynamic（默认，import/独立进程）或 static（静态链接/修改库源码）",
    )

    p_adapt = sub.add_parser("adapt", help="如果不能用，给出具体改法")
    p_adapt.add_argument("inbound", help="上游依赖的许可证")
    p_adapt.add_argument("outbound", help="你的项目许可证")
    p_adapt.add_argument(
        "--linkage",
        choices=LINKAGE_CHOICES,
        default=LINKAGE_DYNAMIC,
        help="链接方式：dynamic（默认）或 static",
    )

    p_comm = sub.add_parser("commercial", help="评估能否商用、怎么商用")
    p_comm.add_argument("license", nargs="?", help="许可证名称；不填则列出全部许可的商用结论")

    sub.add_parser("matrix", help="打印 5 种核心许可的兼容性矩阵")

    p_scan = sub.add_parser("scan", help="扫描依赖清单并生成合规报告")
    p_scan.add_argument("manifest", help="依赖清单文件路径（例如 examples/deps.txt）")
    p_scan.add_argument("--project-license", default="MIT", help="你的项目拟采用的许可证（默认 MIT）")
    p_scan.add_argument("--linkage", choices=LINKAGE_CHOICES, default=LINKAGE_DYNAMIC, help="链接方式假设")
    p_scan.add_argument("--output", help="把报告写到指定文件（默认打印到屏幕）")
    p_sf = sub.add_parser("scan-file", help="扫描单个代码文件（SPDX / 版权 / 许可证声明）")
    p_sf.add_argument("path", help="文件路径")
    p_sp = sub.add_parser("scan-project", help="扫描真实项目目录（LICENSE / 源码 / 依赖清单）")
    p_sp.add_argument("path", help="项目目录")
    p_sp.add_argument("--project-license", default=None, help="覆盖项目许可证（默认从 LICENSE 或清单读取）")
    p_sp.add_argument("--linkage", choices=LINKAGE_CHOICES, default=LINKAGE_DYNAMIC, help="链接方式假设")
    p_sp.add_argument("--all-manifests", action="store_true", help="递归扫描 examples/ 等子目录中的依赖清单")
    return parser


def _cmd_list(show_all: bool) -> int:
    ids = list(ALL_LICENSES) if show_all else list(CORE_IDS)
    print(f"{'许可证':<30}{'类型':<24}{'商用':<10}{'来源'}")
    print("-" * 78)
    for lid in ids:
        info = ALL_LICENSES[lid]
        source = "课堂必记" if lid in CORE_IDS else "扩展"
        print(f"{info.id:<30}{info.category:<24}{info.commercial_use:<10}{source}")
    print()
    print(f"共 {len(ids)} 种。")
    print("用法：python -m license_lens scope <许可证>    # 看适用范围与法源")
    print("      python -m license_lens commercial <许可证>  # 看商用评估")
    return 0


def _cmd_show(raw: str) -> int:
    lid = normalize(raw)
    if lid is None:
        print(f"❓ 无法识别的许可证：{raw!r}", file=sys.stderr)
        print("   可用写法示例：MIT / Apache 2.0 / BSD-3 / GPLv3 / LGPL-3.0", file=sys.stderr)
        return 3
    info = ALL_LICENSES[lid]
    print(f"{info.name}  ({info.id})")
    print(f"类型      : {info.category}")
    print(f"商用      : {info.commercial_use}")
    print(f"课程建议  : {info.course_tip}")
    print(f"参考      : {info.url}")
    print("关键义务  :")
    for ob in info.obligations:
        print(f"  - {ob}")
    print()
    print(f"想看适用范围与判定依据：python -m license_lens scope {info.id}")
    return 0


def _cmd_scope(raw: str) -> int:
    try:
        print(render_scope(raw))
    except Exception:
        print(f"❓ 无法识别的许可证：{raw!r}", file=sys.stderr)
        return 3
    return 0


def _cmd_citations(raw: str, verify: bool) -> int:
    lid = normalize(raw)
    if lid is None:
        print(f"❓ 无法识别的许可证：{raw!r}", file=sys.stderr)
        return 3
    if verify:
        problems = verify_integrity()
        if problems:
            print("❌ 完整性校验失败：", file=sys.stderr)
            for item in problems:
                print(f"   - {item}", file=sys.stderr)
            return 2
        print("✅ 完整性校验通过：12 份原文 SHA-256 与 23 条条款偏移全部一致")
        print()
    print(render_citations(lid))
    return 0


def _cmd_obligations(raw: str) -> int:
    try:
        items = obligations(raw)
    except Exception:
        print(f"❓ 无法识别的许可证：{raw!r}", file=sys.stderr)
        return 3
    for ob in items:
        print(f"- [ ] {ob}")
    return 0


def _cmd_check(inbound: str, outbound: str, linkage: str) -> int:
    verdict = check(inbound, outbound, linkage=linkage)
    print(f"{verdict.symbol} [{verdict.level}] 上游 {verdict.inbound}  →  我的项目 {verdict.outbound}（{linkage}）")
    print(f"   依据：{verdict.reason}")
    for note in verdict.notes:
        print(f"   提示：{note}")
    if verdict.basis:
        print(f"   法源（来自上游 {verdict.inbound}）：")
        for item in verdict.basis[:5]:
            print(f"     - {item}")
    if verdict.level != "允许":
        print(f"   改法：python -m license_lens adapt {verdict.inbound} {verdict.outbound}")
    return verdict.exit_code


def _cmd_adapt(inbound: str, outbound: str, linkage: str) -> int:
    verdict, options = adaptations(inbound, outbound, linkage=linkage)
    print(render_adaptations(verdict, options))
    return 0


def _cmd_commercial(raw: str | None) -> int:
    if raw:
        try:
            print(render_commercial(raw))
        except Exception:
            print(f"❓ 无法识别的许可证：{raw!r}", file=sys.stderr)
            return 3
        return 0

    print(f"{'许可证':<30}{'类型':<22}{'商用':<6}{'一句话'}")
    print("-" * 88)
    for info in ALL_LICENSES.values():
        note = info.commercial_notes[0] if info.commercial_notes else ""
        if len(note) > 40:
            note = note[:38] + "…"
        print(f"{info.id:<30}{info.category:<22}{info.commercial_use:<6}{note}")
    print()
    print("看某个许可的详细商用评估：python -m license_lens commercial GPL-3.0")
    return 0


def _cmd_scan_file(path: str) -> int:
    try:
        report = scan_file(path)
    except ValueError as exc:
        print(f"❓ {exc}", file=sys.stderr)
        return 3
    print(render_file_report(report))
    if report.detected:
        return 0
    return 1
def _cmd_scan_project(path: str, project_license: str | None, linkage: str, all_manifests: bool = False) -> int:
    try:
        report = scan_project(path, project_license=project_license, linkage=linkage, all_manifests=all_manifests)
    except ValueError as exc:
        print(f"❓ {exc}", file=sys.stderr)
        return 3
    print(render_project_report(report))
    if report.conflicts or report.source_conflicts:
        return 2
    if report.project_license is None or any(not d.license_id for d in report.dependencies):
        return 1
    return 0
def _cmd_scan(manifest: str, project_license: str, linkage: str, output: str | None) -> int:
    try:
        with open(manifest, "r", encoding="utf-8") as fh:
            text = fh.read()
    except OSError as exc:
        print(f"❓ 无法读取依赖清单：{exc}", file=sys.stderr)
        return 3

    findings = scan_text(text)
    if not findings:
        print("❓ 依赖清单里没有可识别的条目。", file=sys.stderr)
        print("   格式约定：每行 <包名> [比较符+版本] [ # 许可证]", file=sys.stderr)
        return 3

    report = build_report(text, project_license=project_license, linkage=linkage)
    rendered = render_report(report)
    if output:
        with open(output, "w", encoding="utf-8") as fh:
            fh.write(rendered + "\n")
        print(f"报告已写入：{output}")
    else:
        print(rendered)

    if report.blocked:
        return 2
    if report.unknown:
        return 1
    return 0


def main(argv: list[str] | None = None) -> int:
    _ensure_utf8_output()
    parser = build_parser()
    args = parser.parse_args(argv)

    if args.command == "list":
        return _cmd_list(args.all)
    if args.command == "show":
        return _cmd_show(args.license)
    if args.command == "scope":
        return _cmd_scope(args.license)
    if args.command == "citations":
        return _cmd_citations(args.license, args.verify)
    if args.command == "obligations":
        return _cmd_obligations(args.license)
    if args.command == "check":
        return _cmd_check(args.inbound, args.outbound, args.linkage)
    if args.command == "adapt":
        return _cmd_adapt(args.inbound, args.outbound, args.linkage)
    if args.command == "commercial":
        return _cmd_commercial(args.license)
    if args.command == "matrix":
        print(render_matrix())
        return 0
    if args.command == "scan-file":
        return _cmd_scan_file(args.path)
    if args.command == "scan-project":
        return _cmd_scan_project(args.path, args.project_license, args.linkage, args.all_manifests)
    if args.command == "scan":
        return _cmd_scan(args.manifest, args.project_license, args.linkage, args.output)

    parser.print_help()
    return 3


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())
