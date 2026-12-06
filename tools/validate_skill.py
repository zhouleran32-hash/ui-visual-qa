#!/usr/bin/env python3
"""Validate an Agent Skill folder against the open Agent Skills specification.

Checks SKILL.md YAML frontmatter, naming rules, description bounds, line budget,
relative links/script references, absence of absolute local paths, and `--help`
for every Python script in scripts/.
"""

from __future__ import annotations

import argparse
import re
import subprocess
import sys
from pathlib import Path
from typing import Any, Dict, List, Sequence, Tuple

NAME_RE = re.compile(r"^[a-z0-9]+(?:-[a-z0-9]+)*$")
ALLOWED_FRONTMATTER_KEYS = frozenset(
    {"name", "description", "license", "compatibility", "metadata", "allowed-tools"}
)
LINK_RE = re.compile(r"\[[^\]]+\]\(([^)]+)\)")
SCRIPT_REF_RE = re.compile(r"\bscripts/[A-Za-z0-9_.-]+\.(?:py|js)\b")
FORBIDDEN_PATH_RES = (
    re.compile(r"/Users/"),
    re.compile(r"/home/"),
    re.compile(r"[A-Za-z]:\\\\Users\\\\"),
    re.compile(r"file:///"),
)


def parse_frontmatter(text: str) -> Tuple[Dict[str, Any], str]:
    """Parse minimal YAML frontmatter from SKILL.md without external PyYAML dependency."""
    lines = text.splitlines()
    if not lines or lines[0].strip() != "---":
        raise ValueError("SKILL.md must start with '---' YAML frontmatter delimiter")
    end_idx = None
    for idx in range(1, len(lines)):
        if lines[idx].strip() == "---":
            end_idx = idx
            break
    if end_idx is None:
        raise ValueError("SKILL.md is missing closing '---' frontmatter delimiter")

    fm_lines = lines[1:end_idx]
    body = "\n".join(lines[end_idx + 1 :])

    data: Dict[str, Any] = {}
    i = 0
    while i < len(fm_lines):
        raw = fm_lines[i]
        stripped = raw.strip()
        if not stripped or stripped.startswith("#"):
            i += 1
            continue
        if raw.startswith(" ") or raw.startswith("\t"):
            raise ValueError(f"Unexpected indentation in frontmatter at line {i + 2}: {raw!r}")
        if ":" not in raw:
            raise ValueError(f"Invalid frontmatter line {i + 2}: {raw!r}")
        key, val = raw.split(":", 1)
        key = key.strip()
        val = val.strip()

        if val in (">-", ">", "|-", "|"):
            block_lines: List[str] = []
            i += 1
            while i < len(fm_lines) and (fm_lines[i].startswith(" ") or fm_lines[i].startswith("\t") or not fm_lines[i].strip()):
                block_lines.append(fm_lines[i].strip())
                i += 1
            data[key] = " ".join(part for part in block_lines if part) if val.startswith(">") else "\n".join(block_lines).strip()
            continue

        if val == "":
            # Nested mapping (e.g. metadata:)
            nested: Dict[str, str] = {}
            i += 1
            while i < len(fm_lines) and (fm_lines[i].startswith(" ") or fm_lines[i].startswith("\t")):
                sub = fm_lines[i].strip()
                if sub and not sub.startswith("#"):
                    if ":" not in sub:
                        raise ValueError(f"Invalid nested frontmatter line {i + 2}: {sub!r}")
                    sk, sv = sub.split(":", 1)
                    nested[sk.strip()] = sv.strip().strip('"').strip("'")
                i += 1
            data[key] = nested
            continue

        data[key] = val.strip('"').strip("'")
        i += 1

    return data, body


