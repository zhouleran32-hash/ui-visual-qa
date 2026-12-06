"""Tests for V9 (skill validator + no-playwright imports) and V10 (CLI --help, exit codes, doc commands)."""

from __future__ import annotations

import ast
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from tests.helpers import REPO_ROOT, SCRIPTS_DIR, SKILL_DIR, skip_if_no_browser

sys.path.insert(0, str(REPO_ROOT / "tools"))
import validate_skill  # noqa: E402


class ValidatorAndArchitectureTests(unittest.TestCase):
    """V9: Skill validation and strict no-playwright boundary enforcement."""

    def test_validate_skill_passes(self) -> None:
        errs = validate_skill.validate_skill_dir(SKILL_DIR, check_help=True)
        self.assertEqual(errs, [], msg=f"Skill validation errors: {errs}")

        res = subprocess.run(
            [sys.executable, str(REPO_ROOT / "tools" / "validate_skill.py"), str(SKILL_DIR)],
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertEqual(res.returncode, 0, msg=res.stdout + res.stderr)
        self.assertIn("STATUS: PASS", res.stdout)

    def test_pure_python_modules_never_import_playwright(self) -> None:
        pure_modules = ("analyzers.py", "colorlib.py", "report.py", "config.py")
        for mod_name in pure_modules:
            source = (SCRIPTS_DIR / mod_name).read_text(encoding="utf-8")
            tree = ast.parse(source, filename=mod_name)
            for node in ast.walk(tree):
                if isinstance(node, ast.Import):
                    for alias in node.names:
                        self.assertFalse(
                            alias.name.startswith("playwright"),
                            msg=f"{mod_name} must not import playwright (found import {alias.name})",
                        )
                elif isinstance(node, ast.ImportFrom):
                    mod = node.module or ""
                    self.assertFalse(
                        mod.startswith("playwright"),
                        msg=f"{mod_name} must not import from playwright (found from {mod})",
                    )

        # Runtime isolation check: block playwright import completely and import pure modules.
        blocker = (
            "import sys; sys.modules['playwright'] = None; "
            "sys.path.insert(0, 'skills/ui-visual-qa/scripts'); "
            "import colorlib, config, report, analyzers; "
            "print('IMPORTED_OK')"
        )
        res = subprocess.run(
            [sys.executable, "-c", blocker],
            cwd=str(REPO_ROOT),
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertEqual(res.returncode, 0, msg=res.stderr)
        self.assertIn("IMPORTED_OK", res.stdout)


class DocCommandsTests(unittest.TestCase):
    """V10: All script --help flags and documented commands."""

    def test_all_scripts_answer_help(self) -> None:
        for py_file in sorted(SCRIPTS_DIR.glob("*.py")):
            res = subprocess.run([sys.executable, str(py_file), "--help"], capture_output=True, text=True, check=False)
            self.assertEqual(res.returncode, 0, msg=f"{py_file.name} --help failed: {res.stderr}")
            self.assertIn("usage:", res.stdout.lower())

    def test_doc_commands_offline(self) -> None:
        lines = (REPO_ROOT / "tests" / "doc_commands.txt").read_text(encoding="utf-8").splitlines()
        with tempfile.TemporaryDirectory() as tmp:
            for line in lines:
                stripped = line.strip()
                if not stripped or stripped.startswith("#"):
                    continue
                req_browser, codes_str, cmd_tpl = [part.strip() for part in stripped.split("|", 2)]
                if req_browser.lower() == "true":
                    continue
                expected_codes = {int(c.strip()) for c in codes_str.split(",")}
                cmd = cmd_tpl.format(PYTHON=sys.executable, OUT=tmp)
                res = subprocess.run(cmd, shell=True, cwd=str(REPO_ROOT), capture_output=True, text=True, check=False)
                self.assertIn(res.returncode, expected_codes, msg=f"Command failed: {cmd}\n{res.stdout}\n{res.stderr}")

    def test_doc_commands_browser(self) -> None:
        skip_if_no_browser(self)
        lines = (REPO_ROOT / "tests" / "doc_commands.txt").read_text(encoding="utf-8").splitlines()
        with tempfile.TemporaryDirectory() as tmp:
            for line in lines:
                stripped = line.strip()
                if not stripped or stripped.startswith("#"):
                    continue
                req_browser, codes_str, cmd_tpl = [part.strip() for part in stripped.split("|", 2)]
                if req_browser.lower() != "true":
                    continue
                expected_codes = {int(c.strip()) for c in codes_str.split(",")}
                cmd = cmd_tpl.format(PYTHON=sys.executable, OUT=tmp)
                res = subprocess.run(cmd, shell=True, cwd=str(REPO_ROOT), capture_output=True, text=True, check=False)
                self.assertIn(res.returncode, expected_codes, msg=f"Command failed: {cmd}\n{res.stdout}\n{res.stderr}")


if __name__ == "__main__":
    unittest.main()
