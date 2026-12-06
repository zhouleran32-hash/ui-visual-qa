"""Tests for config.py (V1)."""

from __future__ import annotations

import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from tests.helpers import SCRIPTS_DIR

import config  # noqa: E402


class ConfigTests(unittest.TestCase):
    def test_defaults_valid(self) -> None:
        cfg = config.default_config()
        self.assertEqual(len(cfg["viewports"]), 5)
        self.assertEqual(cfg["schemes"], ["light", "dark"])
        self.assertIn("contrast_normal_min", cfg["thresholds"])
        self.assertEqual(cfg["rules"]["page-overflow-x"]["severity"], "error")

    def test_unknown_keys_rejected(self) -> None:
        with self.assertRaises(config.ConfigError):
            config.validate_and_merge_config({"unknown_key": 1})
        with self.assertRaises(config.ConfigError):
            config.validate_and_merge_config({"thresholds": {"made_up": 5}})
        with self.assertRaises(config.ConfigError):
            config.validate_and_merge_config({"viewports": [{"width": 320, "height": 640, "extra": 1}]})

    def test_ignore_requires_reason_at_least_15_chars(self) -> None:
        with self.assertRaises(config.ConfigError):
            config.validate_and_merge_config(
                {"ignore": [{"type": "low-contrast", "selector": ".badge", "reason": "too short"}]}
            )
        valid = config.validate_and_merge_config(
            {
                "ignore": [
                    {
                        "type": "low-contrast",
                        "selector": ".badge",
                        "reason": "Disabled status pill intentionally muted",
                    }
                ]
            }
        )
        self.assertEqual(len(valid["ignore"]), 1)

        suppressed_disabled = config.validate_and_merge_config(
            {
                "ignore": [
                    {
                        "type": "low-contrast",
                        "selector": ".badge",
                        "reason": "Disabled status pill intentionally muted",
                    }
                ]
            },
            no_suppress=True,
        )
        self.assertEqual(suppressed_disabled["ignore"], [])
        self.assertTrue(suppressed_disabled["no_suppress"])

    def test_inline_ignore_parser(self) -> None:
        ok = config.parse_inline_ignore("text-overlap, content-clipped: Decorative watermark behind hero")
        self.assertTrue(ok["valid"])
        self.assertEqual(ok["types"], ["text-overlap", "content-clipped"])

        no_reason = config.parse_inline_ignore("low-contrast")
        self.assertFalse(no_reason["valid"])
        short_reason = config.parse_inline_ignore("low-contrast: short")
        self.assertFalse(short_reason["valid"])
        unknown_type = config.parse_inline_ignore("fake-check: Valid long reason string here")
        self.assertFalse(unknown_type["valid"])

    def test_autoload_and_explicit_config_file(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            cfg_file = tmp_path / "uiqa.config.json"
            cfg_file.write_text(
                json.dumps({"schemes": ["dark"], "thresholds": {"font_warning_px": 13}}),
                encoding="utf-8",
            )
            loaded = config.load_config(cwd=tmp_path)
            self.assertEqual(loaded["schemes"], ["dark"])
            self.assertEqual(loaded["thresholds"]["font_warning_px"], 13.0)

            with self.assertRaises(config.ConfigError):
                config.load_config(config_path=tmp_path / "missing.json")

    def test_viewport_and_scheme_cli_parsers(self) -> None:
        vps = config.parse_viewports_arg("320x640, 1440x900")
        self.assertEqual([(v["width"], v["height"]) for v in vps], [(320, 640), (1440, 900)])
        self.assertEqual(config.parse_schemes_arg("dark,light,dark"), ["dark", "light"])
        with self.assertRaises(config.ConfigError):
            config.parse_schemes_arg("sepia")
        with self.assertRaises(config.ConfigError):
            config.parse_viewports_arg("bad")

    def test_cli_help_and_exit_codes(self) -> None:
        script = str(SCRIPTS_DIR / "config.py")
        help_res = subprocess.run([sys.executable, script, "--help"], capture_output=True, text=True, check=False)
        self.assertEqual(help_res.returncode, 0)
        self.assertIn("Examples:", help_res.stdout)

        bad_res = subprocess.run(
            [sys.executable, script, "--config", "/nonexistent/uiqa.config.json"],
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertEqual(bad_res.returncode, 2)


if __name__ == "__main__":
    unittest.main()
