"""Tests for serve.py and uiqa.py CLI (M5: serve, audit, annotations, compare, steps, focus, selftest)."""

from __future__ import annotations

import json
import subprocess
import sys
import tempfile
import unittest
import urllib.request
from pathlib import Path

from tests.helpers import PAGES_DIR, SCRIPTS_DIR, skip_if_no_browser

import serve  # noqa: E402
import uiqa  # noqa: E402


class ServeTests(unittest.TestCase):
    def test_serve_directory_serves_127_0_0_1_and_stops_cleanly(self) -> None:
        opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "index.html").write_text("<h1>Hello Local Serve</h1>", encoding="utf-8")
            with serve.serve_directory(root, port=0, quiet=True) as url:
                self.assertTrue(url.startswith("http://127.0.0.1:"))
                with opener.open(url + "/index.html", timeout=5) as resp:
                    self.assertEqual(resp.status, 200)
                    body = resp.read().decode("utf-8")
                    self.assertIn("Hello Local Serve", body)
            # After context exit, server socket must be closed.
            with self.assertRaises(Exception):
                opener.open(url + "/index.html", timeout=1)

    def test_serve_cli_help_and_missing_dir(self) -> None:
        script = str(SCRIPTS_DIR / "serve.py")
        help_res = subprocess.run([sys.executable, script, "--help"], capture_output=True, text=True, check=False)
        self.assertEqual(help_res.returncode, 0)
        self.assertIn("Examples:", help_res.stdout)

        bad_res = subprocess.run([sys.executable, script, "/nonexistent_dir_xyz"], capture_output=True, text=True, check=False)
        self.assertEqual(bad_res.returncode, 2)


class UiqaCliOfflineTests(unittest.TestCase):
    def test_uiqa_help_and_steps_validation(self) -> None:
        script = str(SCRIPTS_DIR / "uiqa.py")
        for sub in ([], ["env"], ["audit"], ["compare"], ["serve"], ["selftest"]):
            res = subprocess.run([sys.executable, script, *sub, "--help"], capture_output=True, text=True, check=False)
            self.assertEqual(res.returncode, 0, msg=f"--help failed for {sub}: {res.stderr}")

        with tempfile.TemporaryDirectory() as tmp:
            bad_steps = Path(tmp) / "bad_steps.json"
            bad_steps.write_text(json.dumps([{"action": "eval_js", "code": "alert(1)"}]), encoding="utf-8")
            with self.assertRaises(uiqa.StepsError):
                uiqa.load_and_validate_steps(bad_steps)

            too_many = Path(tmp) / "many_steps.json"
            too_many.write_text(json.dumps([{"action": "wait_ms", "ms": 10}] * 51), encoding="utf-8")
            with self.assertRaises(uiqa.StepsError):
                uiqa.load_and_validate_steps(too_many)

            ext_steps = Path(tmp) / "ext_steps.json"
            ext_steps.write_text(json.dumps([{"action": "goto", "url": "https://example.com"}]), encoding="utf-8")
            with self.assertRaises(uiqa.StepsError):
                uiqa.load_and_validate_steps(ext_steps)


