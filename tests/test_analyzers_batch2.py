"""Tests for Batch 2 analyzers, committed real snapshots (V5), and full 24-fixture manifest (V6)."""

from __future__ import annotations

import json
import subprocess
import sys
import unittest

from tests.helpers import FIXTURES_DIR, PAGES_DIR, SCRIPTS_DIR, SNAPSHOTS_DIR, skip_if_no_browser
from tests.test_analyzers_batch1 import _make_base_snapshot, _make_el

import analyzers  # noqa: E402
import browser  # noqa: E402
import config  # noqa: E402


class Batch2SnapshotUnitTests(unittest.TestCase):
    """V4 & V5: Pure-Python unit tests for all Batch 2 checks (boundary, positive, false positives)."""

    def setUp(self) -> None:
        self.cfg = config.default_config()

    def test_contrast_thresholds_disabled_and_indeterminate(self) -> None:
        snap = _make_base_snapshot()
        snap["elements"] = [
            # #767676 on white -> 4.54:1 PASS
            _make_el(0, "p", "#p-ok", char_count=10, text_snippet="Good gray", fg_color="rgb(118, 118, 118)", bg_layers=["rgb(255, 255, 255)"]),
            # #777777 on white -> 4.48:1 WARNING (< 4.5)
            _make_el(1, "p", "#p-warn", char_count=10, text_snippet="Borderline", fg_color="rgb(119, 119, 119)", bg_layers=["rgb(255, 255, 255)"]),
            # #bbbbbb on white -> 1.92:1 ERROR (< 3.0)
            _make_el(2, "p", "#p-err", char_count=10, text_snippet="Too faint", fg_color="rgb(187, 187, 187)", bg_layers=["rgb(255, 255, 255)"]),
            # Large text (24px) at #808080 (3.95:1 >= 3.0) -> PASS
            _make_el(3, "h2", "#h-large-ok", char_count=10, text_snippet="Big heading", fg_color="rgb(128, 128, 128)", bg_layers=["rgb(255, 255, 255)"], style={"font_size": 24.0}),
            # Disabled button with low contrast -> skipped!
            _make_el(4, "button", "#btn-dis", char_count=10, text_snippet="Disabled", disabled=True, fg_color="rgb(200, 200, 200)", bg_layers=["rgb(255, 255, 255)"]),
            # Gradient background -> contrast-indeterminate (info, low)
            _make_el(5, "p", "#grad", char_count=10, text_snippet="On gradient", contrast_indeterminate=True, indeterminate_reason="background-image"),
        ]
        issues = {i.selector: i for i in analyzers.check_contrast(snap, self.cfg)}
        self.assertNotIn("#p-ok", issues)
        self.assertEqual(issues["#p-warn"].severity, "warning")
        self.assertIn("#", issues["#p-warn"].fix_hint)
        self.assertEqual(issues["#p-err"].severity, "error")
        self.assertNotIn("#h-large-ok", issues)
        self.assertNotIn("#btn-dis", issues)
        self.assertEqual(issues["#grad"].type, "contrast-indeterminate")
        self.assertEqual(issues["#grad"].severity, "info")

    def test_typography_thresholds_and_false_positives(self) -> None:
        snap = _make_base_snapshot(width=1440, height=900)
        snap["elements"] = [
            _make_el(0, "p", "#f89", char_count=12, text_snippet="tiny", style={"font_size": 8.9}),
            _make_el(1, "p", "#f90", char_count=12, text_snippet="small", style={"font_size": 9.0}),
            _make_el(2, "p", "#f119", char_count=12, text_snippet="warn", style={"font_size": 11.9}),
            _make_el(3, "p", "#f120", char_count=12, text_snippet="ok", style={"font_size": 12.0}),
            _make_el(4, "p", "#long", is_leaf_text_block=True, block_char_count=240, block_line_count=2, text_snippet="Long line"),
            _make_el(5, "p", "#short-multi", is_leaf_text_block=True, block_char_count=45, block_line_count=4, text_snippet="Very narrow"),
            # Short 1-line UI label must NOT trigger line-too-short
            _make_el(6, "p", "#label-1line", is_leaf_text_block=True, block_char_count=10, block_line_count=1, text_snippet="Status"),
            # Tight line-height on multi-line body text (< 1.2 * 16 = 19.2)
            _make_el(7, "p", "#tight-lh", is_leaf_text_block=True, block_char_count=80, block_line_count=2, text_snippet="Tight lines", style={"font_size": 16.0, "line_height_px": 17.6}),
        ]
        issues = analyzers.check_typography(snap, self.cfg)
        by_sel_type = {(i.selector, i.type): i for i in issues}
        self.assertEqual(by_sel_type[("#f89", "font-too-small")].severity, "error")
        self.assertEqual(by_sel_type[("#f90", "font-too-small")].severity, "warning")
        self.assertEqual(by_sel_type[("#f119", "font-too-small")].severity, "warning")
        self.assertNotIn(("#f120", "font-too-small"), by_sel_type)
        self.assertIn(("#long", "line-too-long"), by_sel_type)
        self.assertIn(("#short-multi", "line-too-short"), by_sel_type)
        self.assertNotIn(("#label-1line", "line-too-short"), by_sel_type)
        self.assertIn(("#tight-lh", "line-height-tight"), by_sel_type)

    def test_spacing_cramped_heading_proximity_and_uneven_gaps(self) -> None:
        snap = _make_base_snapshot()
        snap["elements"] = [
            _make_el(
                0,
                "div",
                "#card-tight",
                {"x": 10, "y": 10, "width": 200, "height": 40},
                char_count=10,
                text_snippet="Tight",
                style={"has_visible_border": True, "border_left": 1, "border_right": 1, "border_top": 1, "border_bottom": 1, "font_size": 16.0},
                text_line_rects=[{"x": 12, "y": 15, "width": 50, "height": 20}],  # 1px from inner left < 5.6px
            ),
            # Prev block, heading, next block (gap_above=2, gap_below=20 -> diff 18 > 4)
            _make_el(1, "p", "#prev", {"x": 10, "y": 70, "width": 200, "height": 20}, prev_sibling_index=None, next_sibling_index=2),
            _make_el(2, "h2", "#bad-h2", {"x": 10, "y": 92, "width": 200, "height": 24}, text_snippet="Heading", prev_sibling_index=1, next_sibling_index=3),
            _make_el(3, "p", "#next", {"x": 10, "y": 136, "width": 200, "height": 20}, prev_sibling_index=2, next_sibling_index=None),
            # Parent list with 3 <li> children having gaps 8px and 24px (spread 16 >= 8)
            _make_el(4, "ul", "#uneven-list", {"x": 10, "y": 200, "width": 200, "height": 120}),
            _make_el(5, "li", "#li1", {"x": 10, "y": 200, "width": 200, "height": 20}, parent_index=4),
            _make_el(6, "li", "#li2", {"x": 10, "y": 228, "width": 200, "height": 20}, parent_index=4),  # gap 8
            _make_el(7, "li", "#li3", {"x": 10, "y": 272, "width": 200, "height": 20}, parent_index=4),  # gap 24
        ]
        found = {(i.type, i.selector) for i in analyzers.check_spacing(snap, self.cfg)}
        self.assertIn(("cramped-padding", "#card-tight"), found)
        self.assertIn(("heading-proximity", "#bad-h2"), found)
        self.assertIn(("uneven-gaps", "#uneven-list"), found)

    def test_images_fixed_events_blank_empty_and_focus(self) -> None:
        snap = _make_base_snapshot()
        snap["elements"] = [
            _make_el(0, "img", "#broken", image={"src": "x.png", "alt_present": True, "alt": "x", "complete": True, "naturalWidth": 0, "naturalHeight": 0, "renderedWidth": 0, "renderedHeight": 0}),
            _make_el(1, "img", "#distorted", image={"src": "y.png", "alt_present": True, "alt": "y", "complete": True, "naturalWidth": 100, "naturalHeight": 100, "renderedWidth": 200, "renderedHeight": 100}, style={"object_fit": "fill"}),
            _make_el(2, "img", "#no-alt", image={"src": "z.png", "alt_present": False, "alt": "", "complete": True, "naturalWidth": 100, "naturalHeight": 100, "renderedWidth": 100, "renderedHeight": 100}),
            _make_el(3, "img", "#cover-ok", image={"src": "ok.png", "alt_present": True, "alt": "", "complete": True, "naturalWidth": 100, "naturalHeight": 100, "renderedWidth": 200, "renderedHeight": 100}, style={"object_fit": "cover"}),
            _make_el(4, "p", "#covered-p", text_snippet="Bottom text", char_count=25),
        ]
        snap["fixed_elements"] = [{"element_index": 99, "selector": "#huge-bar", "position": "fixed", "rect": {"x": 0, "y": 0, "width": 375, "height": 300}, "height_ratio": 0.37}]
        snap["bottom_scroll_state"] = {"last10_checks": [{"element_index": 4, "selector": "#covered-p", "text_snippet": "Bottom text", "covered_by_fixed": True, "coverer_selector": "#huge-bar"}]}
        snap["events"] = {
            "console_errors": [{"text": "err"}, {"text": "err"}],
            "page_errors": [{"text": "TypeError"}],
            "request_failed": [
                {"url": "http://127.0.0.1/aborted.js", "failure": "net::ERR_ABORTED"},
                {"url": "http://127.0.0.1/bad.js", "failure": "net::ERR_FAILED"},
            ],
            "http_errors": [{"url": "http://127.0.0.1/404.png", "status": 404}],
        }
        snap["coverage_grid"] = {"band_px": 25, "total_height": 1400, "empty_bands": [{"y_start": 100, "y_end": 950, "height": 850}]}
        snap["focus_checks"] = [{"selector": "#no-focus-btn", "text_snippet": "Click", "has_visible_focus": False, "focused_outline": "0px none", "focused_box_shadow": "none"}]

        issues = analyzers.analyze(snap, self.cfg)
        types = {i.type for i in issues}
        self.assertTrue({"image-broken", "image-distorted", "image-missing-alt", "fixed-too-large", "fixed-covers-content", "console-error", "page-error", "request-failed", "http-error", "large-empty-region", "focus-not-visible"}.issubset(types))
        # ERR_ABORTED must be ignored, cover-ok must not report distorted
        req_selectors = {i.selector for i in issues if i.type == "request-failed"}
        self.assertNotIn("http://127.0.0.1/aborted.js", req_selectors)
        self.assertNotIn("#cover-ok", {i.selector for i in issues if i.type == "image-distorted"})

    def test_committed_real_snapshots_match_manifest(self) -> None:
        """V5: Run analyzers offline on all 24 committed real Chromium snapshots."""
        manifest = json.loads((FIXTURES_DIR / "manifest.json").read_text(encoding="utf-8"))
        self.assertGreaterEqual(len(manifest["pages"]), 22)

        for entry in manifest["pages"]:
            snap_file = SNAPSHOTS_DIR / entry["snapshot"]
            self.assertTrue(snap_file.is_file(), f"Missing snapshot {snap_file}")
            snap = json.loads(snap_file.read_text(encoding="utf-8"))
            vp = f"{snap['viewport']['width']}x{snap['viewport']['height']}"
            scheme = snap["scheme"]

            matching_cases = [c for c in entry["cases"] if c["viewport"] == vp and c["scheme"] == scheme]
            self.assertTrue(matching_cases, f"Manifest missing case for {entry['file']} @ {vp}/{scheme}")
            case = matching_cases[0]
            kept, sup = analyzers.analyze(snap, self.cfg, return_suppressed=True)
            found_types = {i.type for i in kept}
            for exp in case.get("expected_types", []):
                self.assertIn(exp, found_types, msg=f"{entry['snapshot']}: expected {exp}, got {found_types}")
            for forb in case.get("forbidden_types", []):
                self.assertNotIn(forb, found_types, msg=f"{entry['snapshot']}: forbidden {forb} appeared")
            for forb_sev in case.get("forbidden_severities", []):
                bad = [i for i in kept if i.severity == forb_sev]
                self.assertEqual(bad, [], msg=f"{entry['snapshot']}: forbidden severity {forb_sev}: {bad}")
            for exp_type, exp_sev in case.get("expected_severities", {}).items():
                sevs = {i.severity for i in kept if i.type == exp_type}
                self.assertIn(exp_sev, sevs, msg=f"{entry['snapshot']}: expected {exp_type} severity {exp_sev}, got {sevs}")
            for exp_sup in case.get("expected_suppressed_types", []):
                self.assertIn(exp_sup, {s["type"] for s in sup})

    def test_analyzers_cli_offline(self) -> None:
        script = str(SCRIPTS_DIR / "analyzers.py")
        help_res = subprocess.run([sys.executable, script, "--help"], capture_output=True, text=True, check=False)
        self.assertEqual(help_res.returncode, 0)
        res = subprocess.run(
            [sys.executable, script, "--snapshot", str(SNAPSHOTS_DIR / "low_contrast.json")],
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertEqual(res.returncode, 1)
        self.assertIn("STATUS: FAIL", res.stdout)


class FullManifestBrowserTests(unittest.TestCase):
    """V6: Live Chromium verification across all 24 manifest fixtures and clean controls."""

    def test_all_manifest_pages_in_browser(self) -> None:
        skip_if_no_browser(self)
        manifest = json.loads((FIXTURES_DIR / "manifest.json").read_text(encoding="utf-8"))
        base_cfg = config.default_config()

        for entry in manifest["pages"]:
            page_path = PAGES_DIR / entry["file"]
            url, _ = browser.validate_target_url(str(page_path))

            if entry.get("clean_all_viewports"):
                # Verify all 5 default viewports x light/dark produce zero errors and zero warnings.
                res = browser.audit_url_in_browser(url, base_cfg, settle_ms=20)
                for run in res["runs"]:
                    self.assertIsNone(run["error"], msg=f"{entry['file']} run error: {run['error']}")
                    issues = analyzers.analyze(run["snapshot"], base_cfg)
                    bad = [i for i in issues if i.severity in ("error", "warning")]
                    self.assertEqual(
                        bad,
                        [],
                        msg=f"{entry['file']} @ {run['viewport']}/{run['scheme']} had unexpected errors/warnings: {bad}",
                    )
                continue

            # Run the exact (viewport, scheme) pairs declared for this defect fixture.
            vp_map = {}
            schemes = []
            for c in entry["cases"]:
                w_str, h_str = c["viewport"].split("x")
                vp_map[c["viewport"]] = {"name": c["viewport"], "width": int(w_str), "height": int(h_str)}
                if c["scheme"] not in schemes:
                    schemes.append(c["scheme"])
            run_cfg = config.default_config()
            run_cfg["viewports"] = list(vp_map.values())
            run_cfg["schemes"] = schemes
            res = browser.audit_url_in_browser(url, run_cfg, settle_ms=20)
            by_key = {(r["viewport"], r["scheme"]): r for r in res["runs"]}

            for c in entry["cases"]:
                r = by_key[(c["viewport"], c["scheme"])]
                self.assertIsNone(r["error"])
                kept, sup = analyzers.analyze(r["snapshot"], run_cfg, return_suppressed=True)
                found_types = {i.type for i in kept}
                for exp in c.get("expected_types", []):
                    self.assertIn(exp, found_types, msg=f"{entry['file']} @ {c['viewport']}/{c['scheme']}: missing {exp}; got {found_types}")
                for forb in c.get("forbidden_types", []):
                    self.assertNotIn(forb, found_types, msg=f"{entry['file']} @ {c['viewport']}/{c['scheme']}: forbidden {forb}")
                for exp_type, exp_sev in c.get("expected_severities", {}).items():
                    sevs = {i.severity for i in kept if i.type == exp_type}
                    self.assertIn(exp_sev, sevs, msg=f"{entry['file']}: expected {exp_type} severity {exp_sev}, got {sevs}")
                for exp_sup in c.get("expected_suppressed_types", []):
                    self.assertIn(exp_sup, {s["type"] for s in sup})


if __name__ == "__main__":
    unittest.main()
