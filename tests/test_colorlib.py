"""Tests for colorlib.py covering V1 (unit), V2 (500-pair cross-check), V3 (properties), and V4 (known answers)."""

from __future__ import annotations

import decimal
import fractions
import json
import math
import random
import subprocess
import sys
import unittest
from pathlib import Path

from tests.helpers import SCRIPTS_DIR

import colorlib  # noqa: E402


def _independent_wcag_ratio(
    fg: tuple[int, int, int, float],
    bg: tuple[int, int, int, float],
) -> float:
    """Completely independent high-precision Fraction + Decimal WCAG contrast calculation."""
    ctx = decimal.Context(prec=50)
    with decimal.localcontext(ctx):
        # Composite bg over white canvas via exact rational arithmetic.
        ba = fractions.Fraction(str(bg[3]))
        bg_opaque = [
            fractions.Fraction(bg[i]) * ba + fractions.Fraction(255) * (1 - ba)
            for i in range(3)
        ]
        # Composite fg over composited bg.
        fa = fractions.Fraction(str(fg[3]))
        fg_opaque = [
            fractions.Fraction(fg[i]) * fa + bg_opaque[i] * (1 - fa)
            for i in range(3)
        ]

        def lum(rgb_frac: list[fractions.Fraction]) -> decimal.Decimal:
            weights = (
                decimal.Decimal("0.2126"),
                decimal.Decimal("0.7152"),
                decimal.Decimal("0.0722"),
            )
            total = decimal.Decimal(0)
            t = decimal.Decimal("0.04045")
            k12 = decimal.Decimal("12.92")
            a055 = decimal.Decimal("0.055")
            d1055 = decimal.Decimal("1.055")
            exp24 = decimal.Decimal("2.4")
            for idx, frac in enumerate(rgb_frac):
                s = decimal.Decimal(frac.numerator) / (decimal.Decimal(frac.denominator) * decimal.Decimal(255))
                if s <= t:
                    lin = s / k12
                else:
                    lin = ((s + a055) / d1055) ** exp24
                total += weights[idx] * lin
            return total

        l1 = lum(fg_opaque)
        l2 = lum(bg_opaque)
        hi = max(l1, l2)
        lo = min(l1, l2)
        return float((hi + decimal.Decimal("0.05")) / (lo + decimal.Decimal("0.05")))


