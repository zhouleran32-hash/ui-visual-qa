"""Smoke tests for probe.js and browser.py (M2)."""

from __future__ import annotations

import json
import subprocess
import sys
import unittest

from tests.helpers import PAGES_DIR, SCRIPTS_DIR, skip_if_no_browser

import browser  # noqa: E402
import config  # noqa: E402


class BrowserSmokeTests(unittest.TestCase):
    def test_browser_cli_help(self) -> None:
        script = str(SCRIPTS_DIR / "browser.py")
        res = subprocess.run([sys.executable, script, "--help"], capture_output=True, text=True, check=False)
        self.assertEqual(res.returncode, 0)
        self.assertIn("Examples:", res.stdout)

    def test_probe_collects_snapshots_on_first_five_fixtures(self) -> None:
        skip_if_no_browser(self)
        cfg = config.default_config()
        cfg["viewports"] = [{"name": "mobile", "width": 320, "height": 640}]
        cfg["schemes"] = ["light", "dark"]

        expected_pages = [
            "overflow_table.html",
            "masked_overflow.html",
            "low_contrast.html",
            "tiny_targets.html",
            "good_responsive.html",
        ]
        for fname in expected_pages:
            url, _ = browser.validate_target_url(str(PAGES_DIR / fname))
            res = browser.audit_url_in_browser(url, cfg, settle_ms=50)
            self.assertEqual(res["browser_launches"], 1)
            self.assertEqual(len(res["runs"]), 2)
            for run in res["runs"]:
                self.assertIsNone(run["error"], msg=f"Run failed on {fname}: {run['error']}")
                snap = run["snapshot"]
                self.assertEqual(snap["schema_version"], 1)
                self.assertGreater(len(snap["elements"]), 3)
                self.assertIn("document", snap)
                self.assertIn("coverage_grid", snap)

        # Spot-check overflow_table vs masked_overflow DOM properties captured by probe.js.
        ov_url, _ = browser.validate_target_url(str(PAGES_DIR / "overflow_table.html"))
        ov_res = browser.audit_url_in_browser(ov_url, cfg, settle_ms=50)
        ov_snap = ov_res["runs"][0]["snapshot"]
        self.assertGreater(ov_snap["document"]["scroll_width"], ov_snap["document"]["client_width"] + 1)

        mk_url, _ = browser.validate_target_url(str(PAGES_DIR / "masked_overflow.html"))
        mk_res = browser.audit_url_in_browser(mk_url, cfg, settle_ms=50)
        mk_snap = mk_res["runs"][0]["snapshot"]
        self.assertEqual(mk_snap["document"]["html_overflow_x"], "hidden")
        banner = [e for e in mk_snap["elements"] if e["id_attr"] == "masked-banner"][0]
        self.assertGreater(banner["rect"]["x"] + banner["rect"]["width"], mk_snap["document"]["client_width"] + 1)


if __name__ == "__main__":
    unittest.main()
