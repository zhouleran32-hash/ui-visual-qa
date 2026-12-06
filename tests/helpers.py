"""Shared test utilities for ui-visual-qa unit and browser tests."""

from __future__ import annotations

import sys
import unittest
from pathlib import Path
from typing import Optional

REPO_ROOT = Path(__file__).resolve().parent.parent
SKILL_DIR = REPO_ROOT / "skills" / "ui-visual-qa"
SCRIPTS_DIR = SKILL_DIR / "scripts"
FIXTURES_DIR = REPO_ROOT / "tests" / "fixtures"
PAGES_DIR = FIXTURES_DIR / "pages"
SNAPSHOTS_DIR = FIXTURES_DIR / "snapshots"


def ensure_scripts_on_path() -> None:
    scripts_str = str(SCRIPTS_DIR)
    if scripts_str not in sys.path:
        sys.path.insert(0, scripts_str)


ensure_scripts_on_path()

_BROWSER_SKIP_CHECKED = False
_BROWSER_SKIP_REASON: Optional[str] = None


def get_browser_skip_reason() -> Optional[str]:
    """Return None if Playwright + a Chromium browser are runnable; else return clear skip reason."""
    global _BROWSER_SKIP_CHECKED, _BROWSER_SKIP_REASON
    if _BROWSER_SKIP_CHECKED:
        return _BROWSER_SKIP_REASON

    import browser  # noqa: E402

    env = browser.check_environment()
    if not env["playwright_installed"]:
        _BROWSER_SKIP_REASON = "Playwright package is not installed (run pip install playwright)"
    elif not env["selected_browser"]:
        _BROWSER_SKIP_REASON = "No Chromium/Chrome/Edge browser executable available for Playwright"
    else:
        _BROWSER_SKIP_REASON = None

    _BROWSER_SKIP_CHECKED = True
    return _BROWSER_SKIP_REASON


def skip_if_no_browser(test_case: unittest.TestCase) -> None:
    """Skip the current test loudly with an explicit reason when no browser is available."""
    reason = get_browser_skip_reason()
    if reason:
        test_case.skipTest(f"BROWSER TEST SKIPPED (UNVERIFIED): {reason}")
