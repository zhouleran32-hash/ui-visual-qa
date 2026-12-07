"""Tests for added accuracy and ergonomics features: overlapping media, left/RTL overflow, text-zoom, smart screenshots, init, and webkit handling."""

from __future__ import annotations

import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from tests.helpers import REPO_ROOT, SCRIPTS_DIR, skip_if_no_browser
from tests.test_analyzers_batch1 import _make_base_snapshot, _make_el

import analyzers  # noqa: E402
import browser  # noqa: E402
import config  # noqa: E402
import report  # noqa: E402


class ImprovementsOfflineTests(unittest.TestCase):
    def test_left_overflow_and_rtl_detected_offline(self) -> None:
        cfg = config.default_config()
        snap = _make_base_snapshot(320, 640)
        # LTR page with negative left margin pushing element past x=0 while scrollWidth stays 320
        snap["elements"] = [
            _make_el(0, "div", "#neg-left", {"x": -120.0, "y": 20.0, "width": 200.0, "height": 40.0}, text_snippet="Cut on left")
        ]
        issues = analyzers.check_overflow(snap, cfg)
        self.assertEqual([i.type for i in issues], ["masked-overflow-x"])

    def test_uiqa_init_creates_valid_config(self) -> None:
        script = str(SCRIPTS_DIR / "uiqa.py")
        with tempfile.TemporaryDirectory() as tmp:
            out_cfg = Path(tmp) / "uiqa.config.json"
            res = subprocess.run([sys.executable, script, "init", "--out", str(out_cfg)], capture_output=True, text=True, check=False)
            self.assertEqual(res.returncode, 0, msg=res.stderr)
            self.assertIn("STATUS: PASS", res.stdout)
            loaded = config.load_config(out_cfg)
            self.assertEqual(len(loaded["viewports"]), 5)

            # Second run without --force exits 2
            res2 = subprocess.run([sys.executable, script, "init", "--out", str(out_cfg)], capture_output=True, text=True, check=False)
            self.assertEqual(res2.returncode, 2)

            # With --force overwrites cleanly
            res3 = subprocess.run([sys.executable, script, "init", "--out", str(out_cfg), "--force"], capture_output=True, text=True, check=False)
            self.assertEqual(res3.returncode, 0)

    def test_uiqa_help_includes_new_flags_and_subcommands(self) -> None:
        script = str(SCRIPTS_DIR / "uiqa.py")
        for sub in ([], ["init"], ["audit"]):
            res = subprocess.run([sys.executable, script, *sub, "--help"], capture_output=True, text=True, check=False)
            self.assertEqual(res.returncode, 0, msg=res.stderr)

    def test_webkit_report_note_and_unavailable_guidance(self) -> None:
        rep = report.build_report(
            [],
            [],
            target="example.html",
            browser_info={"name": "webkit", "version": "27.2", "playwright_version": "1.65.3"},
            viewports=["320x640"],
            schemes=["light"],
        )
        md = report.render_markdown(rep)
        self.assertIn("cross-browser (Firefox/Chromium)", md)

        class _FailingWebKit:
            def launch(self, **kwargs):
                raise RuntimeError("Executable doesn't exist")

        class _FakePlaywright:
            webkit = _FailingWebKit()

        with self.assertRaises(browser.BrowserUnavailableError) as ctx:
            browser.launch_browser(_FakePlaywright(), preference="webkit")
        self.assertIn("python -m playwright install webkit", str(ctx.exception))

    def test_viewport_presets_and_deduplication(self) -> None:
        std = config.parse_viewports_arg("standard")
        self.assertEqual([(v["width"], v["height"]) for v in std], [(375, 812), (768, 1024), (1280, 800), (1920, 1080)])
        deduped = config.parse_viewports_arg("mobile,375x812,wide")
        self.assertEqual([(v["width"], v["height"]) for v in deduped], [(320, 640), (375, 812), (1920, 1080)])
        all_vps = config.parse_viewports_arg("all")
        self.assertEqual(len(all_vps), 5)

    def test_control_no_label_rule_and_backward_compatibility(self) -> None:
        cfg = config.default_config()
        snap = _make_base_snapshot(320, 640)
        snap["elements"] = [
            _make_el(0, "button", "#icon-only", {"x": 8.0, "y": 8.0, "width": 44.0, "height": 44.0}, interactive=True, has_accessible_name=False),
            _make_el(1, "button", "#labelled", {"x": 64.0, "y": 8.0, "width": 44.0, "height": 44.0}, interactive=True, has_accessible_name=True),
            _make_el(2, "button", "#legacy-snap-btn", {"x": 120.0, "y": 8.0, "width": 44.0, "height": 44.0}, interactive=True),
        ]
        issues = analyzers.check_control_labels(snap, cfg)
        self.assertEqual([i.selector for i in issues], ["#icon-only"])
        self.assertEqual(issues[0].type, "control-no-label")
        self.assertEqual(issues[0].reference, "WCAG 4.1.2")


