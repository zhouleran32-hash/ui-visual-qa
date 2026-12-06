"""Tests for Batch 1 analyzers (V4 tap boundaries, V5 hand-made snapshots, V6 browser fixtures)."""

from __future__ import annotations

import unittest

from tests.helpers import PAGES_DIR, skip_if_no_browser

import analyzers  # noqa: E402
import browser  # noqa: E402
import config  # noqa: E402


def _make_base_snapshot(width: int = 375, height: int = 812, scheme: str = "light") -> dict:
    return {
        "schema_version": 1,
        "url": "http://127.0.0.1/synthetic.html",
        "title": "Synthetic",
        "scheme": scheme,
        "viewport": {
            "name": f"{width}x{height}",
            "width": width,
            "height": height,
            "inner_width": width,
            "inner_height": height,
        },
        "document": {
            "client_width": width,
            "client_height": height,
            "scroll_width": width,
            "doc_el_scroll_width": width,
            "body_scroll_width": width,
            "scroll_height": height,
            "html_overflow_x": "visible",
            "body_overflow_x": "visible",
            "viewport_meta_present": True,
        },
        "truncated": False,
        "elements": [],
        "hit_tests": [],
        "fixed_elements": [],
        "bottom_scroll_state": {"last10_checks": []},
        "coverage_grid": {"empty_bands": []},
        "events": {},
        "focus_checks": [],
    }


def _make_el(
    idx: int,
    tag: str = "div",
    selector: str = "",
    rect: dict | None = None,
    **kwargs,
) -> dict:
    base_style = {
        "display": "block",
        "position": "static",
        "visibility": "visible",
        "overflow_x": "visible",
        "overflow_y": "visible",
        "text_overflow": "clip",
        "white_space": "normal",
        "font_size": 16.0,
        "font_weight": 400,
        "line_height_raw": "24px",
        "line_height_px": 24.0,
        "opacity": 1.0,
        "object_fit": "fill",
        "margin_top": 0.0,
        "margin_right": 0.0,
        "margin_bottom": 0.0,
        "margin_left": 0.0,
        "padding_top": 0.0,
        "padding_right": 0.0,
        "padding_bottom": 0.0,
        "padding_left": 0.0,
        "has_visible_border": False,
        "has_visible_background": False,
        "has_scrollable_x_ancestor": False,
    }
    if "style" in kwargs:
        base_style.update(kwargs.pop("style"))
    el = {
        "index": idx,
        "parent_index": None,
        "prev_sibling_index": None,
        "next_sibling_index": None,
        "tag": tag,
        "id_attr": "",
        "role": "",
        "disabled": False,
        "selector": selector or f"{tag}#{idx}",
        "text_snippet": "",
        "rect": rect or {"x": 0.0, "y": 0.0, "width": 100.0, "height": 40.0},
        "visible": True,
        "sr_only": False,
        "effective_opacity": 1.0,
        "style": base_style,
        "text_line_rects": [],
        "line_count": 1,
        "char_count": 0,
        "is_leaf_text_block": False,
        "block_char_count": 0,
        "block_line_count": 0,
        "block_line_rects": [],
        "interactive": False,
        "inline_in_text": False,
        "scroll_width": 100,
        "scroll_height": 40,
        "client_width": 100,
        "client_height": 40,
        "clip_rect": None,
        "scroll_clip_rect": None,
        "fg_color": "rgb(17, 24, 39)",
        "bg_layers": ["rgb(255, 255, 255)"],
        "contrast_indeterminate": False,
        "image": None,
        "data_uiqa_ignore": None,
    }
    el.update(kwargs)
    return el


