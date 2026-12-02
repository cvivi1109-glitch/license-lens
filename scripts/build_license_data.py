"""构建许可证原文索引：下载 SPDX 原文 → 切出条款 → 生成 clauses.json / sources.json。

用法：
    python scripts/build_license_data.py            # 用已下载的原文重新生成索引
    python scripts/build_license_data.py --download # 先从 SPDX 官方仓库下载原文

设计原则：
    * 条款 quote 必须是原文的**精确子串**（保留原始换行），并记录 start/end 偏移
    * 每个原文文件记录 SHA-256，任何人可复算校验
    * 所有来源标注 SPDX 官方 raw 地址
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import sys
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "license_lens" / "data"
TEXT_DIR = DATA / "licenses"
SOURCE_URL = "https://raw.githubusercontent.com/spdx/license-list-data/main/text/{}.txt"

#: 本项目 license id -> SPDX 原文文件名
SPDX_FILES = {
    "MIT": "MIT",
    "Apache-2.0": "Apache-2.0",
    "BSD-3-Clause": "BSD-3-Clause",
    "GPL-3.0": "GPL-3.0-only",
    "LGPL-3.0": "LGPL-3.0-only",
    "AGPL-3.0": "AGPL-3.0-only",
    "MPL-2.0": "MPL-2.0",
    "ISC": "ISC",
    "Unlicense": "Unlicense",
    "CC-BY-NC-4.0": "CC-BY-NC-4.0",
    "PolyForm-Noncommercial-1.0.0": "PolyForm-Noncommercial-1.0.0",
    "BUSL-1.1": "BUSL-1.1",
}

#: (license_id, 章节点, 标题, 起始锚点, 结束锚点；结束锚点为空则截到下一个空行)
CLAUSE_DEFS = (
    ("MIT", "全文", "授权与署名条件", "Permission is hereby granted", "THE SOFTWARE IS PROVIDED"),
    ("Apache-2.0", "§3", "专利授权", "3. Grant of Patent License.", "4. Redistribution."),
    ("Apache-2.0", "§4", "再分发义务", "4. Redistribution.", "5. Submission of Contributions."),
    ("Apache-2.0", "§6", "商标", "6. Trademarks.", "7. Disclaimer of Warranty."),
    ("BSD-3-Clause", "第 1-3 条", "再分发条件", "Redistribution and use in source and binary forms", "THIS SOFTWARE IS PROVIDED"),
    ("GPL-3.0", "§5", "传递修改后的源码版本", "5. Conveying Modified Source Versions.", "6. Conveying Non-Source Forms."),
    ("GPL-3.0", "§6", "传递非源码形式", "6. Conveying Non-Source Forms.", "7. Additional Terms."),
    ("GPL-3.0", "§7", "附加条款", "7. Additional Terms.", "8. Termination."),
    ("GPL-3.0", "§11", "专利", "11. Patents.", "12. No Surrender of Others' Freedom."),
    ("LGPL-3.0", "§4", "组合作品", "4. Combined Works.", "5. Combined Libraries."),
    ("LGPL-3.0", "§2", "传递修改版本", "2. Conveying Modified Versions.", "3. Object Code Incorporating Material from Library Header Files."),
    ("AGPL-3.0", "§13", "远程网络交互", "13. Remote Network Interaction; Use with the GNU General Public License.", "14. Revised Versions of this License."),
    ("AGPL-3.0", "§11", "专利", "11. Patents.", "12. No Surrender of Others' Freedom."),
    ("MPL-2.0", "§2.1", "授权（含专利）", "2.1. Grants", "2.2. Effective Date"),
    ("MPL-2.0", "§3.1", "源码形式分发", "3.1. Distribution of Source Form", "3.2. Distribution of Executable Form"),
    ("ISC", "全文", "授权条款", "Permission to use, copy, modify", "THE SOFTWARE IS PROVIDED"),
    ("Unlicense", "全文", "放弃版权", "This is free and unencumbered software", "For more information, please refer to"),
    ("CC-BY-NC-4.0", "§1(i)", "NonCommercial 定义", "NonCommercial means", "Share means to provide material"),
    ("CC-BY-NC-4.0", "§2(a)", "非商业授权", "License grant.", "Other rights."),
    ("PolyForm-Noncommercial-1.0.0", "Noncommercial Purposes", "非商业目的", "## Noncommercial Purposes", "## Noncommercial Organizations"),
    ("PolyForm-Noncommercial-1.0.0", "Patent License", "专利授权", "## Patent License", "## Noncommercial Purposes"),
    ("BUSL-1.1", "Terms", "生产使用限制与 Change Date", "The Licensor hereby grants you the right to copy", "All copies of the original and modified Licensed Work"),
    ("BUSL-1.1", "Terms", "商标", "This License does not grant you any right in any trademark or logo of", None),
)


def _opener() -> urllib.request.OpenerDirector:
    proxy = os.environ.get("HTTPS_PROXY") or os.environ.get("https_proxy")
    if proxy:
        return urllib.request.build_opener(urllib.request.ProxyHandler({"http": proxy, "https": proxy}))
    return urllib.request.build_opener()


def download() -> None:
    TEXT_DIR.mkdir(parents=True, exist_ok=True)
    opener = _opener()
    for spdx in SPDX_FILES.values():
        url = SOURCE_URL.format(spdx)
        target = TEXT_DIR / f"{spdx}.txt"
        with opener.open(url, timeout=60) as resp:
            payload = resp.read()
        target.write_bytes(payload)
        print(f"downloaded {spdx}: {len(payload)} bytes")


def build() -> None:
    DATA.mkdir(parents=True, exist_ok=True)
    sources: dict[str, dict] = {}
    for lid, spdx in SPDX_FILES.items():
        path = TEXT_DIR / f"{spdx}.txt"
        if not path.exists():
            raise FileNotFoundError(f"缺少原文：{path}（先运行 --download）")
        raw = path.read_text(encoding="utf-8")
        sources[lid] = {
            "spdx_id": spdx,
            "file": f"license_lens/data/licenses/{spdx}.txt",
            "source_url": SOURCE_URL.format(spdx),
            "sha256": hashlib.sha256(raw.encode("utf-8")).hexdigest(),
            "bytes": len(raw.encode("utf-8")),
        }

    clauses: list[dict] = []
    for lid, section, heading, start_marker, end_marker in CLAUSE_DEFS:
        text = (TEXT_DIR / f"{SPDX_FILES[lid]}.txt").read_text(encoding="utf-8")
        start = text.find(start_marker)
        if start < 0:
            raise ValueError(f"{lid} {section}: 找不到起始锚点 {start_marker!r}")
        if end_marker:
            end = text.find(end_marker, start + len(start_marker))
            if end < 0:
                raise ValueError(f"{lid} {section}: 找不到结束锚点 {end_marker!r}")
        else:
            end = text.find("\n\n", start)
            if end < 0:
                end = len(text)
        # 若切点前最后一整行只是下一节的编号（如 "j."），把它排除，避免污染条款
        if end_marker:
            line_start = text.rfind("\n", start, end)
            if line_start != -1 and re.fullmatch(r"[a-z]\.", text[line_start:end].strip()):
                end = line_start
        quote = text[start:end].strip()
        if not quote:
            raise ValueError(f"{lid} {section}: 切出的条款为空")
        # 自校验：quote 必须能在原位置精确命中
        if text[start:end].strip() != quote:
            raise AssertionError(f"{lid} {section}: 条款自校验失败")
        clauses.append(
            {
                "license_id": lid,
                "section": section,
                "heading": heading,
                "start": start,
                "end": end,
                "quote": quote,
                "text_file": sources[lid]["file"],
                "source_url": sources[lid]["source_url"],
                "text_sha256": sources[lid]["sha256"],
            }
        )

    (DATA / "sources.json").write_text(
        json.dumps({"generated_from": "SPDX license-list-data", "sources": sources}, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    (DATA / "clauses.json").write_text(
        json.dumps({"clauses": clauses}, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    print(f"built {len(clauses)} clauses from {len(sources)} license texts")


if __name__ == "__main__":
    if "--download" in sys.argv:
        download()
    build()
