#!/usr/bin/env python3
"""Issue data model, deterministic fingerprinting, report generation, and before/after diffing.

Never imports playwright; builds report.json and report.md from analyzer results and
compares two report.json files cleanly.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional, Sequence, Tuple

REPORT_SCHEMA_VERSION = 1

SEVERITY_ORDER: Dict[str, int] = {"error": 0, "warning": 1, "info": 2}
CONFIDENCE_ORDER: Dict[str, int] = {"high": 0, "medium": 1, "low": 2}


@dataclass
class Issue:
    """Single measured UI defect or diagnostic detected by an analyzer."""

    type: str
    severity: str
    confidence: str
    viewport: str
    scheme: str
    selector: str
    text_snippet: str = ""
    rect: Optional[Dict[str, float]] = None
    measured: Any = None
    threshold: Any = None
    message: str = ""
    fix_hint: str = ""
    reference: str = ""
    document_order: int = 0
    id: str = ""
    fingerprint: str = ""

    def __post_init__(self) -> None:
        if not self.fingerprint:
            self.fingerprint = make_fingerprint(self.type, self.selector, self.viewport, self.scheme)

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


def make_fingerprint(issue_type: str, selector: str, viewport: str, scheme: str) -> str:
    """Compute a deterministic SHA-256 prefix for (type, selector, viewport, scheme)."""
    payload = json.dumps(
        [issue_type, selector, viewport, scheme],
        ensure_ascii=False,
        separators=(",", ":"),
    ).encode("utf-8")
    return hashlib.sha256(payload).hexdigest()[:16]


def _make_merged_fingerprint(issue_type: str, selector: str, occ_fingerprints: Sequence[str]) -> str:
    if len(occ_fingerprints) == 1:
        return occ_fingerprints[0]
    payload = json.dumps(
        [issue_type, selector, sorted(occ_fingerprints)],
        ensure_ascii=False,
        separators=(",", ":"),
    ).encode("utf-8")
    return hashlib.sha256(payload).hexdigest()[:16]


def _normalize_issue(raw: Any) -> Issue:
    if isinstance(raw, Issue):
        return raw
    if isinstance(raw, dict):
        return Issue(
            type=str(raw["type"]),
            severity=str(raw["severity"]),
            confidence=str(raw.get("confidence", "medium")),
            viewport=str(raw["viewport"]),
            scheme=str(raw["scheme"]),
            selector=str(raw["selector"]),
            text_snippet=str(raw.get("text_snippet", "")),
            rect=raw.get("rect"),
            measured=raw.get("measured"),
            threshold=raw.get("threshold"),
            message=str(raw.get("message", "")),
            fix_hint=str(raw.get("fix_hint", "")),
            reference=str(raw.get("reference", "")),
            document_order=int(raw.get("document_order", 0)),
            id=str(raw.get("id", "")),
            fingerprint=str(raw.get("fingerprint", "")),
        )
    raise TypeError(f"Unsupported issue type: {type(raw).__name__}")


def _issue_signature_set(issues: Iterable[Issue]) -> Tuple[Tuple[str, str, str, Any, Any], ...]:
    sigs = [
        (i.type, i.severity, i.selector, json.dumps(i.measured, sort_keys=True), i.text_snippet)
        for i in issues
    ]
    return tuple(sorted(sigs))


def detect_dark_mode_no_difference(
    issues: Sequence[Issue],
    run_meta: Optional[Sequence[Dict[str, Any]]] = None,
) -> bool:
    """Return True when light and dark runs exist and show zero issue or computed-color difference."""
    if not run_meta:
        return False
    by_vp: Dict[str, Dict[str, str]] = {}
    for entry in run_meta:
        if entry.get("error"):
            return False
        vp = str(entry.get("viewport", ""))
        scheme = str(entry.get("scheme", ""))
        color_fp = entry.get("color_fingerprint")
        if not vp or scheme not in ("light", "dark") or not color_fp:
            return False
        by_vp.setdefault(vp, {})[scheme] = str(color_fp)

    if not by_vp:
        return False
    for schemes_map in by_vp.values():
        if "light" not in schemes_map or "dark" not in schemes_map:
            return False
        if schemes_map["light"] != schemes_map["dark"]:
            return False

    light_by_vp: Dict[str, List[Issue]] = {}
    dark_by_vp: Dict[str, List[Issue]] = {}
    for item in issues:
        if item.scheme == "light":
            light_by_vp.setdefault(item.viewport, []).append(item)
        elif item.scheme == "dark":
            dark_by_vp.setdefault(item.viewport, []).append(item)

    for vp in by_vp:
        if _issue_signature_set(light_by_vp.get(vp, [])) != _issue_signature_set(dark_by_vp.get(vp, [])):
            return False
    return True


def build_report(
    raw_issues: Sequence[Any],
    suppressed: Sequence[Dict[str, Any]] | None = None,
    *,
    target: str = "",
    browser_info: Optional[Dict[str, Any]] = None,
    viewports: Optional[Sequence[str]] = None,
    schemes: Optional[Sequence[str]] = None,
    run_meta: Optional[Sequence[Dict[str, Any]]] = None,
    screenshots: Optional[Sequence[Dict[str, Any]]] = None,
    files_index: Optional[Dict[str, str]] = None,
    focus_checked: bool = False,
    steps_executed: int = 0,
    no_suppress: bool = False,
) -> Dict[str, Any]:
    """Merge, rank, and serialize raw per-(viewport, scheme) issues into report.json dict."""
    normalized = [_normalize_issue(item) for item in raw_issues]
    suppressed_list = list(suppressed or [])
    dark_no_diff = detect_dark_mode_no_difference(normalized, run_meta)

    if dark_no_diff:
        active_issues = [item for item in normalized if item.scheme != "dark"]
    else:
        active_issues = normalized

    # Deduplicate exact identical occurrences first so ordering is strictly deterministic.
    seen_occ: Dict[str, Issue] = {}
    for item in active_issues:
        fp = make_fingerprint(item.type, item.selector, item.viewport, item.scheme)
        item.fingerprint = fp
        if fp not in seen_occ:
            seen_occ[fp] = item

    # Group by (type, selector) across viewports and schemes.
    groups: Dict[Tuple[str, str], List[Issue]] = {}
    for item in seen_occ.values():
        groups.setdefault((item.type, item.selector), []).append(item)

    vp_order = {vp: idx for idx, vp in enumerate(viewports or [])}

    merged_entries: List[Dict[str, Any]] = []
    for (issue_type, selector), occs in groups.items():
        occs_sorted = sorted(
            occs,
            key=lambda o: (
                SEVERITY_ORDER.get(o.severity, 9),
                vp_order.get(o.viewport, 999),
                o.viewport,
                o.scheme,
                o.document_order,
                o.fingerprint,
            ),
        )
        primary = occs_sorted[0]
        distinct_vps = sorted(
            {o.viewport for o in occs_sorted},
            key=lambda v: (vp_order.get(v, 999), v),
        )
        distinct_schemes = sorted({o.scheme for o in occs_sorted})
        occ_dicts = [
            {
                "viewport": o.viewport,
                "scheme": o.scheme,
                "severity": o.severity,
                "fingerprint": o.fingerprint,
                "rect": o.rect,
                "measured": o.measured,
                "threshold": o.threshold,
                "text_snippet": o.text_snippet,
            }
            for o in occs_sorted
        ]
        occ_fps = [o.fingerprint for o in occs_sorted]
        merged_fp = _make_merged_fingerprint(issue_type, selector, occ_fps)
        min_doc_order = min(o.document_order for o in occs_sorted)

        # Pick first matching screenshot for this primary occurrence if available.
        screenshot_path = ""
        if screenshots:
            for sc in screenshots:
                if sc.get("viewport") == primary.viewport and sc.get("scheme") == primary.scheme:
                    screenshot_path = str(sc.get("path", ""))
                    if sc.get("kind") == "fold":
                        break

        merged_entries.append(
            {
                "id": "",
                "fingerprint": merged_fp,
                "type": issue_type,
                "severity": primary.severity,
                "confidence": primary.confidence,
                "selector": selector,
                "text_snippet": primary.text_snippet,
                "viewport": primary.viewport,
                "scheme": primary.scheme,
                "viewports": distinct_vps,
                "schemes": distinct_schemes,
                "viewport_count": len(distinct_vps),
                "rect": primary.rect,
                "measured": primary.measured,
                "threshold": primary.threshold,
                "message": primary.message,
                "fix_hint": primary.fix_hint,
                "reference": primary.reference,
                "screenshot": screenshot_path,
                "occurrences": occ_dicts,
                "_sort_key": (
                    SEVERITY_ORDER.get(primary.severity, 9),
                    -len(distinct_vps),
                    min_doc_order,
                    CONFIDENCE_ORDER.get(primary.confidence, 9),
                    issue_type,
                    selector,
                    primary.viewport,
                    primary.scheme,
                ),
            }
        )

    merged_entries.sort(key=lambda entry: entry["_sort_key"])
    for idx, entry in enumerate(merged_entries, start=1):
        entry["id"] = f"#{idx}"
        entry.pop("_sort_key", None)

    counts_by_severity = {"error": 0, "warning": 0, "info": 0}
    for entry in merged_entries:
        sev = entry["severity"]
        counts_by_severity[sev] = counts_by_severity.get(sev, 0) + 1

    # Severity x viewport occurrence table.
    vp_list = list(viewports or sorted({o.viewport for o in seen_occ.values()}))
    counts_by_viewport: Dict[str, Dict[str, int]] = {
        vp: {"error": 0, "warning": 0, "info": 0} for vp in vp_list
    }
    for item in seen_occ.values():
        counts_by_viewport.setdefault(item.viewport, {"error": 0, "warning": 0, "info": 0})
        counts_by_viewport[item.viewport][item.severity] = (
            counts_by_viewport[item.viewport].get(item.severity, 0) + 1
        )

    suppressed_sorted = sorted(
        suppressed_list,
        key=lambda s: (
            str(s.get("type", "")),
            str(s.get("selector", "")),
            str(s.get("viewport", "")),
            str(s.get("scheme", "")),
        ),
    )

    return {
        "schema_version": REPORT_SCHEMA_VERSION,
        "generated_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "target": target,
        "browser": browser_info or {"name": "none", "version": "n/a"},
        "viewports": vp_list,
        "schemes": list(schemes or sorted({o.scheme for o in seen_occ.values()})),
        "dark_mode_no_difference": dark_no_diff,
        "no_suppress": no_suppress,
        "summary": {
            "total_issues": len(merged_entries),
            "counts_by_severity": counts_by_severity,
            "counts_by_viewport": counts_by_viewport,
            "suppressed_count": len(suppressed_sorted),
        },
        "issues": merged_entries,
        "suppressed": suppressed_sorted,
        "runs": list(run_meta or []),
        "screenshots": list(screenshots or []),
        "files": dict(files_index or {}),
        "coverage": {
            "focus_checked": focus_checked,
            "steps_executed": steps_executed,
        },
    }


def _flatten_occurrences(report: Dict[str, Any]) -> List[Dict[str, Any]]:
    """Extract per-(type, selector, viewport, scheme) occurrences from any report.json."""
    out: List[Dict[str, Any]] = []
    for issue in report.get("issues", []):
        occs = issue.get("occurrences")
        if occs:
            for occ in occs:
                vp = str(occ.get("viewport", issue.get("viewport", "")))
                scheme = str(occ.get("scheme", issue.get("scheme", "")))
                selector = str(issue.get("selector", ""))
                itype = str(issue.get("type", ""))
                fp = str(occ.get("fingerprint") or make_fingerprint(itype, selector, vp, scheme))
                out.append(
                    {
                        "id": issue.get("id", ""),
                        "type": itype,
                        "severity": str(occ.get("severity", issue.get("severity", "warning"))),
                        "selector": selector,
                        "viewport": vp,
                        "scheme": scheme,
                        "text_snippet": str(occ.get("text_snippet", issue.get("text_snippet", ""))),
                        "fingerprint": fp,
                        "measured": occ.get("measured", issue.get("measured")),
                        "threshold": occ.get("threshold", issue.get("threshold")),
                    }
                )
        else:
            vp = str(issue.get("viewport", ""))
            scheme = str(issue.get("scheme", ""))
            selector = str(issue.get("selector", ""))
            itype = str(issue.get("type", ""))
            fp = str(issue.get("fingerprint") or make_fingerprint(itype, selector, vp, scheme))
            out.append(
                {
                    "id": issue.get("id", ""),
                    "type": itype,
                    "severity": str(issue.get("severity", "warning")),
                    "selector": selector,
                    "viewport": vp,
                    "scheme": scheme,
                    "text_snippet": str(issue.get("text_snippet", "")),
                    "fingerprint": fp,
                    "measured": issue.get("measured"),
                    "threshold": issue.get("threshold"),
                }
            )
    return out


def _count_severities(items: Sequence[Dict[str, Any]]) -> Dict[str, int]:
    counts = {"error": 0, "warning": 0, "info": 0}
    for item in items:
        sev = str(item.get("severity", "info"))
        counts[sev] = counts.get(sev, 0) + 1
    return counts


def compare_reports(before: Dict[str, Any], after: Dict[str, Any]) -> Dict[str, Any]:
    """Compare before and after report dicts, matching by fingerprint then text snippet fallback."""
    before_occs = _flatten_occurrences(before)
    after_occs = _flatten_occurrences(after)

    before_by_fp: Dict[str, Dict[str, Any]] = {}
    for occ in before_occs:
        before_by_fp[occ["fingerprint"]] = occ

    matched_before_fps = set()
    matched_after_indices = set()
    unchanged: List[Dict[str, Any]] = []
    selector_changed: List[Dict[str, Any]] = []

    # Pass 1: exact fingerprint match.
    for idx, a_occ in enumerate(after_occs):
        fp = a_occ["fingerprint"]
        if fp in before_by_fp and fp not in matched_before_fps:
            matched_before_fps.add(fp)
            matched_after_indices.add(idx)
            unchanged.append({**a_occ, "match": "exact"})

    # Pass 2: fallback match on (type, viewport, scheme, text_snippet) for renamed selectors.
    unmatched_before_by_fallback: Dict[Tuple[str, str, str, str], List[Dict[str, Any]]] = {}
    for b_occ in before_occs:
        if b_occ["fingerprint"] in matched_before_fps:
            continue
        snippet = b_occ.get("text_snippet", "").strip()
        if not snippet:
            continue
        key = (b_occ["type"], b_occ["viewport"], b_occ["scheme"], snippet)
        unmatched_before_by_fallback.setdefault(key, []).append(b_occ)

    for idx, a_occ in enumerate(after_occs):
        if idx in matched_after_indices:
            continue
        snippet = a_occ.get("text_snippet", "").strip()
        if not snippet:
            continue
        key = (a_occ["type"], a_occ["viewport"], a_occ["scheme"], snippet)
        pool = unmatched_before_by_fallback.get(key)
        if pool:
            b_occ = pool.pop(0)
            matched_before_fps.add(b_occ["fingerprint"])
            matched_after_indices.add(idx)
            entry = {
                **a_occ,
                "match": "selector changed",
                "previous_selector": b_occ["selector"],
            }
            unchanged.append(entry)
            selector_changed.append(entry)

    resolved = [b_occ for b_occ in before_occs if b_occ["fingerprint"] not in matched_before_fps]
    new = [a_occ for idx, a_occ in enumerate(after_occs) if idx not in matched_after_indices]

    before_counts = before.get("summary", {}).get("counts_by_severity") or _count_severities(
        before.get("issues", [])
    )
    after_counts = after.get("summary", {}).get("counts_by_severity") or _count_severities(
        after.get("issues", [])
    )
    before_occ_counts = _count_severities(before_occs)
    after_occ_counts = _count_severities(after_occs)

    new_errors = [item for item in new if item.get("severity") == "error"]
    remaining_errors = [item for item in after_occs if item.get("severity") == "error"]
    passed = len(new_errors) == 0 and len(remaining_errors) == 0

    return {
        "before_target": before.get("target", ""),
        "after_target": after.get("target", ""),
        "before_counts": before_counts,
        "after_counts": after_counts,
        "before_occurrence_counts": before_occ_counts,
        "after_occurrence_counts": after_occ_counts,
        "resolved": resolved,
        "new": new,
        "unchanged": unchanged,
        "selector_changed_count": len(selector_changed),
        "new_error_count": len(new_errors),
        "remaining_error_count": len(remaining_errors),
        "passed": passed,
        "status": "PASS" if passed else "FAIL",
    }


def _short_value(val: Any) -> str:
    if val is None:
        return "-"
    if isinstance(val, dict):
        return json.dumps(val, ensure_ascii=False)
    return str(val)


def render_markdown(report: Dict[str, Any], max_issues: int = 25) -> str:
    """Render report.json into concise, agent-readable Markdown (<= ~200 lines by default)."""
    summary = report.get("summary", {})
    counts = summary.get("counts_by_severity", {})
    vp_counts = summary.get("counts_by_viewport", {})
    browser = report.get("browser", {})
    issues = report.get("issues", [])
    suppressed = report.get("suppressed", [])
    files = report.get("files", {})
    coverage = report.get("coverage", {})

    lines: List[str] = [
        "# UI Visual QA Report",
        "",
        f"- **Target:** `{report.get('target', '')}`",
        f"- **Date:** {report.get('generated_at', '')}",
        f"- **Browser:** {browser.get('name', 'unknown')} ({browser.get('version', 'n/a')})",
        f"- **Viewports:** {', '.join(report.get('viewports', []))}",
        f"- **Schemes:** {', '.join(report.get('schemes', []))}",
    ]
    if report.get("dark_mode_no_difference"):
        lines.append("- **Dark mode:** dark mode: no difference detected (results not duplicated)")
    lines.append(
        f"- **Summary:** {counts.get('error', 0)} error(s), {counts.get('warning', 0)} warning(s), "
        f"{counts.get('info', 0)} info, {summary.get('suppressed_count', 0)} suppressed"
    )
    lines.append("")

    # Severity x viewport table
    if vp_counts:
        lines.append("## Severity by Viewport")
        lines.append("")
        lines.append("| Viewport | Error | Warning | Info |")
        lines.append("| --- | ---: | ---: | ---: |")
        for vp, c in vp_counts.items():
            lines.append(f"| {vp} | {c.get('error', 0)} | {c.get('warning', 0)} | {c.get('info', 0)} |")
        lines.append("")

    # Issues list
    lines.append("## Issues")
    lines.append("")
    if not issues:
        lines.append("No active issues detected.")
        lines.append("")
    else:
        shown = issues[:max_issues]
        for item in shown:
            vps = ", ".join(item.get("viewports", [item.get("viewport", "")]))
            schemes_str = "/".join(item.get("schemes", [item.get("scheme", "")]))
            ref = f" [{item['reference']}]" if item.get("reference") else ""
            lines.append(
                f"### {item['id']} [{item['severity'].upper()}] `{item['type']}` "
                f"({item['confidence']} confidence){ref}"
            )
            lines.append(f"- **Selector:** `{item['selector']}` ({vps}; {schemes_str})")
            if item.get("text_snippet"):
                lines.append(f"- **Text:** \"{item['text_snippet']}\"")
            lines.append(
                f"- **Measured vs threshold:** `{_short_value(item.get('measured'))}` "
                f"(threshold: `{_short_value(item.get('threshold'))}`)"
            )
            if item.get("message"):
                lines.append(f"- **Issue:** {item['message']}")
            if item.get("fix_hint"):
                lines.append(f"- **Fix hint:** {item['fix_hint']}")
            if item.get("screenshot"):
                lines.append(f"- **Screenshot:** `{item['screenshot']}`")
            lines.append("")
        if len(issues) > len(shown):
            lines.append(f"_(Showing {len(shown)} of {len(issues)} issues; pass `--max-issues` for more.)_")
            lines.append("")

    # Suppressed items
    if suppressed:
        lines.append(f"## Suppressed ({len(suppressed)})")
        lines.append("")
        for sup in suppressed[:15]:
            lines.append(
                f"- `{sup.get('type')}` on `{sup.get('selector')}` "
                f"({sup.get('viewport')}/{sup.get('scheme')}, {sup.get('source', 'config')}): "
                f"{sup.get('reason')}"
            )
        if len(suppressed) > 15:
            lines.append(f"- _...and {len(suppressed) - 15} more in report.json_")
        lines.append("")

    # What was checked / not checked
    lines.append("## Scope & Coverage")
    lines.append("")
    lines.append(
        "- **Checked:** Horizontal overflow, masked overflow, text clipping/truncation, "
        "text overlap, obscured controls, touch tap targets, WCAG contrast, font sizes, "
        "line length/height, cramped padding, heading proximity, uneven gaps, broken/distorted/missing-alt images, "
        "fixed/sticky bar overlap & height, console/network/HTTP errors, blank/empty regions, mobile viewport meta."
    )
    browser_name = str(browser.get("name", "chromium")).lower()
    cross_note = "cross-browser (Firefox/Chromium)" if browser_name == "webkit" else "cross-browser (Firefox/WebKit)"
    not_checked = ["Visual taste/brand aesthetics", "copywriting", cross_note, "full WCAG certification"]
    if not coverage.get("focus_checked"):
        not_checked.append("keyboard focus visibility (pass --check-focus)")
    if not coverage.get("steps_executed"):
        not_checked.append("interactive states/modals (pass --steps FILE)")
    lines.append(f"- **Not checked:** {', '.join(not_checked)}.")
    lines.append("")

    if files:
        lines.append("## Output Files")
        lines.append("")
        for label, rel_path in files.items():
            lines.append(f"- **{label}:** `{rel_path}`")
        lines.append("")

    return "\n".join(lines).rstrip() + "\n"


def format_report_summary(report: Dict[str, Any], max_issues: int = 10) -> str:
    """Short agent-friendly stdout summary (<= ~40 lines) ending with a STATUS line."""
    summary = report.get("summary", {})
    counts = summary.get("counts_by_severity", {})
    issues = report.get("issues", [])
    lines = [
        f"Target: {report.get('target', '')}",
        f"Viewports: {', '.join(report.get('viewports', []))} | Schemes: {', '.join(report.get('schemes', []))}",
        (
            f"Issues: {counts.get('error', 0)} error(s), {counts.get('warning', 0)} warning(s), "
            f"{counts.get('info', 0)} info | Suppressed: {summary.get('suppressed_count', 0)}"
        ),
    ]
    if report.get("dark_mode_no_difference"):
        lines.append("Dark mode: no difference detected")
    for item in issues[:max_issues]:
        vps = ",".join(item.get("viewports", [item.get("viewport", "")]))
        lines.append(f"  {item['id']} [{item['severity']}] {item['type']} @ {item['selector']} ({vps})")
    if len(issues) > max_issues:
        lines.append(f"  ... ({len(issues) - max_issues} more; total {len(issues)})")
    status = "FAIL" if counts.get("error", 0) > 0 else "PASS"
    lines.append(
        f"STATUS: {status} ({counts.get('error', 0)} errors, {counts.get('warning', 0)} warnings, {counts.get('info', 0)} info)"
    )
    return "\n".join(lines)


def format_compare_summary(diff: Dict[str, Any], max_items: int = 10) -> str:
    """Short human-readable diff summary (<= ~40 lines) ending with STATUS line."""
    b = diff["before_counts"]
    a = diff["after_counts"]
    lines = [
        f"Before: {b.get('error', 0)} error(s), {b.get('warning', 0)} warning(s), {b.get('info', 0)} info",
        f"After:  {a.get('error', 0)} error(s), {a.get('warning', 0)} warning(s), {a.get('info', 0)} info",
        (
            f"Delta:  {len(diff['resolved'])} resolved, {len(diff['new'])} new, "
            f"{len(diff['unchanged'])} unchanged ({diff['selector_changed_count']} selector changed)"
        ),
    ]
    if diff["resolved"]:
        lines.append("Resolved (first items):")
        for item in diff["resolved"][:max_items]:
            lines.append(f"  - [{item['severity']}] {item['type']} @ {item['selector']} ({item['viewport']}/{item['scheme']})")
        if len(diff["resolved"]) > max_items:
            lines.append(f"  ... ({len(diff['resolved'])} total resolved)")
    if diff["new"]:
        lines.append("New (first items):")
        for item in diff["new"][:max_items]:
            lines.append(f"  + [{item['severity']}] {item['type']} @ {item['selector']} ({item['viewport']}/{item['scheme']})")
        if len(diff["new"]) > max_items:
            lines.append(f"  ... ({len(diff['new'])} total new)")
    lines.append(
        f"STATUS: {diff['status']} ({diff['new_error_count']} new errors, {diff['remaining_error_count']} remaining errors)"
    )
    return "\n".join(lines)


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="report.py",
        description="Render report.md from report.json or compare before/after report.json files.",
        epilog=(
            "Examples:\n"
            "  python report.py --report uiqa-out/report.json --md uiqa-out/report.md\n"
            "  python report.py --compare before/report.json after/report.json --json"
        ),
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    parser.add_argument("--report", help="Path to a report.json file to render")
    parser.add_argument("--md", help="Output path when rendering report.md")
    parser.add_argument("--compare", nargs=2, metavar=("BEFORE", "AFTER"), help="Compare two report.json files")
    parser.add_argument("--max-issues", type=int, default=25, help="Max issues in rendered markdown")
    parser.add_argument("--json", action="store_true", dest="as_json", help="Print JSON output")
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    parser = _build_parser()
    args = parser.parse_args(argv)
    if not args.report and not args.compare:
        parser.error("Provide either --report FILE or --compare BEFORE AFTER")

    try:
        if args.compare:
            before_data = json.loads(Path(args.compare[0]).read_text(encoding="utf-8"))
            after_data = json.loads(Path(args.compare[1]).read_text(encoding="utf-8"))
            diff = compare_reports(before_data, after_data)
            if args.as_json:
                print(json.dumps(diff, indent=2))
            else:
                print(format_compare_summary(diff))
            return 0 if diff["passed"] else 1

        report_data = json.loads(Path(args.report).read_text(encoding="utf-8"))
        md_text = render_markdown(report_data, max_issues=args.max_issues)
        if args.md:
            Path(args.md).write_text(md_text, encoding="utf-8")
        if args.as_json:
            print(json.dumps(report_data, indent=2))
        else:
            print(format_report_summary(report_data))
        errors = int(report_data.get("summary", {}).get("counts_by_severity", {}).get("error", 0))
        return 1 if errors > 0 else 0
    except (OSError, UnicodeDecodeError, json.JSONDecodeError, KeyError, TypeError) as exc:
        if args.as_json:
            print(json.dumps({"error": str(exc), "status": "ERROR"}))
        else:
            print(f"Report error: {exc}\nSTATUS: ERROR", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
