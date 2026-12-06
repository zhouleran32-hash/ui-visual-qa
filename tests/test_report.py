"""Tests for report.py covering V1 (unit) and V3 (fingerprint/order stability)."""

from __future__ import annotations

import json
import random
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from tests.helpers import SCRIPTS_DIR

import report  # noqa: E402


def _sample_issues() -> list[report.Issue]:
    return [
        report.Issue(
            type="low-contrast",
            severity="warning",
            confidence="high",
            viewport="375x812",
            scheme="light",
            selector=".muted",
            text_snippet="Read more",
            measured=3.1,
            threshold=4.5,
            message="Contrast ratio 3.10:1 is below 4.50:1.",
            fix_hint="Use #6f6f6f.",
            reference="WCAG 1.4.3",
            document_order=4,
        ),
        report.Issue(
            type="page-overflow-x",
            severity="error",
            confidence="high",
            viewport="320x640",
            scheme="light",
            selector="table.wide",
            text_snippet="Monthly metrics",
            measured=520,
            threshold=321,
            message="Page overflows horizontally.",
            fix_hint="Wrap table in overflow-x: auto.",
            reference="WCAG 1.4.10",
            document_order=2,
        ),
        report.Issue(
            type="page-overflow-x",
            severity="error",
            confidence="high",
            viewport="375x812",
            scheme="light",
            selector="table.wide",
            text_snippet="Monthly metrics",
            measured=520,
            threshold=376,
            message="Page overflows horizontally.",
            fix_hint="Wrap table in overflow-x: auto.",
            reference="WCAG 1.4.10",
            document_order=2,
        ),
        report.Issue(
            type="image-missing-alt",
            severity="info",
            confidence="high",
            viewport="1280x800",
            scheme="light",
            selector="img.hero",
            measured="missing",
            threshold="non-empty alt",
            message="Image has no alt attribute.",
            fix_hint="Add descriptive alt text or alt=''.",
            document_order=1,
        ),
    ]


class ReportTests(unittest.TestCase):
    def test_merge_rank_and_order_independence(self) -> None:
        base_issues = _sample_issues()
        rep_a = report.build_report(
            base_issues,
            suppressed=[{"type": "text-overlap", "selector": ".deco", "viewport": "320x640", "scheme": "light", "reason": "Decorative overlapping badge"}],
            target="examples/demo.html",
            viewports=["320x640", "375x812", "1280x800"],
            schemes=["light"],
        )
        # V3: Shuffling input order must yield identical IDs, fingerprints, and ranking.
        rng = random.Random(12345)
        shuffled = list(base_issues)
        rng.shuffle(shuffled)
        rep_b = report.build_report(
            shuffled,
            suppressed=[{"type": "text-overlap", "selector": ".deco", "viewport": "320x640", "scheme": "light", "reason": "Decorative overlapping badge"}],
            target="examples/demo.html",
            viewports=["320x640", "375x812", "1280x800"],
            schemes=["light"],
        )
        self.assertEqual(rep_a["issues"], rep_b["issues"])
        self.assertEqual(rep_a["summary"], rep_b["summary"])

        # Errors rank first, merged overflow spans 2 viewports.
        self.assertEqual(rep_a["issues"][0]["id"], "#1")
        self.assertEqual(rep_a["issues"][0]["type"], "page-overflow-x")
        self.assertEqual(rep_a["issues"][0]["viewport_count"], 2)
        self.assertEqual(rep_a["issues"][1]["id"], "#2")
        self.assertEqual(rep_a["issues"][1]["type"], "low-contrast")
        self.assertEqual(rep_a["issues"][2]["id"], "#3")
        self.assertEqual(rep_a["issues"][2]["type"], "image-missing-alt")
        self.assertEqual(rep_a["summary"]["suppressed_count"], 1)

    def test_dark_mode_no_difference_deduplication(self) -> None:
        light = report.Issue(
            type="low-contrast",
            severity="warning",
            confidence="high",
            viewport="375x812",
            scheme="light",
            selector=".muted",
            text_snippet="Read more",
            measured=3.1,
            threshold=4.5,
        )
        dark = report.Issue(
            type="low-contrast",
            severity="warning",
            confidence="high",
            viewport="375x812",
            scheme="dark",
            selector=".muted",
            text_snippet="Read more",
            measured=3.1,
            threshold=4.5,
        )
        run_meta = [
            {"viewport": "375x812", "scheme": "light", "color_fingerprint": "abc123"},
            {"viewport": "375x812", "scheme": "dark", "color_fingerprint": "abc123"},
        ]
        rep = report.build_report([light, dark], run_meta=run_meta, viewports=["375x812"], schemes=["light", "dark"])
        self.assertTrue(rep["dark_mode_no_difference"])
        self.assertEqual(len(rep["issues"][0]["occurrences"]), 1)
        md = report.render_markdown(rep)
        self.assertIn("dark mode: no difference detected", md)

    def test_compare_resolved_new_unchanged_and_selector_changed(self) -> None:
        before = report.build_report(_sample_issues(), target="before.html")
        # Fix overflow, keep low-contrast under a new selector with same text_snippet, add new warning.
        after_issues = [
            report.Issue(
                type="low-contrast",
                severity="warning",
                confidence="high",
                viewport="375x812",
                scheme="light",
                selector=".muted-v2",
                text_snippet="Read more",
                measured=3.1,
                threshold=4.5,
            ),
            report.Issue(
                type="font-too-small",
                severity="warning",
                confidence="high",
                viewport="320x640",
                scheme="light",
                selector=".footnote",
                text_snippet="Fine print",
                measured=10,
                threshold=12,
            ),
            report.Issue(
                type="image-missing-alt",
                severity="info",
                confidence="high",
                viewport="1280x800",
                scheme="light",
                selector="img.hero",
            ),
        ]
        after = report.build_report(after_issues, target="after.html")
        diff = report.compare_reports(before, after)
        self.assertTrue(diff["passed"])  # 0 new errors and 0 remaining errors
        self.assertEqual(len(diff["resolved"]), 2)  # both overflow occurrences resolved
        self.assertEqual(len(diff["new"]), 1)
        self.assertEqual(diff["selector_changed_count"], 1)
        self.assertEqual(diff["unchanged"][1]["match"], "selector changed")

    def test_compare_cli_and_markdown_rendering(self) -> None:
        before = report.build_report(_sample_issues(), target="before.html")
        after_clean = report.build_report([], target="after.html")
        with tempfile.TemporaryDirectory() as tmp:
            b_path = Path(tmp) / "before.json"
            a_path = Path(tmp) / "after.json"
            md_path = Path(tmp) / "report.md"
            b_path.write_text(json.dumps(before), encoding="utf-8")
            a_path.write_text(json.dumps(after_clean), encoding="utf-8")

            script = str(SCRIPTS_DIR / "report.py")
            help_res = subprocess.run([sys.executable, script, "--help"], capture_output=True, text=True, check=False)
            self.assertEqual(help_res.returncode, 0)

            rep_res = subprocess.run(
                [sys.executable, script, "--report", str(b_path), "--md", str(md_path)],
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(rep_res.returncode, 1)  # before has errors
            self.assertIn("STATUS: FAIL", rep_res.stdout)
            self.assertTrue(md_path.is_file())
            self.assertLessEqual(len(md_path.read_text(encoding="utf-8").splitlines()), 200)

            cmp_res = subprocess.run(
                [sys.executable, script, "--compare", str(b_path), str(a_path)],
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(cmp_res.returncode, 0)
            self.assertIn("STATUS: PASS", cmp_res.stdout)


if __name__ == "__main__":
    unittest.main()