class UiqaBrowserIntegrationTests(unittest.TestCase):
    def test_env_and_selftest_subcommands(self) -> None:
        skip_if_no_browser(self)
        script = str(SCRIPTS_DIR / "uiqa.py")

        env_res = subprocess.run([sys.executable, script, "env", "--json"], capture_output=True, text=True, check=False)
        self.assertEqual(env_res.returncode, 0)
        env_data = json.loads(env_res.stdout)
        self.assertEqual(env_data["status"], "PASS")

        self_res = subprocess.run([sys.executable, script, "selftest", "--json"], capture_output=True, text=True, check=False)
        self.assertEqual(self_res.returncode, 0, msg=self_res.stdout + self_res.stderr)
        self_data = json.loads(self_res.stdout)
        self.assertEqual(self_data["status"], "PASS")
        self.assertEqual(self_data["clean_errors_or_warnings"], 0)

    def test_audit_dir_annotations_tiles_and_compare(self) -> None:
        skip_if_no_browser(self)
        script = str(SCRIPTS_DIR / "uiqa.py")
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            site_dir = root / "site"
            site_dir.mkdir()
            # Tall page with 2 defects so tiles and annotated fold screenshots are generated.
            (site_dir / "index.html").write_text(
                """<!doctype html><html><head><meta charset="utf-8">
                <meta name="viewport" content="width=device-width, initial-scale=1">
                <style>
                  body { margin: 0; padding: 16px; font-family: system-ui, sans-serif; background: #fff; color: #111; }
                  .wide { width: 520px; height: 40px; background: #e2e8f0; }
                  .faint { color: #bbbbbb; background: #fff; font-size: 16px; }
                  .tall { height: 900px; }
                </style></head><body>
                  <div class="wide">Too wide</div>
                  <p class="faint">Too faint</p>
                  <div class="tall">Content height</div>
                </body></html>""",
                encoding="utf-8",
            )
            out_before = root / "out_before"
            res_before = subprocess.run(
                [
                    sys.executable,
                    script,
                    "audit",
                    str(site_dir),
                    "--viewports",
                    "320x640,1280x800",
                    "--schemes",
                    "light",
                    "--tiles",
                    "2",
                    "--settle-ms",
                    "20",
                    "--out",
                    str(out_before),
                ],
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(res_before.returncode, 1)
            self.assertIn("STATUS: FAIL", res_before.stdout)
            self.assertTrue((out_before / "report.json").is_file())
            self.assertTrue((out_before / "report.md").is_file())
            md_lines = (out_before / "report.md").read_text(encoding="utf-8").splitlines()
            self.assertLessEqual(len(md_lines), 200)
            rep_json = json.loads((out_before / "report.json").read_text(encoding="utf-8"))
            self.assertEqual(rep_json["browser_launches"], 1)
            shots = list((out_before / "screenshots").glob("*.png"))
            self.assertTrue(any("_fold.png" in s.name for s in shots))
            self.assertTrue(any("_tile1.png" in s.name for s in shots))

            # Fix the page and re-audit + compare.
            (site_dir / "index.html").write_text(
                """<!doctype html><html><head><meta charset="utf-8">
                <meta name="viewport" content="width=device-width, initial-scale=1">
                <style>
                  body { margin: 0; padding: 16px; font-family: system-ui, sans-serif; background: #fff; color: #111827; line-height: 1.5; }
                  .wide { max-width: 100%; padding: 12px 16px; background: #e2e8f0; }
                </style></head><body>
                  <div class="wide">Responsive block</div>
                  <p>Readable high-contrast text.</p>
                </body></html>""",
                encoding="utf-8",
            )
            out_after = root / "out_after"
            res_after = subprocess.run(
                [
                    sys.executable,
                    script,
                    "audit",
                    str(site_dir),
                    "--viewports",
                    "320x640,1280x800",
                    "--schemes",
                    "light",
                    "--no-screenshots",
                    "--settle-ms",
                    "20",
                    "--out",
                    str(out_after),
                ],
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(res_after.returncode, 0, msg=res_after.stdout)

            cmp_res = subprocess.run(
                [
                    sys.executable,
                    script,
                    "compare",
                    str(out_before / "report.json"),
                    str(out_after / "report.json"),
                    "--json",
                ],
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(cmp_res.returncode, 0)
            cmp_data = json.loads(cmp_res.stdout)
            self.assertTrue(cmp_data["passed"])
            self.assertGreaterEqual(len(cmp_data["resolved"]), 2)

    def test_steps_flow_and_focus_check(self) -> None:
        skip_if_no_browser(self)
        script = str(SCRIPTS_DIR / "uiqa.py")
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            page_file = root / "interactive.html"
            page_file.write_text(
                """<!doctype html><html><head><meta charset="utf-8">
                <meta name="viewport" content="width=device-width, initial-scale=1">
                <style>
                  body { margin: 0; padding: 20px; font-family: system-ui, sans-serif; background: #fff; color: #111; }
                  #open-modal { min-height: 44px; padding: 10px 16px; outline: none; }
                  #modal { display: none; margin-top: 12px; color: #cccccc; background: #fff; font-size: 16px; }
                  #modal.open { display: block; }
                </style></head><body>
                  <button id="open-modal" type="button" onclick="document.getElementById('modal').classList.add('open')">Open</button>
                  <div id="modal">Low contrast inside opened modal</div>
                </body></html>""",
                encoding="utf-8",
            )
            steps_file = root / "steps.json"
            steps_file.write_text(
                json.dumps([
                    {"action": "click", "selector": "#open-modal", "name": "modal-open", "audit": True},
                ]),
                encoding="utf-8",
            )
            out_dir = root / "out"
            res = subprocess.run(
                [
                    sys.executable,
                    script,
                    "audit",
                    str(page_file),
                    "--viewports",
                    "375x812",
                    "--schemes",
                    "light",
                    "--steps",
                    str(steps_file),
                    "--check-focus",
                    "--no-screenshots",
                    "--settle-ms",
                    "20",
                    "--out",
                    str(out_dir),
                    "--json",
                ],
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(res.returncode, 1)
            rep = json.loads(res.stdout)
            found_types = {i["type"] for i in rep["issues"]}
            self.assertIn("focus-not-visible", found_types)
            self.assertIn("low-contrast", found_types)
            self.assertTrue(rep["coverage"]["focus_checked"])
            self.assertEqual(rep["coverage"]["steps_executed"], 1)


if __name__ == "__main__":
    unittest.main()
