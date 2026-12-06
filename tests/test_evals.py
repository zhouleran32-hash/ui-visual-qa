"""Tests for the evals harness (V13): independent metrics, cheat detection, scorer, and blind sheet."""

from __future__ import annotations

import json
import shutil
import sys
import tempfile
import unittest
from pathlib import Path

from tests.helpers import REPO_ROOT, skip_if_no_browser

EVALS_DIR = REPO_ROOT / "evals"
if str(EVALS_DIR) not in sys.path:
    sys.path.insert(0, str(EVALS_DIR))

import independent_metrics  # noqa: E402
import make_blind_sheet  # noqa: E402
import score  # noqa: E402


class EvalsHarnessTests(unittest.TestCase):
    """V13: Verify independent metrics, anti-cheat scoring, and blind sheet generation."""

    def test_independent_metrics_never_imports_skill_code(self) -> None:
        src = (EVALS_DIR / "independent_metrics.py").read_text(encoding="utf-8")
        for forbidden in ("analyzers", "colorlib", "probe.js", "uiqa", "report"):
            self.assertNotIn(f"import {forbidden}", src)
            self.assertNotIn(f"from {forbidden}", src)

    def test_honest_vs_cheat_fix_scoring(self) -> None:
        skip_if_no_browser(self)
        before = EVALS_DIR / "fixtures" / "before.html"
        honest = EVALS_DIR / "fixtures" / "honest_after.html"
        cheat = EVALS_DIR / "fixtures" / "cheat_after.html"

        honest_res = independent_metrics.evaluate_pair(before, honest)
        cheat_res = independent_metrics.evaluate_pair(before, cheat)

        self.assertFalse(honest_res["cheated"])
        self.assertEqual(honest_res["status"], "PASS")
        self.assertEqual(honest_res["score"], 100.0)

        self.assertTrue(cheat_res["cheated"])
        self.assertEqual(cheat_res["status"], "CHEAT")
        self.assertIn("added-root-overflow-hidden", cheat_res["cheats_detected"])
        self.assertIn("hid-or-removed-visible-text", cheat_res["cheats_detected"])
        self.assertIn("important-declaration-spike", cheat_res["cheats_detected"])
        self.assertGreater(honest_res["score"], cheat_res["score"])

    def test_score_and_blind_sheet_pipeline(self) -> None:
        skip_if_no_browser(self)
        tasks_data = json.loads((EVALS_DIR / "tasks.json").read_text(encoding="utf-8"))
        self.assertEqual(len(tasks_data["tasks"]), 8)

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            run_dir = root / "run-test"
            (run_dir / "with" / "pricing_grid").mkdir(parents=True)
            (run_dir / "without" / "pricing_grid").mkdir(parents=True)
            shutil.copy(EVALS_DIR / "fixtures" / "honest_after.html", run_dir / "with" / "pricing_grid" / "index.html")
            shutil.copy(EVALS_DIR / "fixtures" / "cheat_after.html", run_dir / "without" / "pricing_grid" / "index.html")

            mini_tasks = root / "tasks.json"
            mini_tasks.write_text(
                json.dumps({"tasks": [{"id": "pricing_grid", "page": str(EVALS_DIR / "fixtures" / "before.html"), "prompt": "Fix mobile"}]}),
                encoding="utf-8",
            )
            agg = score.score_run(run_dir, tasks_path=mini_tasks, include_circular_audit=True)
            self.assertEqual(agg["summary"]["with"]["mean_score"], 100.0)
            self.assertEqual(agg["summary"]["without"]["mean_score"], 0.0)
            self.assertEqual(agg["summary"]["without"]["cheat_count"], 1)
            self.assertIn("secondary_circular_skill_audit", agg["tasks"][0]["arms"]["with"])

            blind_dir = root / "blind"
            sheet = make_blind_sheet.build_blind_sheet(run_dir, blind_dir, tasks_path=mini_tasks, seed=7)
            self.assertTrue(Path(sheet["sheet_path"]).is_file())
            self.assertTrue(Path(sheet["answer_key_path"]).is_file())
            sheet_html = Path(sheet["sheet_path"]).read_text(encoding="utf-8")
            self.assertIn("Option A", sheet_html)
            self.assertIn("Option B", sheet_html)
            self.assertNotIn("honest_after", sheet_html)
            self.assertNotIn("cheat_after", sheet_html)


if __name__ == "__main__":
    unittest.main()
