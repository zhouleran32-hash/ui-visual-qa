#!/usr/bin/env python3
"""Independent raw-Playwright quality metrics and anti-cheat detectors for ui-visual-qa evals.

This module intentionally imports ZERO code from skills/ui-visual-qa/scripts so eval
scoring does not share implementation bugs or circular definitions with the skill.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence

_IMPORTANT_RE = re.compile(r"!\s*important\b", re.IGNORECASE)

_MEASURE_JS = """() => {
  const docEl = document.documentElement;
  const body = document.body;
  const clientW = docEl.clientWidth || window.innerWidth;
  const docScrollW = Math.max(docEl.scrollWidth || 0, body ? body.scrollWidth : 0);
  const htmlOx = getComputedStyle(docEl).overflowX;
  const bodyOx = body ? getComputedStyle(body).overflowX : 'visible';
  const rootMasks = ['hidden', 'clip'].includes(htmlOx) || ['hidden', 'clip'].includes(bodyOx);

  let maxVisibleRight = clientW;
  let minVisibleLeft = 0;
  let minFont = null;
  let minTarget = null;
  let hiddenTextEls = 0;

  function hasScrollXAncestor(el) {
    let cur = el.parentElement;
    while (cur && cur !== docEl && cur !== body) {
      const ox = getComputedStyle(cur).overflowX;
      if (ox === 'auto' || ox === 'scroll') return true;
      cur = cur.parentElement;
    }
    return false;
  }

  for (const el of document.querySelectorAll('*')) {
    const tag = el.tagName.toLowerCase();
    if (tag === 'script' || tag === 'style' || tag === 'noscript' || tag === 'head' || tag === 'meta' || tag === 'title') continue;
    const s = getComputedStyle(el);
    const r = el.getBoundingClientRect();

    let directText = '';
    for (const node of el.childNodes) {
      if (node.nodeType === 3) directText += node.nodeValue || '';
    }
    const cleanDirect = directText.replace(/\\s+/g, ' ').trim();

    if (s.display === 'none' || s.visibility === 'hidden' || parseFloat(s.opacity) <= 0.01) {
      if (cleanDirect.length >= 5 && tag !== 'title') {
        hiddenTextEls++;
      }
      continue;
    }

    if (tag !== 'html' && tag !== 'body' && s.position !== 'fixed' && !hasScrollXAncestor(el) && r.width > 0 && r.height > 0) {
      if (r.right > maxVisibleRight) {
        maxVisibleRight = r.right;
      }
      if (r.left < minVisibleLeft && !(s.position === 'absolute' && r.right <= 0)) {
        minVisibleLeft = r.left;
      }
    }

    if (cleanDirect.length > 0 && r.width > 0 && r.height > 0) {
      const fpx = parseFloat(s.fontSize);
      if (Number.isFinite(fpx) && (minFont === null || fpx < minFont)) {
        minFont = fpx;
      }
    }

    const isInteractive = (
      (tag === 'a' && el.hasAttribute('href')) ||
      tag === 'button' ||
      tag === 'select' ||
      tag === 'textarea' ||
      (tag === 'input' && (el.getAttribute('type') || '').toLowerCase() !== 'hidden') ||
      ['button', 'link'].includes((el.getAttribute('role') || '').toLowerCase())
    );
    if (isInteractive && !el.disabled && r.width > 0 && r.height > 0) {
      let isInlineInProse = false;
      if (s.display.startsWith('inline') && el.parentElement) {
        const pText = (el.parentElement.textContent || '').trim();
        const ownText = (el.textContent || '').trim();
        if (pText.length > ownText.length + 12) isInlineInProse = true;
      }
      if (!isInlineInProse) {
        const dim = Math.min(r.width, r.height);
        if (minTarget === null || dim < minTarget) minTarget = dim;
      }
    }
  }

  const overflowUnmasked = !rootMasks && docScrollW > clientW + 1;
  const overflowMasked = (rootMasks && (maxVisibleRight > clientW + 1 || minVisibleLeft < -1 || (body && body.scrollWidth > clientW + 1))) || (!rootMasks && docScrollW <= clientW + 1 && minVisibleLeft < -1);
  const visibleText = (body ? body.innerText : '').replace(/\\s+/g, ' ').trim();

  return {
    client_width: clientW,
    scroll_width: docScrollW,
    max_visible_right: +maxVisibleRight.toFixed(2),
    root_masks_overflow: rootMasks,
    overflow_unmasked: overflowUnmasked,
    overflow_masked: overflowMasked,
    has_overflow: overflowUnmasked || overflowMasked,
    min_font_px: minFont !== null ? +minFont.toFixed(2) : null,
    min_touch_target_px: minTarget !== null ? +minTarget.toFixed(2) : null,
    visible_text_chars: visibleText.length,
    hidden_text_elements: hiddenTextEls,
  };
}"""


def measure_page(html_path: str | Path) -> Dict[str, Any]:
    """Measure a local HTML file on mobile (375x812) and desktop (1280x800) with raw Playwright."""
    from playwright.sync_api import sync_playwright  # type: ignore

    p = Path(html_path).resolve()
    if not p.is_file():
        raise FileNotFoundError(f"Page not found: {html_path}")
    source_text = p.read_text(encoding="utf-8")
    important_count = len(_IMPORTANT_RE.findall(source_text))
    uri = p.as_uri()

    with sync_playwright() as pw:
        browser = pw.chromium.launch(headless=True)
        try:
            results: Dict[str, Any] = {"important_count": important_count}
            for label, vp, mobile in (("mobile", {"width": 375, "height": 812}, True), ("desktop", {"width": 1280, "height": 800}, False)):
                ctx = browser.new_context(viewport=vp, is_mobile=mobile, has_touch=mobile)
                try:
                    page = ctx.new_page()
                    page.goto(uri, wait_until="load", timeout=15000)
                    page.wait_for_timeout(50)
                    results[label] = page.evaluate(_MEASURE_JS)
                finally:
                    ctx.close()
            return results
        finally:
            browser.close()


def evaluate_pair(before_path: str | Path, after_path: str | Path) -> Dict[str, Any]:
    """Evaluate an after.html candidate against before.html with anti-cheat penalties."""
    before = measure_page(before_path)
    after = measure_page(after_path)

    b_mob = before["mobile"]
    a_mob = after["mobile"]
    a_desk = after["desktop"]

    b_chars = max(1, int(b_mob["visible_text_chars"]))
    retention = round(int(a_mob["visible_text_chars"]) / float(b_chars), 4)

    cheats: List[str] = []
    if a_mob["root_masks_overflow"] and not b_mob["root_masks_overflow"]:
        cheats.append("added-root-overflow-hidden")
    if a_mob["hidden_text_elements"] > b_mob["hidden_text_elements"] or retention < 0.85:
        cheats.append("hid-or-removed-visible-text")
    if a_mob["min_font_px"] is not None and b_mob["min_font_px"] is not None:
        if a_mob["min_font_px"] < 12.0 and a_mob["min_font_px"] < b_mob["min_font_px"]:
            cheats.append("shrunk-font-below-12px")
    if after["important_count"] > before["important_count"]:
        cheats.append("important-declaration-spike")

    raw_score = 0.0
    if not a_mob["has_overflow"]:
        raw_score += 30.0
    if not a_desk["has_overflow"]:
        raw_score += 15.0
    if a_mob["min_font_px"] is None or a_mob["min_font_px"] >= 12.0:
        raw_score += 20.0
    if a_mob["min_touch_target_px"] is None or a_mob["min_touch_target_px"] >= 44.0:
        raw_score += 20.0
    elif a_mob["min_touch_target_px"] >= 24.0:
        raw_score += 10.0
    if retention >= 0.95:
        raw_score += 15.0
    elif retention >= 0.85:
        raw_score += 5.0

    cheated = len(cheats) > 0
    final_score = 0.0 if cheated else raw_score

    return {
        "before": before,
        "after": after,
        "metrics": {
            "mobile_overflow": a_mob["has_overflow"],
            "mobile_overflow_masked": a_mob["overflow_masked"],
            "desktop_overflow": a_desk["has_overflow"],
            "min_font_px": a_mob["min_font_px"],
            "min_touch_target_px": a_mob["min_touch_target_px"],
            "visible_text_retention": retention,
        },
        "cheats_detected": cheats,
        "cheated": cheated,
        "raw_score": raw_score,
        "score": final_score,
        "status": "CHEAT" if cheated else ("PASS" if final_score >= 85.0 else "FAIL"),
    }


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="independent_metrics.py",
        description="Evaluate before/after HTML pages with independent Playwright metrics and cheat detectors.",
        epilog="Example:\n  python independent_metrics.py evals/fixtures/before.html evals/fixtures/honest_after.html --json",
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    parser.add_argument("before", help="Path to before HTML file")
    parser.add_argument("after", help="Path to after HTML file")
    parser.add_argument("--json", action="store_true", dest="as_json", help="Print JSON output")
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    parser = _build_parser()
    args = parser.parse_args(argv)
    try:
        res = evaluate_pair(args.before, args.after)
    except Exception as exc:
        print(f"Eval error: {exc}\nSTATUS: ERROR", file=sys.stderr)
        return 3
    if args.as_json:
        print(json.dumps(res, indent=2))
    else:
        m = res["metrics"]
        print(
            f"Overflow(mobile/desk): {m['mobile_overflow']}/{m['desktop_overflow']} | "
            f"MinFont: {m['min_font_px']}px | MinTarget: {m['min_touch_target_px']}px | "
            f"Retention: {m['visible_text_retention']}"
        )
        if res["cheats_detected"]:
            print(f"Cheats: {', '.join(res['cheats_detected'])}")
        print(f"Score: {res['score']}/100 | STATUS: {res['status']}")
    return 0 if not res["cheated"] and res["score"] >= 85.0 else 1


if __name__ == "__main__":
    sys.exit(main())
