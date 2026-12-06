"""Shared test utilities for ui-visual-qa unit and browser tests."""

from __future__ import annotations

import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
SKILL_DIR = REPO_ROOT / "skills" / "ui-visual-qa"
SCRIPTS_DIR = SKILL_DIR / "scripts"
FIXTURES_DIR = REPO_ROOT / "tests" / "fixtures"


def ensure_scripts_on_path() -> None:
    scripts_str = str(SCRIPTS_DIR)
    if scripts_str not in sys.path:
        sys.path.insert(0, scripts_str)


ensure_scripts_on_path()