class Batch1SnapshotUnitTests(unittest.TestCase):
    """V4 & V5: Pure-Python snapshot tests (positive, threshold boundary, and false positives)."""

    def setUp(self) -> None:
        self.cfg = config.default_config()

    def test_overflow_boundary_and_false_positives(self) -> None:
        # Exactly +1.0 tolerance -> PASS (no overflow)
        snap_ok = _make_base_snapshot(320, 640)
        snap_ok["document"]["scroll_width"] = 321.0
        self.assertEqual(analyzers.check_overflow(snap_ok, self.cfg), [])

        # +1.5 -> FAIL page-overflow-x
        snap_bad = _make_base_snapshot(320, 640)
        snap_bad["document"]["scroll_width"] = 322.0
        snap_bad["elements"] = [
            _make_el(0, "table", "#wide", {"x": 0, "y": 0, "width": 500, "height": 80}),
        ]
        issues = analyzers.check_overflow(snap_bad, self.cfg)
        self.assertEqual([i.type for i in issues], ["page-overflow-x"])
        self.assertEqual(issues[0].severity, "error")

        # False positives ignored: scroll-wrapped table + sr-only skip link + fixed bar
        snap_fp = _make_base_snapshot(320, 640)
        snap_fp["document"]["html_overflow_x"] = "hidden"
        snap_fp["elements"] = [
            _make_el(
                0,
                "table",
                "#wrapped-table",
                {"x": 0, "y": 40, "width": 700, "height": 100},
                style={"has_scrollable_x_ancestor": True},
                scroll_clip_rect={"x": 0, "y": 40, "width": 320, "height": 100},
            ),
            _make_el(
                1,
                "a",
                "a.skip-link",
                {"x": -9999, "y": 0, "width": 1, "height": 1},
                sr_only=True,
            ),
            _make_el(
                2,
                "div",
                ".fixed-deco",
                {"x": 300, "y": 0, "width": 100, "height": 20},
                style={"position": "fixed"},
            ),
        ]
        self.assertEqual(analyzers.check_overflow(snap_fp, self.cfg), [])

    def test_masked_overflow_never_reports_page_overflow_x(self) -> None:
        snap = _make_base_snapshot(320, 640)
        snap["document"]["body_overflow_x"] = "hidden"
        snap["document"]["scroll_width"] = 520
        snap["document"]["body_scroll_width"] = 520
        snap["elements"] = [_make_el(0, "div", "#banner", {"x": 0, "y": 0, "width": 520, "height": 40})]
        issues = analyzers.check_overflow(snap, self.cfg)
        self.assertEqual([i.type for i in issues], ["masked-overflow-x"])

    def test_content_clipped_and_intentional_ellipsis(self) -> None:
        snap = _make_base_snapshot()
        snap["elements"] = [
            _make_el(
                0,
                "p",
                "#clipped",
                {"x": 0, "y": 0, "width": 100, "height": 20},
                char_count=30,
                text_snippet="Cut off string",
                style={"overflow_x": "hidden"},
                text_line_rects=[{"x": 0, "y": 0, "width": 200, "height": 20}],  # 50% outside
            ),
            _make_el(
                1,
                "p",
                "#ellipsis",
                {"x": 0, "y": 30, "width": 100, "height": 20},
                char_count=30,
                text_snippet="Ellipsized label",
                style={"overflow_x": "hidden", "text_overflow": "ellipsis", "white_space": "nowrap"},
                text_line_rects=[{"x": 0, "y": 30, "width": 150, "height": 20}],
            ),
            _make_el(
                2,
                "p",
                "#edge-ok",
                {"x": 0, "y": 60, "width": 100, "height": 20},
                char_count=20,
                style={"overflow_x": "hidden"},
                text_line_rects=[{"x": 0, "y": 60, "width": 110, "height": 20}],  # ~9% outside <= 15%
            ),
        ]
        issues = analyzers.check_content_clipped(snap, self.cfg)
        self.assertEqual([(i.selector, i.type, i.severity) for i in issues], [
            ("#clipped", "content-clipped", "error"),
            ("#ellipsis", "text-truncated", "info"),
        ])

    def test_text_overlap_error_vs_warning_threshold(self) -> None:
        snap = _make_base_snapshot()
        snap["elements"] = [
            _make_el(0, "p", "#a", char_count=10, text_line_rects=[{"x": 0, "y": 0, "width": 100, "height": 20}]),
            _make_el(1, "p", "#b-err", char_count=10, text_line_rects=[{"x": 0, "y": 10, "width": 100, "height": 20}]),  # 50% overlap -> error
            _make_el(2, "p", "#c", char_count=10, text_line_rects=[{"x": 0, "y": 100, "width": 100, "height": 20}]),
            _make_el(3, "p", "#d-warn", char_count=10, text_line_rects=[{"x": 0, "y": 116, "width": 100, "height": 20}]),  # 4/20 = 20% -> warning
        ]
        issues = analyzers.check_text_overlap(snap, self.cfg)
        self.assertEqual([(i.selector, i.severity) for i in issues], [
            ("#b-err", "error"),
            ("#d-warn", "warning"),
        ])

    def test_tap_target_boundaries_and_wcag_spacing_exception(self) -> None:
        # V4 boundary: 23px vs 24px and 43px vs 44px; plus WCAG 2.5.8 spacing exception.
        snap = _make_base_snapshot(width=375, height=812)
        snap["elements"] = [
            # Adjacent 23x23 & 24x24 with 0px gap: 23x23 center is (11.5, 11.5), circle reaches x=23.5 > 23 -> error!
            _make_el(0, "button", "#b23-crowded", {"x": 0, "y": 0, "width": 23, "height": 23}, interactive=True),
            _make_el(1, "button", "#b24-crowded", {"x": 23, "y": 0, "width": 24, "height": 24}, interactive=True),
            # 23x23 with 2px gap from a 24x24 button: circle reaches 23.5 < 25 -> passes 2.5.8 spacing exception (warning < 44)
            _make_el(2, "button", "#b23-cleared", {"x": 0, "y": 50, "width": 23, "height": 23}, interactive=True),
            _make_el(3, "button", "#b24-next", {"x": 25, "y": 50, "width": 24, "height": 24}, interactive=True),
            # 43x43 -> warning; 44x44 -> pass
            _make_el(4, "button", "#b43", {"x": 0, "y": 100, "width": 43, "height": 43}, interactive=True),
            _make_el(5, "button", "#b44", {"x": 60, "y": 100, "width": 44, "height": 44}, interactive=True),
            # Standalone 20x20 with > 24px clearance from everything -> passes 2.5.8 spacing exception (NOT error; warning < 44)
            _make_el(6, "button", "#b20-spaced", {"x": 200, "y": 300, "width": 20, "height": 20}, interactive=True),
            # Two 20x20 icons whose centers are 22px apart (< 24px circle sum) -> both error!
            _make_el(7, "button", "#u1", {"x": 0, "y": 400, "width": 20, "height": 20}, interactive=True),
            _make_el(8, "button", "#u2", {"x": 22, "y": 400, "width": 20, "height": 20}, interactive=True),
            # Inline link inside running prose -> exempt!
            _make_el(9, "a", "#inline-link", {"x": 0, "y": 500, "width": 16, "height": 16}, interactive=True, inline_in_text=True),
        ]
        issues = {i.selector: i for i in analyzers.check_tap_targets(snap, self.cfg)}
        self.assertEqual(issues["#b23-crowded"].severity, "error")
        self.assertEqual(issues["#b24-crowded"].severity, "warning")
        self.assertEqual(issues["#b23-cleared"].severity, "warning")
        self.assertEqual(issues["#b43"].severity, "warning")
        self.assertNotIn("#b44", issues)
        self.assertEqual(issues["#b20-spaced"].severity, "warning")
        self.assertEqual(issues["#u1"].severity, "error")
        self.assertEqual(issues["#u2"].severity, "error")
        self.assertNotIn("#inline-link", issues)

        # Desktop viewport (> 1024) must skip tap-target checks entirely
        desktop = _make_base_snapshot(width=1280, height=800)
        desktop["elements"] = [_make_el(0, "button", "#b18", {"x": 0, "y": 0, "width": 18, "height": 18}, interactive=True)]
        self.assertEqual(analyzers.check_tap_targets(desktop, self.cfg), [])

    def test_viewport_meta_mobile_vs_desktop(self) -> None:
        mobile = _make_base_snapshot(width=375, height=812)
        mobile["document"]["viewport_meta_present"] = False
        mobile["viewport"]["inner_width"] = 980
        self.assertEqual([i.type for i in analyzers.check_viewport_meta(mobile, self.cfg)], ["viewport-meta-missing"])

        # With <meta name="viewport" content="width=device-width"> present, overflowing content shouldn't blame viewport meta
        mobile_with_meta = _make_base_snapshot(width=375, height=812)
        mobile_with_meta["document"]["viewport_meta_present"] = True
        mobile_with_meta["document"]["viewport_meta_content"] = "width=device-width, initial-scale=1"
        mobile_with_meta["viewport"]["inner_width"] = 720
        self.assertEqual(analyzers.check_viewport_meta(mobile_with_meta, self.cfg), [])

        desktop = _make_base_snapshot(width=1280, height=800)
        desktop["document"]["viewport_meta_present"] = False
        desktop["viewport"]["inner_width"] = 1280
        self.assertEqual(analyzers.check_viewport_meta(desktop, self.cfg), [])