class ColorLibUnitTests(unittest.TestCase):
    """V1: Unit coverage for every public function in colorlib.py."""

    def test_parse_css_color_formats(self) -> None:
        self.assertEqual(colorlib.parse_css_color("black"), (0, 0, 0, 1.0))
        self.assertEqual(colorlib.parse_css_color("WHITE"), (255, 255, 255, 1.0))
        self.assertEqual(colorlib.parse_css_color("transparent"), (0, 0, 0, 0.0))
        self.assertEqual(colorlib.parse_css_color("#0f8"), (0, 255, 136, 1.0))
        r, g, b, a = colorlib.parse_css_color("#00ff0080")
        self.assertEqual((r, g, b), (0, 255, 0))
        self.assertAlmostEqual(a, 128 / 255.0, places=5)
        r4, g4, b4, a4 = colorlib.parse_css_color("#f008")
        self.assertEqual((r4, g4, b4), (255, 0, 0))
        self.assertAlmostEqual(a4, 0x88 / 255.0, places=5)
        self.assertEqual(colorlib.parse_css_color("rgb(10, 20, 30)"), (10, 20, 30, 1.0))
        self.assertEqual(colorlib.parse_css_color("rgba(10, 20, 30, 0.25)"), (10, 20, 30, 0.25))
        self.assertEqual(colorlib.parse_css_color("rgb(100% 0% 50% / 50%)"), (255, 0, 128, 0.5))
        self.assertEqual(colorlib.parse_css_color("rgb(12 34 56)"), (12, 34, 56, 1.0))

    def test_parse_css_color_invalid_raises(self) -> None:
        for bad in ("", "red", "hsl(0, 100%, 50%)", "#12", "#12345", "#gggggg", "rgb(1, 2)", "rgb(1 2 / )", "rgb(1, 2, 3 / 0.5)"):
            with self.assertRaises(colorlib.ColorError, msg=f"Should reject {bad!r}"):
                colorlib.parse_css_color(bad)

    def test_rgb_to_hex(self) -> None:
        self.assertEqual(colorlib.rgb_to_hex((0, 0, 0)), "#000000")
        self.assertEqual(colorlib.rgb_to_hex((255, 127.6, 0)), "#ff8000")

    def test_cli_help_and_run(self) -> None:
        script = str(SCRIPTS_DIR / "colorlib.py")
        help_res = subprocess.run([sys.executable, script, "--help"], capture_output=True, text=True, check=False)
        self.assertEqual(help_res.returncode, 0)
        self.assertIn("Examples:", help_res.stdout)

        pass_res = subprocess.run(
            [sys.executable, script, "--fg", "#000000", "--bg", "#ffffff", "--json"],
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertEqual(pass_res.returncode, 0)
        data = json.loads(pass_res.stdout)
        self.assertEqual(data["status"], "PASS")
        self.assertAlmostEqual(data["ratio"], 21.0, places=2)

        fail_res = subprocess.run(
            [sys.executable, script, "--fg", "#888888", "--bg", "#ffffff"],
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertEqual(fail_res.returncode, 1)
        self.assertIn("STATUS: FAIL", fail_res.stdout)


class ColorLibKnownAnswerTests(unittest.TestCase):
    """V4: Known-answer WCAG contrast and large-text threshold tests."""

    def test_known_contrast_ratios(self) -> None:
        white = (255, 255, 255)
        black = (0, 0, 0)
        self.assertAlmostEqual(colorlib.contrast_ratio(black, white), 21.0, places=2)
        self.assertAlmostEqual(colorlib.contrast_ratio(white, white), 1.0, places=4)
        self.assertAlmostEqual(colorlib.contrast_ratio((123, 45, 67), (123, 45, 67)), 1.0, places=4)

        r_767676 = colorlib.contrast_ratio(colorlib.parse_css_color("#767676")[:3], white)
        self.assertAlmostEqual(r_767676, 4.54, places=2)
        self.assertGreaterEqual(r_767676, 4.5)

        r_777777 = colorlib.contrast_ratio(colorlib.parse_css_color("#777777")[:3], white)
        self.assertAlmostEqual(r_777777, 4.48, places=2)
        self.assertLess(r_777777, 4.5)

        r_808080 = colorlib.contrast_ratio(colorlib.parse_css_color("#808080")[:3], white)
        self.assertAlmostEqual(r_808080, 3.95, places=2)

        r_red = colorlib.contrast_ratio(colorlib.parse_css_color("#ff0000")[:3], white)
        self.assertAlmostEqual(round(r_red, 2), 4.00, places=2)

    def test_large_text_boundaries(self) -> None:
        self.assertFalse(colorlib.is_large_text(23.9, 400))
        self.assertTrue(colorlib.is_large_text(24.0, 400))
        self.assertFalse(colorlib.is_large_text(18.6, 700))
        self.assertTrue(colorlib.is_large_text(18.7, 700))
        self.assertTrue(colorlib.is_large_text(18.66, 700))
        self.assertFalse(colorlib.is_large_text(18.66, 699))
        self.assertTrue(colorlib.is_large_text(19.0, "bold"))
        self.assertFalse(colorlib.is_large_text(19.0, "normal"))


class ColorLibPropertyAndCrossCheckTests(unittest.TestCase):
    """V2 (500-pair independent cross-check) and V3 (property tests)."""

    def test_500_random_pairs_independent_crosscheck(self) -> None:
        rng = random.Random(20261206)
        for idx in range(500):
            fg_alpha = 1.0 if idx % 3 == 0 else round(rng.uniform(0.05, 0.99), 3)
            bg_alpha = 1.0 if idx % 4 == 0 else round(rng.uniform(0.1, 0.99), 3)
            fg = (rng.randint(0, 255), rng.randint(0, 255), rng.randint(0, 255), fg_alpha)
            bg = (rng.randint(0, 255), rng.randint(0, 255), rng.randint(0, 255), bg_alpha)

            bg_comp = colorlib.composite(bg, (255, 255, 255))
            fg_comp = colorlib.composite(fg, bg_comp)
            got = colorlib.contrast_ratio(fg_comp, bg_comp)
            expected = _independent_wcag_ratio(fg, bg)
            self.assertAlmostEqual(
                got,
                expected,
                delta=0.01,
                msg=f"Mismatch on pair {idx}: fg={fg}, bg={bg}, got={got}, expected={expected}",
            )

    def test_compositing_alpha_zero_and_one_exact(self) -> None:
        rng = random.Random(99)
        for _ in range(100):
            fg_rgb = (rng.randint(0, 255), rng.randint(0, 255), rng.randint(0, 255))
            bg_rgb = (rng.randint(0, 255), rng.randint(0, 255), rng.randint(0, 255))
            self.assertEqual(colorlib.composite((*fg_rgb, 0.0), bg_rgb), bg_rgb)
            self.assertEqual(colorlib.composite((*fg_rgb, 1.0), bg_rgb), fg_rgb)

        # composite_layers stops at first opaque layer and ignores anything below it
        layers = [
            (255, 0, 0, 0.5),
            (0, 0, 255, 1.0),
            (0, 255, 0, 1.0),  # completely occluded
        ]
        self.assertEqual(colorlib.composite_layers(layers), (127.5, 0.0, 127.5))
        # Empty layers fall back to base white canvas
        self.assertEqual(colorlib.composite_layers([]), (255.0, 255.0, 255.0))

    def test_suggest_foreground_properties(self) -> None:
        rng = random.Random(4242)
        for target in (3.0, 4.5):
            for _ in range(150):
                fg = (rng.randint(0, 255), rng.randint(0, 255), rng.randint(0, 255), round(rng.uniform(0.2, 1.0), 2))
                bg = (rng.randint(0, 255), rng.randint(0, 255), rng.randint(0, 255))
                suggested_hex, reported_ratio = colorlib.suggest_foreground(fg, bg, target)
                parsed = colorlib.parse_css_color(suggested_hex)[:3]
                recomputed = colorlib.contrast_ratio(parsed, bg)
                self.assertGreaterEqual(recomputed, target)
                self.assertAlmostEqual(reported_ratio, recomputed, places=6)

        # Near-minimality check: #888888 on white should land right near #767676 (within 2 RGB units)
        hex_out, ratio_out = colorlib.suggest_foreground((136, 136, 136), (255, 255, 255), 4.5)
        self.assertGreaterEqual(ratio_out, 4.5)
        r, g, b, _ = colorlib.parse_css_color(hex_out)
        self.assertGreaterEqual(r, 0x74)
        self.assertLessEqual(r, 0x76)


if __name__ == "__main__":
    unittest.main()
