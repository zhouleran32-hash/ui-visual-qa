"""Tests for recursive same-origin iframe probing, coordinate translation, and cross-origin isolation."""

from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

from tests.helpers import skip_if_no_browser
from tests.test_analyzers_batch1 import _make_base_snapshot, _make_el

import analyzers  # noqa: E402
import browser  # noqa: E402
import config  # noqa: E402
import report  # noqa: E402
import serve  # noqa: E402
import uiqa  # noqa: E402


class IframeOfflineTests(unittest.TestCase):
    def test_nested_iframe_selector_prefix_rect_translation_and_clipping(self) -> None:
        cfg = config.default_config()

        inner_snap = _make_base_snapshot(200, 120)
        inner_snap["elements"] = [
            _make_el(
                0,
                "p",
                "#faint-inner",
                {"x": 10.0, "y": 20.0, "width": 160.0, "height": 24.0},
                char_count=12,
                text_snippet="Faint nested",
                fg_color="rgb(200, 200, 200)",
                bg_layers=["rgb(255, 255, 255)"],
            ),
            # Completely scrolled above outer iframe viewport once parent scroll_y is applied.
            _make_el(
                1,
                "p",
                "#scrolled-out",
                {"x": 10.0, "y": -90.0, "width": 140.0, "height": 20.0},
                char_count=12,
                text_snippet="Scrolled off",
                fg_color="rgb(200, 200, 200)",
                bg_layers=["rgb(255, 255, 255)"],
            ),
        ]

        outer_snap = _make_base_snapshot(260, 180)
        outer_snap["frames"] = [
            {
                "frame_selector": "#inner-frame",
                "frame_element_index": 2,
                "accessible": True,
                "reason": "",
                "frame_rect": {"x": 10.0, "y": 50.0, "width": 200.0, "height": 120.0},
                "content_rect": {"x": 12.0, "y": 52.0, "width": 196.0, "height": 116.0},
                "scroll_x": 0.0,
                "scroll_y": 0.0,
                "snapshot": inner_snap,
            }
        ]

        top_snap = _make_base_snapshot(320, 640)
        top_snap["elements"] = [
            _make_el(
                0,
                "p",
                "#host-title",
                {"x": 16.0, "y": 16.0, "width": 280.0, "height": 24.0},
                char_count=12,
                text_snippet="Parent page heading",
            ),
            _make_el(
                1,
                "iframe",
                "#outer-frame",
                {"x": 20.0, "y": 100.0, "width": 264.0, "height": 184.0},
            ),
        ]
        top_snap["frames"] = [
            {
                "frame_selector": "#outer-frame",
                "frame_element_index": 1,
                "accessible": True,
                "reason": "",
                "frame_rect": {"x": 20.0, "y": 100.0, "width": 264.0, "height": 184.0},
                "content_rect": {"x": 22.0, "y": 102.0, "width": 260.0, "height": 180.0},
                "scroll_x": 0.0,
                "scroll_y": 30.0,
                "snapshot": outer_snap,
            }
        ]

        issues = analyzers.analyze(top_snap, cfg)
        low_by_sel = {i.selector: i for i in issues if i.type == "low-contrast"}

        self.assertIn("#outer-frame >> #inner-frame >> #faint-inner", low_by_sel)
        nested_issue = low_by_sel["#outer-frame >> #inner-frame >> #faint-inner"]
        self.assertEqual(nested_issue.viewport, "320x640")
        # x = 22 + 12 + 10 = 44; y = (102 - 30) + 52 + 20 = 144
        self.assertEqual(nested_issue.rect, {"x": 44.0, "y": 144.0, "width": 160.0, "height": 24.0})

        self.assertIn("#outer-frame >> #inner-frame >> #scrolled-out", low_by_sel)
        self.assertIsNone(low_by_sel["#outer-frame >> #inner-frame >> #scrolled-out"].rect)

    def test_iframe_suppresses_embedded_only_false_positives_and_parent_blank(self) -> None:
        cfg = config.default_config()

        child_snap = _make_base_snapshot(320, 640)
        child_snap["viewport"]["inner_width"] = 300
        child_snap["viewport"]["inner_height"] = 180
        child_snap["document"].update(
            {
                "client_width": 300,
                "client_height": 180,
                "scroll_width": 300,
                "viewport_meta_present": False,
            }
        )
        child_snap["fixed_elements"] = [
            {
                "element_index": 0,
                "selector": "#widget-bar",
                "position": "fixed",
                "rect": {"x": 0.0, "y": 0.0, "width": 300.0, "height": 50.0},
                "height_ratio": 0.2778,
            }
        ]
        child_snap["elements"] = [
            _make_el(
                0,
                "div",
                "#widget-wrap",
                {"x": 0.0, "y": 0.0, "width": 300.0, "height": 180.0},
                style={
                    "padding_top": 0.0,
                    "padding_right": 0.0,
                    "padding_bottom": 0.0,
                    "padding_left": 0.0,
                    "has_visible_background": True,
                },
                bg_layers=["rgb(248, 250, 252)"],
            ),
            _make_el(
                1,
                "p",
                "#widget-copy",
                {"x": 16.0, "y": 60.0, "width": 260.0, "height": 24.0},
                parent_index=0,
                char_count=30,
                text_snippet="Readable iframe widget content here",
            ),
        ]

        # Parent has 0 direct characters and hosts its UI inside #app-frame.
        top_snap = _make_base_snapshot(320, 640)
        top_snap["elements"] = [
            _make_el(0, "iframe", "#app-frame", {"x": 10.0, "y": 10.0, "width": 300.0, "height": 180.0})
        ]
        top_snap["frames"] = [
            {
                "frame_selector": "#app-frame",
                "frame_element_index": 0,
                "accessible": True,
                "reason": "",
                "frame_rect": {"x": 10.0, "y": 10.0, "width": 300.0, "height": 180.0},
                "content_rect": {"x": 10.0, "y": 10.0, "width": 300.0, "height": 180.0},
                "scroll_x": 0.0,
                "scroll_y": 0.0,
                "snapshot": child_snap,
            },
            {
                "frame_selector": "#external-ad",
                "frame_element_index": 1,
                "accessible": False,
                "reason": "cross-origin-or-blocked",
                "frame_rect": {"x": 10.0, "y": 210.0, "width": 300.0, "height": 120.0},
                "snapshot": None,
            },
        ]

        issues = analyzers.analyze(top_snap, cfg)
        self.assertEqual(issues, [], msg=f"Expected clean frame analysis, got {issues}")

    def test_iframe_scoped_config_and_inline_suppressions(self) -> None:
        cfg = config.default_config()
        cfg["ignore"] = [
            {
                "type": "low-contrast",
                "selector": "#app-frame >> .muted-note",
                "reason": "Intentional subtle timestamp shown inside embedded card",
            }
        ]

        child_snap = _make_base_snapshot(320, 640)
        child_snap["elements"] = [
            _make_el(
                0,
                "p",
                "p.muted-note",
                {"x": 8.0, "y": 8.0, "width": 120.0, "height": 20.0},
                char_count=12,
                text_snippet="2 mins ago",
                fg_color="rgb(200, 200, 200)",
                bg_layers=["rgb(255, 255, 255)"],
            ),
            _make_el(
                1,
                "p",
                "#bad-sup",
                {"x": 8.0, "y": 36.0, "width": 140.0, "height": 20.0},
                char_count=12,
                text_snippet="Broken sup",
                fg_color="rgb(200, 200, 200)",
                bg_layers=["rgb(255, 255, 255)"],
                data_uiqa_ignore="low-contrast: short",
            ),
        ]

        top_snap = _make_base_snapshot(320, 640)
        top_snap["elements"] = [
            _make_el(0, "p", "#host", {"x": 0.0, "y": 0.0, "width": 100.0, "height": 20.0}, char_count=12, text_snippet="Host text")
        ]
        top_snap["frames"] = [
            {
                "frame_selector": "#app-frame",
                "frame_element_index": 0,
                "accessible": True,
                "reason": "",
                "frame_rect": {"x": 10.0, "y": 40.0, "width": 280.0, "height": 140.0},
                "content_rect": {"x": 10.0, "y": 40.0, "width": 280.0, "height": 140.0},
                "scroll_x": 0.0,
                "scroll_y": 0.0,
                "snapshot": child_snap,
            }
        ]

        kept, suppressed = analyzers.analyze(top_snap, cfg, return_suppressed=True)
        self.assertEqual([s["selector"] for s in suppressed], ["#app-frame >> p.muted-note"])
        self.assertEqual({i.type for i in kept}, {"suppression-invalid", "low-contrast"})
        self.assertTrue(all(i.selector == "#app-frame >> #bad-sup" for i in kept))