class Batch1BrowserFixtureTests(unittest.TestCase):
    """V6 (part): Real Chromium runs on Batch 1 defect fixtures."""

    def test_batch1_browser_fixtures(self) -> None:
        skip_if_no_browser(self)
        cfg = config.default_config()
        cfg["viewports"] = [
            {"name": "mobile", "width": 320, "height": 640},
            {"name": "desktop", "width": 1280, "height": 800},
        ]
        cfg["schemes"] = ["light"]

        cases = [
            ("overflow_table.html", "320x640", {"page-overflow-x"}, {"masked-overflow-x"}),
            ("overflow_image.html", "320x640", {"page-overflow-x"}, {"masked-overflow-x"}),
            ("masked_overflow.html", "320x640", {"masked-overflow-x"}, {"page-overflow-x"}),
            ("clipped_text.html", "320x640", {"content-clipped"}, set()),
            ("text_overlap.html", "320x640", {"text-overlap"}, set()),
            ("obscured_button.html", "320x640", {"control-obscured"}, set()),
            ("tiny_targets.html", "320x640", {"tap-target-small"}, set()),
            ("no_viewport_meta.html", "320x640", {"viewport-meta-missing"}, set()),
            ("good_responsive.html", "320x640", set(), {"page-overflow-x", "masked-overflow-x", "content-clipped", "text-overlap", "control-obscured", "tap-target-small", "viewport-meta-missing"}),
        ]

        for fname, vp_check, expected_types, forbidden_types in cases:
            url, _ = browser.validate_target_url(str(PAGES_DIR / fname))
            res = browser.audit_url_in_browser(url, cfg, settle_ms=50)
            by_vp = {r["viewport"]: r["snapshot"] for r in res["runs"]}
            snap = by_vp[vp_check]
            issues = analyzers.analyze(snap, cfg)
            found = {i.type for i in issues}
            for exp in expected_types:
                self.assertIn(exp, found, msg=f"{fname} @ {vp_check} missing {exp}; found={found}")
            for forb in forbidden_types:
                self.assertNotIn(forb, found, msg=f"{fname} @ {vp_check} unexpectedly reported {forb}; issues={issues}")

        # Verify tiny_targets is NOT flagged on desktop 1280x800, and no_viewport_meta NOT on desktop
        for fname in ("tiny_targets.html", "no_viewport_meta.html"):
            url, _ = browser.validate_target_url(str(PAGES_DIR / fname))
            res = browser.audit_url_in_browser(url, cfg, settle_ms=50)
            desk_snap = {r["viewport"]: r["snapshot"] for r in res["runs"]}["1280x800"]
            desk_types = {i.type for i in analyzers.analyze(desk_snap, cfg)}
            self.assertNotIn("tap-target-small", desk_types)
            self.assertNotIn("viewport-meta-missing", desk_types)


if __name__ == "__main__":
    unittest.main()
