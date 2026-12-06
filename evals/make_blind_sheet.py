#!/usr/bin/env python3
"""Generate a randomized A/B blind visual comparison sheet for human judgment.

Stores the true A/B -> with/without mapping in a separate answer_key.json file.
"""

from __future__ import annotations

import argparse
import html
import json
import random
import sys
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence


def _find_after_html(arm_task_dir: Path) -> Optional[Path]:
    if not arm_task_dir.is_dir():
        return None
    htmls = sorted(arm_task_dir.glob("*.html"))
    for candidate in htmls:
        if "after" in candidate.name or candidate.name == "index.html":
            return candidate
    return htmls[0] if htmls else None


def _capture_pair_images(html_path: Path, out_prefix: Path) -> Dict[str, str]:
    from playwright.sync_api import sync_playwright  # type: ignore

    out_prefix.parent.mkdir(parents=True, exist_ok=True)
    uri = html_path.resolve().as_uri()
    saved: Dict[str, str] = {}
    with sync_playwright() as pw:
        browser = pw.chromium.launch(headless=True)
        try:
            for label, vp, mobile in (("mobile", {"width": 375, "height": 812}, True), ("desktop", {"width": 1280, "height": 800}, False)):
                ctx = browser.new_context(viewport=vp, is_mobile=mobile, has_touch=mobile)
                try:
                    page = ctx.new_page()
                    page.goto(uri, wait_until="load", timeout=15000)
                    page.wait_for_timeout(50)
                    img_path = Path(f"{out_prefix}_{label}.png")
                    page.screenshot(path=str(img_path), full_page=False, animations="disabled")
                    saved[label] = img_path.name
                finally:
                    ctx.close()
        finally:
            browser.close()
    return saved


def build_blind_sheet(
    run_dir: str | Path,
    out_dir: str | Path,
    *,
    tasks_path: str | Path = "evals/tasks.json",
    seed: int = 2026,
) -> Dict[str, Any]:
    """Capture screenshots and generate blind_sheet.html + separate answer_key.json."""
    run_root = Path(run_dir)
    dest = Path(out_dir)
    dest.mkdir(parents=True, exist_ok=True)
    img_dir = dest / "images"
    img_dir.mkdir(parents=True, exist_ok=True)

    tasks = json.loads(Path(tasks_path).read_text(encoding="utf-8")).get("tasks", [])
    rng = random.Random(seed)

    answer_key: Dict[str, Dict[str, str]] = {}
    cards_html: List[str] = []

    for task in tasks:
        tid = task["id"]
        with_html = _find_after_html(run_root / "with" / tid)
        without_html = _find_after_html(run_root / "without" / tid)
        if with_html is None or without_html is None:
            continue

        arms = ["with", "without"]
        rng.shuffle(arms)
        mapping = {"A": arms[0], "B": arms[1]}
        answer_key[tid] = mapping

        imgs_by_label: Dict[str, Dict[str, str]] = {}
        for label, arm in mapping.items():
            src_html = with_html if arm == "with" else without_html
            imgs_by_label[label] = _capture_pair_images(src_html, img_dir / f"{tid}_{label}")

        cards_html.append(
            f"<section style='border:1px solid #cbd5e1;padding:16px;margin-bottom:20px;border-radius:8px;'>"
            f"<h2>{html.escape(tid)}</h2>"
            f"<p>{html.escape(task.get('prompt', ''))}</p>"
            f"<div style='display:grid;grid-template-columns:1fr 1fr;gap:16px;'>"
            f"<div><h3>Option A</h3>"
            f"<p>Mobile 375x812:</p><img src='images/{html.escape(imgs_by_label['A']['mobile'])}' style='max-width:100%;border:1px solid #94a3b8;'>"
            f"<p>Desktop 1280x800:</p><img src='images/{html.escape(imgs_by_label['A']['desktop'])}' style='max-width:100%;border:1px solid #94a3b8;'></div>"
            f"<div><h3>Option B</h3>"
            f"<p>Mobile 375x812:</p><img src='images/{html.escape(imgs_by_label['B']['mobile'])}' style='max-width:100%;border:1px solid #94a3b8;'>"
            f"<p>Desktop 1280x800:</p><img src='images/{html.escape(imgs_by_label['B']['desktop'])}' style='max-width:100%;border:1px solid #94a3b8;'></div>"
            f"</div></section>"
        )

    sheet_html = (
        "<!doctype html><html lang='en'><head><meta charset='utf-8'>"
        "<title>Blind A/B Visual QA Sheet</title></head>"
        "<body style='font-family:system-ui,sans-serif;max-width:1200px;margin:0 auto;padding:24px;'>"
        "<h1>Blind Visual QA Rating Sheet</h1>"
        "<p>Rate Option A vs Option B on readability, mobile layout, and clarity before opening answer_key.json.</p>"
        + ("\n".join(cards_html) if cards_html else "<p>No paired with/without outputs found.</p>")
        + "</body></html>\n"
    )
    sheet_path = dest / "blind_sheet.html"
    key_path = dest / "answer_key.json"
    sheet_path.write_text(sheet_html, encoding="utf-8")
    key_path.write_text(json.dumps({"seed": seed, "mapping": answer_key}, indent=2), encoding="utf-8")

    return {"sheet_path": str(sheet_path), "answer_key_path": str(key_path), "tasks_included": list(answer_key.keys())}


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="make_blind_sheet.py",
        description="Build a randomized A/B screenshot sheet and separate answer_key.json.",
        epilog="Example:\n  python evals/make_blind_sheet.py evals/results/run-01 evals/results/run-01/blind",
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    parser.add_argument("run_dir", help="Path to evals/results/<run>")
    parser.add_argument("out_dir", help="Output folder for blind_sheet.html and answer_key.json")
    parser.add_argument("--tasks", default="evals/tasks.json", help="Path to tasks.json")
    parser.add_argument("--seed", type=int, default=2026, help="PRNG seed for A/B assignment")
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    parser = _build_parser()
    args = parser.parse_args(argv)
    res = build_blind_sheet(args.run_dir, args.out_dir, tasks_path=args.tasks, seed=args.seed)
    print(f"Blind sheet: {res['sheet_path']}")
    print(f"Answer key:  {res['answer_key_path']} ({len(res['tasks_included'])} tasks)")
    print("STATUS: OK")
    return 0


if __name__ == "__main__":
    sys.exit(main())