class IframeBrowserTests(unittest.TestCase):
    def test_same_origin_src_srcdoc_and_transparent_iframe_in_browser(self) -> None:
        skip_if_no_browser(self)
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            site = root / "site"
            site.mkdir()

            (site / "widget.html").write_text(
                """<!doctype html>
<html lang="en"><head><meta charset="utf-8"><style>
  body { margin: 0; padding: 10px; font-family: system-ui, sans-serif; background: #ffffff; color: #111827; }
  .wide-strip { width: 420px; height: 24px; background: #e2e8f0; }
  .faint-copy { color: #c4c4c4; font-size: 16px; }
  @media (prefers-color-scheme: dark) {
    body { background: #0f172a; color: #f8fafc; }
    .faint-copy { color: #475569; }
  }
</style></head><body>
  <div id="wide-widget" class="wide-strip">Overflows embedded frame width</div>
  <p id="widget-faint" class="faint-copy">Low contrast inside widget iframe</p>
  <iframe id="nested-frame" title="Nested card" style="width:220px;height:60px;border:0;"
    srcdoc="<body style='margin:0;padding:8px;background:#fff;font-family:system-ui,sans-serif;'><p id='deep-faint' style='margin:0;color:#cccccc;font-size:15px;'>Deep text</p></body>">
  </iframe>
</body></html>""",
                encoding="utf-8",
            )

            (site / "index.html").write_text(
                """<!doctype html>
<html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<style>
  * { box-sizing: border-box; }
  body { margin: 0; padding: 16px; font-family: system-ui, sans-serif; background: #ffffff; color: #111827; }
  .dark-band { margin-top: 12px; padding: 8px; background: #111827; }
</style></head><body>
  <h1>Embedded Widgets Host</h1>
  <iframe id="widget-frame" title="Widget" src="widget.html" style="width:280px;height:180px;border:1px solid #cbd5e1;"></iframe>
  <section class="dark-band">
    <iframe id="trans-frame" title="Transparent widget" style="width:260px;height:64px;border:0;background:transparent;"
      srcdoc="<body style='margin:0;padding:8px;background:transparent;font-family:system-ui,sans-serif;'><p id='trans-faint' style='margin:0;color:#222222;font-size:16px;'>Dark text on dark parent</p></body>">
    </iframe>
  </section>
</body></html>""",
                encoding="utf-8",
            )

            cfg = config.default_config()
            cfg["viewports"] = [{"name": "mobile-narrow", "width": 320, "height": 640}]
            cfg["schemes"] = ["light", "dark"]

            with serve.serve_directory(site, port=0, quiet=True) as base_url:
                res = uiqa.run_audit(
                    base_url,
                    cfg=cfg,
                    out_dir=root / "out",
                    settle_ms=50,
                    tiles=0,
                )

            rep = res["report"]
            self.assertFalse(rep["dark_mode_no_difference"], msg="Dark mode changed inside iframe, so dark run must stay distinct")
            by_type_sel = {(i["type"], i["selector"]): i for i in rep["issues"]}

            self.assertIn(("page-overflow-x", "#widget-frame >> #wide-widget"), by_type_sel)
            self.assertIn(("low-contrast", "#widget-frame >> #widget-faint"), by_type_sel)
            self.assertIn(("low-contrast", "#widget-frame >> #nested-frame >> #deep-faint"), by_type_sel)
            self.assertIn(("low-contrast", "#trans-frame >> #trans-faint"), by_type_sel)

            nested_rect = by_type_sel[("low-contrast", "#widget-frame >> #nested-frame >> #deep-faint")]["rect"]
            self.assertIsNotNone(nested_rect)
            self.assertGreater(nested_rect["x"], 16.0)
            self.assertGreater(nested_rect["y"], 40.0)

    def test_cross_origin_iframe_skipped_safely_in_browser(self) -> None:
        skip_if_no_browser(self)
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            site_a = root / "a"
            site_b = root / "b"
            site_a.mkdir()
            site_b.mkdir()

            (site_b / "remote.html").write_text(
                "<!doctype html><html><body><p style='color:#cccccc'>Other port origin</p></body></html>",
                encoding="utf-8",
            )

            with serve.serve_directory(site_b, port=0, quiet=True) as url_b:
                (site_a / "index.html").write_text(
                    f"""<!doctype html>
<html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<style>body {{ margin: 0; padding: 16px; font-family: system-ui, sans-serif; color: #111827; background: #fff; }}</style>
</head><body>
  <main><h1>Host Origin</h1><p>Main page copy above embedded cross-origin widget.</p></main>
  <iframe id="xorigin" title="Cross origin" src="{url_b}/remote.html" style="width:280px;height:120px;border:1px solid #cbd5e1;"></iframe>
  <iframe id="sandboxed" title="Sandboxed" sandbox="" srcdoc="<p style='color:#cccccc'>Opaque origin</p>" style="width:280px;height:80px;border:1px solid #cbd5e1;"></iframe>
</body></html>""",
                    encoding="utf-8",
                )

                cfg = config.default_config()
                cfg["viewports"] = [{"name": "mobile-narrow", "width": 320, "height": 640}]
                cfg["schemes"] = ["light"]

                with serve.serve_directory(site_a, port=0, quiet=True) as url_a:
                    res = browser.audit_url_in_browser(url_a, cfg, settle_ms=50)
                    snap = res["runs"][0]["snapshot"]
                    frames = snap.get("frames", [])
                    self.assertEqual(len(frames), 2)
                    by_sel = {f["frame_selector"]: f for f in frames}
                    for sel in ("#xorigin", "#sandboxed"):
                        self.assertFalse(by_sel[sel]["accessible"], msg=f"Expected {sel} to be cross-origin blocked")
                        self.assertEqual(by_sel[sel]["reason"], "cross-origin-or-blocked")

                    issues = analyzers.analyze(snap, cfg)
                    self.assertEqual(issues, [])