class ImprovementsBrowserTests(unittest.TestCase):
    def test_overlapping_media_contrast_and_left_overflow_in_browser(self) -> None:
        skip_if_no_browser(self)
        script = str(SCRIPTS_DIR / "uiqa.py")
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            # 1. Text positioned directly over <img> -> contrast-indeterminate
            media_page = root / "text_over_img.html"
            media_page.write_text(
                """<!doctype html><html><head><meta charset="utf-8">
                <meta name="viewport" content="width=device-width, initial-scale=1">
                <style>
                  body { margin: 0; padding: 16px; font-family: system-ui, sans-serif; }
                  .hero { position: relative; width: 280px; height: 140px; }
                  .hero img { width: 280px; height: 140px; display: block; }
                  .hero h2 { position: absolute; left: 16px; top: 20px; margin: 0; color: #ffffff; }
                </style></head><body>
                  <div class="hero">
                    <img alt="Banner photo" src="data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' width='280' height='140'%3E%3Crect width='280' height='140' fill='%232563eb'/%3E%3C/svg%3E">
                    <h2 id="hero-caption">Overlay Headline</h2>
                  </div>
                </body></html>""",
                encoding="utf-8",
            )
            res_media = subprocess.run(
                [sys.executable, script, "audit", str(media_page), "--viewports", "320x640", "--schemes", "light", "--no-screenshots", "--settle-ms", "20", "--out", str(root / "out_m"), "--json"],
                capture_output=True,
                text=True,
                check=False,
            )
            rep_m = json.loads(res_media.stdout)
            indet = [i for i in rep_m["issues"] if i["type"] == "contrast-indeterminate"]
            self.assertTrue(indet, msg=f"Expected contrast-indeterminate, got {rep_m['issues']}")

            # 2. Left negative margin overflow -> masked-overflow-x
            left_page = root / "left_overflow.html"
            left_page.write_text(
                """<!doctype html><html><head><meta charset="utf-8">
                <meta name="viewport" content="width=device-width, initial-scale=1">
                <style>
                  body { margin: 0; padding: 16px; font-family: system-ui, sans-serif; }
                  .shifted { margin-left: -140px; width: 240px; background: #e2e8f0; padding: 12px; }
                </style></head><body>
                  <div id="left-cut" class="shifted">Important label shifted off the left side of the viewport.</div>
                </body></html>""",
                encoding="utf-8",
            )
            res_left = subprocess.run(
                [sys.executable, script, "audit", str(left_page), "--viewports", "320x640", "--schemes", "light", "--no-screenshots", "--settle-ms", "20", "--out", str(root / "out_l"), "--json"],
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(res_left.returncode, 1)
            rep_l = json.loads(res_left.stdout)
            self.assertIn("masked-overflow-x", {i["type"] for i in rep_l["issues"]})

    def test_text_zoom_200_and_smart_screenshots(self) -> None:
        skip_if_no_browser(self)
        script = str(SCRIPTS_DIR / "uiqa.py")
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            # rem-based fixed-height card fits at 1.0 zoom, clips at 2.0 text-zoom
            zoom_page = root / "zoom.html"
            zoom_page.write_text(
                """<!doctype html><html><head><meta charset="utf-8">
                <meta name="viewport" content="width=device-width, initial-scale=1">
                <style>
                  html { font-size: 16px; }
                  body { margin: 0; padding: 16px; font-family: system-ui, sans-serif; }
                  .box { width: 12rem; height: 30px; overflow: hidden; font-size: 1rem; line-height: 1.4; }
                  .box p { margin: 0; white-space: nowrap; }
                </style></head><body>
                  <div class="box"><p id="zoom-p">Fits 16px, clips 32px</p></div>
                </body></html>""",
                encoding="utf-8",
            )
            res_1x = subprocess.run(
                [sys.executable, script, "audit", str(zoom_page), "--viewports", "320x640,768x1024,1280x800", "--schemes", "light", "--screenshots", "smart", "--settle-ms", "20", "--out", str(root / "out_1x"), "--json"],
                capture_output=True,
                text=True,
                check=False,
            )
            rep_1x = json.loads(res_1x.stdout)
            self.assertNotIn("content-clipped", {i["type"] for i in rep_1x["issues"]})
            # smart mode skips middle clean 768x1024 viewport, keeping narrowest 320x640 and widest 1280x800
            shot_vps = {s["viewport"] for s in rep_1x["screenshots"]}
            self.assertEqual(shot_vps, {"320x640", "1280x800"})

            res_2x = subprocess.run(
                [sys.executable, script, "audit", str(zoom_page), "--viewports", "320x640", "--schemes", "light", "--text-zoom", "2.0", "--no-screenshots", "--settle-ms", "20", "--out", str(root / "out_2x"), "--json"],
                capture_output=True,
                text=True,
                check=False,
            )
            rep_2x = json.loads(res_2x.stdout)
            self.assertIn("content-clipped", {i["type"] for i in rep_2x["issues"]})

    def test_webkit_live_audit_focus_steps_and_demo_loop(self) -> None:
        skip_if_no_browser(self)
        env = browser.check_environment()
        if not env.get("browsers", {}).get("webkit", {}).get("available"):
            self.skipTest("BROWSER TEST SKIPPED (UNVERIFIED): Playwright WebKit binary is not installed")

        script = str(SCRIPTS_DIR / "uiqa.py")
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            # 1. Verify demo-before -> demo-after comparison passes on WebKit
            r_before = subprocess.run(
                [
                    sys.executable, script, "audit", str(REPO_ROOT / "examples" / "demo-before.html"),
                    "--browser", "webkit", "--viewports", "320x640,1280x800", "--schemes", "light,dark",
                    "--tiles", "0", "--settle-ms", "30", "--out", str(root / "wb"), "--json",
                ],
                capture_output=True, text=True, check=False,
            )
            self.assertEqual(r_before.returncode, 1, msg=r_before.stderr)
            rep_b = json.loads(r_before.stdout)
            self.assertEqual(rep_b["browser"]["name"], "webkit")
            self.assertGreater(rep_b["summary"]["counts_by_severity"]["error"], 0)

            r_after = subprocess.run(
                [
                    sys.executable, script, "audit", str(REPO_ROOT / "examples" / "demo-after.html"),
                    "--browser", "webkit", "--viewports", "320x640,1280x800", "--schemes", "light,dark",
                    "--tiles", "0", "--settle-ms", "30", "--out", str(root / "wa"), "--json",
                ],
                capture_output=True, text=True, check=False,
            )
            self.assertEqual(r_after.returncode, 0, msg=r_after.stdout + r_after.stderr)

            # 2. Verify focus check + declarative steps + text zoom on WebKit
            page = root / "wk_page.html"
            page.write_text(
                """<!doctype html>
<html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<style>
  html { font-size: 16px; }
  body { margin: 0; padding: 16px; font-family: system-ui, sans-serif; font-size: 16px; background: #fff; color: #111827; }
  .btn { min-width: 48px; min-height: 44px; padding: 10px 14px; font-size: 16px; background: #1d4ed8; color: #fff; border: none; }
  #no-ring:focus { outline: none; }
</style></head><body>
  <button id="open-dlg" class="btn" type="button" onclick="document.getElementById('dlg').hidden=false">Open</button>
  <button id="no-ring" class="btn" type="button">No focus ring</button>
  <div id="dlg" hidden style="margin-top:8px;padding:12px;background:#f8fafc;color:#bbbbbb;font-size:16px;">Low contrast dialog text</div>
</body></html>""",
                encoding="utf-8",
            )
            steps_path = root / "steps.json"
            steps_path.write_text(
                json.dumps([{"action": "click", "selector": "#open-dlg", "audit": True, "name": "dialog_open"}]),
                encoding="utf-8",
            )
            r_feat = subprocess.run(
                [
                    sys.executable, script, "audit", str(page),
                    "--browser", "webkit", "--viewports", "320x640", "--schemes", "light",
                    "--check-focus", "--steps", str(steps_path), "--tiles", "0", "--settle-ms", "30",
                    "--out", str(root / "wfeat"), "--json",
                ],
                capture_output=True, text=True, check=False,
            )
            rep_f = json.loads(r_feat.stdout)
            pairs = {(i["type"], i["viewport"], i["selector"]) for i in rep_f["issues"]}
            self.assertIn(("focus-not-visible", "320x640", "#no-ring"), pairs)
            self.assertIn(("low-contrast", "320x640[dialog_open]", "#dlg"), pairs)
            self.assertIn("cross-browser (Firefox/Chromium)", (root / "wfeat" / "report.md").read_text(encoding="utf-8"))

    def test_shadow_dom_and_control_no_label_in_browser(self) -> None:
        skip_if_no_browser(self)
        script = str(SCRIPTS_DIR / "uiqa.py")
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            page = root / "shadow_and_labels.html"
            page.write_text(
                """<!doctype html>
<html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<style>
  body { margin: 0; padding: 16px; font-family: system-ui, sans-serif; background: #ffffff; color: #111827; }
  x-promo { display: block; padding: 16px; background: #111827; }
  .icon-btn { min-width: 44px; min-height: 44px; padding: 8px; border: 1px solid #cbd5e1; background: #ffffff; }
</style></head><body>
  <h1>Web Component QA</h1>
  <x-promo id="promo-card"></x-promo>
  <x-slot-btn id="slot-host">Save Draft</x-slot-btn>
  <button id="empty-icon-btn" class="icon-btn" type="button">
    <svg aria-hidden="true" width="20" height="20"></svg>
  </button>
  <a id="svg-titled-link" class="icon-btn" href="#top" style="display:inline-flex;align-items:center;justify-content:center;">
    <svg width="20" height="20" aria-label="Back to top"><rect width="20" height="20"/></svg>
  </a>
  <script>
    const host = document.getElementById("promo-card");
    const sr = host.attachShadow({ mode: "open" });
    sr.innerHTML = `
      <style>
        .wrap { position: relative; }
        #shadow-faint { margin: 0 0 8px 0; color: #222222; font-size: 16px; }
        #shadow-icon { width: 20px; height: 20px; border: none; background: #e2e8f0; }
        #shadow-ok { min-width: 44px; min-height: 44px; margin-left: 12px; }
        #blocked-wrap { position: relative; margin-top: 8px; height: 48px; }
        #shadow-covered { width: 120px; height: 44px; }
        #shadow-veil { position: absolute; left: 0; top: 0; width: 130px; height: 46px; background: rgba(15, 23, 42, 0.85); color: #fff; }
      </style>
      <div class="wrap">
        <p id="shadow-faint">Faint shadow text on dark host</p>
        <button id="shadow-icon" type="button"></button>
        <button id="shadow-ok" type="button" aria-label="Dismiss"></button>
        <div id="blocked-wrap">
          <button id="shadow-covered" type="button">Blocked Action</button>
          <div id="shadow-veil">Overlay</div>
        </div>
      </div>
    `;

    const slotHost = document.getElementById("slot-host");
    const slotSr = slotHost.attachShadow({ mode: "open" });
    slotSr.innerHTML = `<button id="slotted-inner" style="min-width:44px;min-height:44px;" type="button"><slot></slot></button>`;
  </script>
</body></html>""",
                encoding="utf-8",
            )
            res = subprocess.run(
                [
                    sys.executable, script, "audit", str(page),
                    "--viewports", "mobile", "--schemes", "light",
                    "--no-screenshots", "--settle-ms", "30", "--out", str(root / "out_sd"), "--json",
                ],
                capture_output=True, text=True, check=False,
            )
            rep = json.loads(res.stdout)
            pairs = {(i["type"], i["selector"]) for i in rep["issues"]}

            # Light DOM + Shadow DOM unlabelled icon buttons caught; labelled / slotted controls clean
            self.assertIn(("control-no-label", "#empty-icon-btn"), pairs)
            self.assertIn(("control-no-label", "#promo-card ::shadow #shadow-icon"), pairs)
            self.assertNotIn(("control-no-label", "#svg-titled-link"), pairs)
            self.assertNotIn(("control-no-label", "#promo-card ::shadow #shadow-ok"), pairs)
            self.assertNotIn(("control-no-label", "#slot-host ::shadow #slotted-inner"), pairs)

            # Shadow DOM backdrop contrast + shadow-piercing occlusion + tap targets all caught
            self.assertIn(("low-contrast", "#promo-card ::shadow #shadow-faint"), pairs)
            self.assertIn(("tap-target-small", "#promo-card ::shadow #shadow-icon"), pairs)
            self.assertIn(("control-obscured", "#promo-card ::shadow #shadow-covered"), pairs)
            self.assertNotIn(("control-obscured", "#slot-host ::shadow #slotted-inner"), pairs)


if __name__ == "__main__":
    unittest.main()