def validate_skill_dir(skill_dir: str | Path, *, check_help: bool = True) -> List[str]:
    """Validate skill_dir and return a list of error strings (empty list means valid)."""
    root = Path(skill_dir).resolve()
    errors: List[str] = []
    if not root.is_dir():
        return [f"Skill directory not found: {skill_dir}"]

    skill_md = root / "SKILL.md"
    if not skill_md.is_file():
        return [f"Missing SKILL.md in {skill_dir}"]

    text = skill_md.read_text(encoding="utf-8")
    total_lines = len(text.splitlines())
    if total_lines >= 500:
        errors.append(f"SKILL.md has {total_lines} lines (must be < 500)")

    try:
        fm, _body = parse_frontmatter(text)
    except ValueError as exc:
        errors.append(f"Frontmatter parse error: {exc}")
        fm = {}

    unknown_keys = set(fm.keys()) - ALLOWED_FRONTMATTER_KEYS
    if unknown_keys:
        errors.append(f"Unknown frontmatter key(s): {sorted(unknown_keys)}")

    name = fm.get("name")
    if not isinstance(name, str) or not name:
        errors.append("Frontmatter missing required 'name'")
    else:
        if len(name) > 64:
            errors.append(f"Skill name exceeds 64 chars: {len(name)}")
        if not NAME_RE.match(name):
            errors.append(f"Skill name {name!r} does not match ^[a-z0-9]+(?:-[a-z0-9]+)*$")
        if name != root.name:
            errors.append(f"Skill name {name!r} does not match directory name {root.name!r}")

    desc = fm.get("description")
    if not isinstance(desc, str) or not desc.strip():
        errors.append("Frontmatter missing required non-empty 'description'")
    elif len(desc) > 1024:
        errors.append(f"Description exceeds 1024 chars ({len(desc)})")

    compat = fm.get("compatibility")
    if isinstance(compat, str) and len(compat) > 500:
        errors.append(f"Compatibility exceeds 500 chars ({len(compat)})")

    # Check relative links & referenced scripts across SKILL.md and references/*.md
    md_files = [skill_md] + sorted((root / "references").glob("*.md"))
    for md_file in md_files:
        content = md_file.read_text(encoding="utf-8")
        for match in LINK_RE.finditer(content):
            target = match.group(1).strip()
            if not target or target.startswith(("http://", "https://", "#", "mailto:")):
                continue
            target_no_anchor = target.split("#", 1)[0]
            if not target_no_anchor:
                continue
            resolved = (md_file.parent / target_no_anchor).resolve()
            if not resolved.exists():
                errors.append(f"Broken relative link in {md_file.name}: {target}")
            if md_file == skill_md and "/" in target_no_anchor.strip("./"):
                parts = Path(target_no_anchor).parts
                if len(parts) > 2:
                    errors.append(f"SKILL.md reference deeper than one level: {target}")

        for sref in SCRIPT_REF_RE.findall(content):
            if not (root / sref).is_file():
                errors.append(f"Missing referenced script {sref} mentioned in {md_file.name}")

    # Check for forbidden absolute local paths in all text files under skill_dir
    for p in root.rglob("*"):
        if not p.is_file() or "__pycache__" in p.parts:
            continue
        if p.suffix.lower() not in (".md", ".py", ".js", ".json", ".txt", ".yaml", ".yml"):
            continue
        content = p.read_text(encoding="utf-8")
        for pat in FORBIDDEN_PATH_RES:
            if pat.search(content):
                errors.append(f"Forbidden local path pattern {pat.pattern!r} found in {p.relative_to(root)}")

    # Check every Python script in scripts/ exits 0 on --help
    if check_help:
        scripts_dir = root / "scripts"
        if scripts_dir.is_dir():
            for py_file in sorted(scripts_dir.glob("*.py")):
                res = subprocess.run(
                    [sys.executable, str(py_file), "--help"],
                    capture_output=True,
                    text=True,
                    check=False,
                    timeout=15,
                )
                if res.returncode != 0:
                    errors.append(f"{py_file.name} --help exited {res.returncode}: {res.stderr.strip()}")

    return errors


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="validate_skill.py",
        description="Validate an Agent Skill directory against Agent Skills spec rules.",
    )
    parser.add_argument("skill_dir", nargs="?", default="skills/ui-visual-qa", help="Path to skill folder")
    parser.add_argument("--skip-help", action="store_true", help="Skip running --help on scripts/*.py")
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    parser = _build_parser()
    args = parser.parse_args(argv)
    errs = validate_skill_dir(args.skill_dir, check_help=not args.skip_help)
    if errs:
        for e in errs:
            print(f"ERROR: {e}", file=sys.stderr)
        print(f"STATUS: FAIL ({len(errs)} error(s))", file=sys.stderr)
        return 1
    print(f"Validated skill: {args.skill_dir}")
    print("STATUS: PASS")
    return 0


if __name__ == "__main__":
    sys.exit(main())
