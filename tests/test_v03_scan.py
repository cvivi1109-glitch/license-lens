"""v0.3：法条原文完整性与真实项目扫描。"""

import io
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path

from license_lens.clauses import SOURCES, clauses_for, verify_integrity
from license_lens.cli import main
from license_lens.project_scan import (
    detect_header_license,
    detect_license_text,
    scan_file,
    scan_project,
)

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "license_lens" / "data" / "licenses"
DEMO = ROOT / "examples" / "demo-project"


def run(*argv):
    out, err = io.StringIO(), io.StringIO()
    with redirect_stdout(out), redirect_stderr(err):
        code = main(list(argv))
    return code, out.getvalue(), err.getvalue()


class TestClauseIntegrity(unittest.TestCase):
    def test_integrity_has_no_problems(self):
        self.assertEqual(verify_integrity(), [])

    def test_twelve_embedded_sources(self):
        self.assertEqual(len(SOURCES), 12)

    def test_23_clauses(self):
        total = sum(len(clauses_for(lid)) for lid in SOURCES)
        self.assertEqual(total, 23)

    def test_every_quote_is_verbatim_at_recorded_offset(self):
        for lid, source in SOURCES.items():
            raw = (ROOT / source["file"]).read_text(encoding="utf-8")
            for clause in clauses_for(lid):
                self.assertEqual(raw[clause.start:clause.end].strip(), clause.quote, f"{lid} {clause.section}")

    def test_gpl5_contains_key_sentence(self):
        clause = [c for c in clauses_for("GPL-3.0") if c.section == "§5"][0]
        self.assertIn("You must license the entire work, as a whole, under this License", clause.quote)

    def test_mit_contains_notice_requirement(self):
        clause = clauses_for("MIT")[0]
        self.assertIn("The above copyright notice and this permission notice shall be included", clause.quote)

    def test_citations_cli_verify(self):
        code, out, _ = run("citations", "MIT", "--verify")
        self.assertEqual(code, 0)
        self.assertIn("完整性校验通过", out)


class TestLicenseDetection(unittest.TestCase):
    def test_all_official_texts_identified_correctly(self):
        for path in DATA.glob("*.txt"):
            expected = path.stem.replace("-only", "")
            detected, score, _ = detect_license_text(path.read_text(encoding="utf-8"))
            self.assertEqual(detected, expected, f"{path.stem} -> {detected} ({score}%)")

    def test_lgpl_not_confused_with_gpl(self):
        text = (DATA / "LGPL-3.0-only.txt").read_text(encoding="utf-8")
        self.assertEqual(detect_license_text(text)[0], "LGPL-3.0")

    def test_gpl_not_confused_with_lgpl(self):
        text = (DATA / "GPL-3.0-only.txt").read_text(encoding="utf-8")
        self.assertEqual(detect_license_text(text)[0], "GPL-3.0")

    def test_bsd2_variant_is_not_auto_confirmed_as_bsd3(self):
        text = (DATA / "BSD-3-Clause.txt").read_text(encoding="utf-8")
        text = text.replace(
            "3. Neither the name of the copyright holder nor the names of its contributors may be used "
            "to endorse or promote products derived from this software without specific prior written permission.",
            "",
        )
        detected, score, evidence = detect_license_text(text)
        self.assertIsNone(detected)
        self.assertLess(score, 90)
        self.assertIn("人工确认", evidence)

    def test_header_detection_mit(self):
        header = (
            "# Permission is hereby granted, free of charge, to any person obtaining a copy\n"
            "# The above copyright notice and this permission notice shall be included in all copies\n"
        )
        self.assertEqual(detect_header_license(header)[0], "MIT")


class TestScanFile(unittest.TestCase):
    def test_app_py_detected_as_mit(self):
        report = scan_file(DEMO / "src" / "app.py")
        self.assertEqual(report.detected, "MIT")
        self.assertTrue(any(f.kind == "SPDX" and f.line == 1 for f in report.findings))

    def test_legacy_py_detected_as_gpl(self):
        report = scan_file(DEMO / "src" / "vendor" / "legacy.py")
        self.assertEqual(report.detected, "GPL-3.0")

    def test_scanner_source_has_no_self_referential_false_positives(self):
        report = scan_file(ROOT / "license_lens" / "project_scan.py")
        self.assertFalse(any(f.kind == "Notice" for f in report.findings))
        self.assertFalse(any(f.kind == "SPDX" and f.line > 1 for f in report.findings))

    def test_unknown_file_is_not_guessed(self):
        report = scan_file(ROOT / "README.md")
        self.assertIsNone(report.detected)

    def test_license_file_uses_similarity_detection(self):
        report = scan_file(DATA / "BSD-3-Clause.txt")
        self.assertEqual(report.detected, "BSD-3-Clause")

    def test_mit_license_file(self):
        report = scan_file(DATA / "MIT.txt")
        self.assertEqual(report.detected, "MIT")


class TestScanProject(unittest.TestCase):
    def test_demo_project_has_two_conflicts(self):
        report = scan_project(DEMO)
        self.assertEqual(report.project_license, "MIT")
        self.assertEqual(len(report.conflicts), 1)
        self.assertEqual(len(report.source_conflicts), 1)
        self.assertEqual([d.name for d, _ in report.conflicts], ["some-gpl-tool"])
        self.assertIn("legacy.py", report.source_conflicts[0][0].path)

    def test_unknown_dependency_is_not_guessed(self):
        report = scan_project(DEMO)
        numpy = [d for d in report.dependencies if d.name == "numpy"][0]
        self.assertIsNone(numpy.license_id)

    def test_repo_scan_is_clean_of_false_positives(self):
        report = scan_project(ROOT)
        self.assertEqual(report.project_license, "MIT")
        self.assertFalse(any(f.kind == "Notice" for f in report.source_findings))
        self.assertEqual(report.conflicts, ())
        self.assertEqual(report.source_conflicts, ())

    def test_ignore_file_excludes_demo_project(self):
        report = scan_project(ROOT)
        self.assertFalse(any("demo-project" in f.path for f in report.source_findings))

    def test_cli_exit_codes(self):
        code, out, _ = run("scan-project", str(DEMO))
        self.assertEqual(code, 2)
        self.assertIn("发现 2 个许可证冲突", out)

        code, out, _ = run("scan-file", str(DEMO / "src" / "app.py"))
        self.assertEqual(code, 0)
        self.assertIn("MIT", out)

        code, _, _ = run("scan-file", str(ROOT / "README.md"))
        self.assertEqual(code, 1)


if __name__ == "__main__":
    unittest.main()
