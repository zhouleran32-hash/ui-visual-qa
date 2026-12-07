#!/usr/bin/env python3
"""Pure-Python UI layout, contrast, typography, spacing, and media analyzers.

Never imports playwright; accepts versioned DOM snapshots (dict) from probe.js or
hand-crafted test fixtures and returns deterministic Issue objects plus suppressed entries.
"""

from __future__ import annotations

import argparse
import json
import math
import re
import sys
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Set, Tuple

_HERE = str(Path(__file__).resolve().parent)
if _HERE not in sys.path:
    sys.path.insert(0, _HERE)

import colorlib  # noqa: E402
import config as cfg_mod  # noqa: E402
import report as rep_mod  # noqa: E402


def _vp_label(snapshot: Dict[str, Any]) -> str:
    vp = snapshot.get("viewport", {})
    w = vp.get("width")
    h = vp.get("height")
    if w and h:
        return f"{int(w)}x{int(h)}"
    return str(vp.get("name", "unknown"))


def _rule_meta(cfg: Dict[str, Any], issue_type: str, severity_override: Optional[str] = None) -> Tuple[str, str]:
    rule = cfg.get("rules", {}).get(issue_type, {})
    sev = severity_override or str(rule.get("severity", "warning"))
    conf = str(rule.get("confidence", "medium"))
    return sev, conf


def _rect_area(r: Dict[str, float]) -> float:
    return max(0.0, float(r.get("width", 0.0))) * max(0.0, float(r.get("height", 0.0)))


def _intersect_rects(a: Dict[str, float], b: Dict[str, float]) -> Optional[Dict[str, float]]:
    x1 = max(float(a["x"]), float(b["x"]))
    y1 = max(float(a["y"]), float(b["y"]))
    x2 = min(float(a["x"]) + float(a["width"]), float(b["x"]) + float(b["width"]))
    y2 = min(float(a["y"]) + float(a["height"]), float(b["y"]) + float(b["height"]))
    w = x2 - x1
    h = y2 - y1
    if w <= 0.0 or h <= 0.0:
        return None
    return {"x": x1, "y": y1, "width": w, "height": h}


def _effective_clip_for_element(el: Dict[str, Any]) -> Optional[Dict[str, float]]:
    """Combine ancestor hidden/clip bounds with the element's own hidden/clip axes."""
    clip = el.get("clip_rect")
    style = el.get("style", {})
    ox = style.get("overflow_x", "visible")
    oy = style.get("overflow_y", "visible")
    rect = el.get("rect")
    if rect and (ox in ("hidden", "clip") or oy in ("hidden", "clip")):
        self_box = {
            "x": float(rect["x"]) if ox in ("hidden", "clip") else -1e6,
            "y": float(rect["y"]) if oy in ("hidden", "clip") else -1e6,
            "width": float(rect["width"]) if ox in ("hidden", "clip") else 2e6,
            "height": float(rect["height"]) if oy in ("hidden", "clip") else 2e6,
        }
        if clip is None:
            clip = self_box
        else:
            inter = _intersect_rects(clip, self_box)
            clip = inter if inter is not None else {"x": 0.0, "y": 0.0, "width": 0.0, "height": 0.0}
    return clip


def _visible_rect_on_page(el: Dict[str, Any]) -> Dict[str, float]:
    """Return element rect clamped by any horizontal scroll container ancestor."""
    r = el.get("rect") or {"x": 0.0, "y": 0.0, "width": 0.0, "height": 0.0}
    style = el.get("style", {})
    scroll_clip = el.get("scroll_clip_rect")
    if style.get("has_scrollable_x_ancestor") and scroll_clip:
        inter = _intersect_rects(r, scroll_clip)
        if inter is not None:
            return inter
    return r


def _selector_matches_rule(rule_selector: str, el_selector: str, el: Optional[Dict[str, Any]]) -> bool:
    """Match config ignore selector against an element's generated CSS selector or metadata."""
    rs = rule_selector.strip()
    if not rs:
        return False
    if rs == el_selector:
        return True
    if el is not None:
        if rs.startswith("#") and " " not in rs and ">" not in rs and "." not in rs:
            return el.get("id_attr", "") == rs[1:]
        if rs.startswith(".") and " " not in rs and ">" not in rs and ":" not in rs:
            cls_name = re.escape(rs[1:])
            return bool(re.search(rf"(?:^|\.)({cls_name})(?:\.|:|$)", el_selector.split(">")[-1].strip()))
        if rs.isalnum():
            return el.get("tag", "").lower() == rs.lower()
    # Suffix match on compound selectors when nth-of-type was appended.
    normalized_el = re.sub(r":nth-of-type\(\d+\)", "", el_selector)
    if rs == normalized_el:
        return True
    return False


def _collect_suppressions(
    snapshot: Dict[str, Any],
    cfg: Dict[str, Any],
) -> Tuple[List[rep_mod.Issue], Dict[Tuple[str, int], str], List[Dict[str, Any]]]:
    """Parse inline data-uiqa-ignore attributes; emit suppression-invalid on missing/short reasons."""
    vp = _vp_label(snapshot)
    scheme = str(snapshot.get("scheme", "light"))
    invalid_issues: List[rep_mod.Issue] = []
    inline_map: Dict[Tuple[str, int], str] = {}
    config_ignores = list(cfg.get("ignore", []))

    sev, conf = _rule_meta(cfg, "suppression-invalid")
    for el in snapshot.get("elements", []):
        raw_attr = el.get("data_uiqa_ignore")
        if raw_attr is None:
            continue
        parsed = cfg_mod.parse_inline_ignore(str(raw_attr))
        if not parsed["valid"]:
            invalid_issues.append(
                rep_mod.Issue(
                    type="suppression-invalid",
                    severity=sev,
                    confidence=conf,
                    viewport=vp,
                    scheme=scheme,
                    selector=str(el.get("selector", "")),
                    text_snippet=str(el.get("text_snippet", "")),
                    rect=el.get("rect"),
                    measured=str(raw_attr),
                    threshold=f"type[,type]: reason (>= {cfg_mod.MIN_IGNORE_REASON_LEN} chars)",
                    message=f"Invalid data-uiqa-ignore attribute: {parsed['error']}.",
                    fix_hint="Provide 'issue-type: clear reason (>= 15 chars)' or remove data-uiqa-ignore.",
                    document_order=int(el.get("index", 0)),
                )
            )
            continue

        if not cfg.get("no_suppress"):
            idx = int(el.get("index", -1))
            for itype in parsed["types"]:
                inline_map[(itype, idx)] = str(parsed["reason"])

    return invalid_issues, inline_map, config_ignores


def _apply_suppressions(
    issues: List[rep_mod.Issue],
    snapshot: Dict[str, Any],
    cfg: Dict[str, Any],
    inline_map: Dict[Tuple[str, int], str],
    config_ignores: List[Dict[str, Any]],
) -> Tuple[List[rep_mod.Issue], List[Dict[str, Any]]]:
    if cfg.get("no_suppress"):
        return issues, []

    elements = snapshot.get("elements", [])
    by_selector: Dict[str, Dict[str, Any]] = {str(e.get("selector", "")): e for e in elements}

    kept: List[rep_mod.Issue] = []
    suppressed: List[Dict[str, Any]] = []

    for issue in issues:
        if issue.type == "suppression-invalid":
            kept.append(issue)
            continue

        el = by_selector.get(issue.selector)
        matched_reason: Optional[str] = None
        matched_source = ""

        if el is not None:
            # Check element and its ancestors for inline data-uiqa-ignore matching issue.type.
            cur: Optional[Dict[str, Any]] = el
            while cur is not None:
                key = (issue.type, int(cur.get("index", -1)))
                if key in inline_map:
                    matched_reason = inline_map[key]
                    matched_source = "inline"
                    break
                p_idx = cur.get("parent_index")
                cur = elements[p_idx] if p_idx is not None and 0 <= p_idx < len(elements) else None

        if matched_reason is None:
            for rule in config_ignores:
                if rule["type"] == issue.type and _selector_matches_rule(rule["selector"], issue.selector, el):
                    matched_reason = rule["reason"]
                    matched_source = "config"
                    break

        if matched_reason is not None:
            suppressed.append(
                {
                    "type": issue.type,
                    "severity": issue.severity,
                    "selector": issue.selector,
                    "viewport": issue.viewport,
                    "scheme": issue.scheme,
                    "reason": matched_reason,
                    "source": matched_source,
                }
            )
        else:
            kept.append(issue)

    return kept, suppressed


# ---------------------------------------------------------------------------
# Batch 1 Analyzers: Overflow, Masked Overflow, Clipping, Overlap, Occlusion,
# Tap Targets, Viewport Meta
# ---------------------------------------------------------------------------

def check_overflow(snapshot: Dict[str, Any], cfg: Dict[str, Any]) -> List[rep_mod.Issue]:
    """Detect horizontal overflow (`page-overflow-x`) or hidden overflow clipping (`masked-overflow-x`)."""
    doc = snapshot.get("document", {})
    th = cfg["thresholds"]
    tol = float(th["overflow_tolerance_px"])
    max_offenders = int(th["overflow_max_offenders"])
    vp = _vp_label(snapshot)
    scheme = str(snapshot.get("scheme", "light"))

    client_w = float(doc.get("client_width", 0.0))
    scroll_w = float(doc.get("scroll_width", 0.0))
    body_scroll_w = float(doc.get("body_scroll_width", scroll_w))
    html_ox = str(doc.get("html_overflow_x", "visible")).lower()
    body_ox = str(doc.get("body_overflow_x", "visible")).lower()
    masks_x = html_ox in ("hidden", "clip") or body_ox in ("hidden", "clip")

    if client_w <= 0:
        return []

    elements = snapshot.get("elements", [])
    def _inside_fixed(el_item: Dict[str, Any]) -> bool:
        cur: Optional[Dict[str, Any]] = el_item
        while cur is not None:
            if cur.get("style", {}).get("position") == "fixed":
                return True
            p_idx = cur.get("parent_index")
            cur = elements[p_idx] if p_idx is not None and 0 <= p_idx < len(elements) else None
        return False

    offenders: List[Tuple[float, float, Dict[str, Any]]] = []
    for el in elements:
        if not el.get("visible") or el.get("sr_only"):
            continue
        tag = el.get("tag", "")
        if tag in ("html", "body"):
            continue
        style = el.get("style", {})
        if _inside_fixed(el):
            continue
        if style.get("has_scrollable_x_ancestor"):
            vis = _visible_rect_on_page(el)
            left_edge = float(vis["x"])
            right_edge = float(vis["x"]) + float(vis["width"])
        else:
            r = el.get("rect") or {}
            left_edge = float(r.get("x", 0.0))
            right_edge = left_edge + float(r.get("width", 0.0))
            if style.get("overflow_x") in ("auto", "scroll") and right_edge <= client_w + tol and left_edge >= -tol:
                continue

        overflow_right = max(0.0, right_edge - client_w)
        overflow_left = max(0.0, -left_edge)
        excess = max(overflow_right, overflow_left)
        if excess > tol:
            offenders.append((excess, right_edge if overflow_right >= overflow_left else left_edge, el))

    # Keep widest independent elements (skip descendants already contained in an equally-wide parent offender).
    offenders.sort(key=lambda pair: (-pair[0], int(pair[2].get("index", 0))))
    selected_indices: Set[int] = set()
    pruned: List[Tuple[float, float, Dict[str, Any]]] = []
    for excess, edge_val, el in offenders:
        idx = int(el.get("index", 0))
        parent_covered = False
        cur_p = el.get("parent_index")
        while cur_p is not None and 0 <= cur_p < len(elements):
            if cur_p in selected_indices:
                parent_covered = True
                break
            cur_p = elements[cur_p].get("parent_index")
        if not parent_covered:
            selected_indices.add(idx)
            pruned.append((excess, edge_val, el))
        if len(pruned) >= max_offenders:
            break

    issues: List[rep_mod.Issue] = []
    has_left_clip = any(float((p[2].get("rect") or {}).get("x", 0.0)) < -tol and not p[2].get("style", {}).get("has_scrollable_x_ancestor") for p in pruned)

    if masks_x or (has_left_clip and scroll_w <= client_w + tol):
        max_right = max([body_scroll_w] + [client_w + p[0] for p in pruned])
        if pruned or body_scroll_w > client_w + tol:
            sev, conf = _rule_meta(cfg, "masked-overflow-x")
            primary = pruned[0][2] if pruned else None
            offender_list = [
                f"{e['selector']} ({round(edge, 1)}px)" for _, edge, e in pruned
            ]
            cause_desc = (
                f"Page sets overflow-x: {html_ox if html_ox in ('hidden', 'clip') else body_ox} "
                if masks_x
                else "Element overflows off the unreachable left viewport edge "
            )
            issues.append(
                rep_mod.Issue(
                    type="masked-overflow-x",
                    severity=sev,
                    confidence=conf,
                    viewport=vp,
                    scheme=scheme,
                    selector=primary["selector"] if primary else "body",
                    text_snippet=primary.get("text_snippet", "") if primary else "",
                    rect=primary.get("rect") if primary else None,
                    measured={"max_content_right": round(max_right, 1), "viewport_width": round(client_w, 1), "offenders": offender_list},
                    threshold=round(client_w + tol, 1),
                    message=(
                        f"{cause_desc}while content extends beyond the {int(client_w)}px viewport, cutting off content."
                    ),
                    fix_hint=(
                        "Remove overflow-x: hidden/clip from html/body and fix the wide/negative-offset element(s) "
                        "(e.g. max-width: 100%, min-width: 0 on flex/grid items, or overflow-x: auto around wide tables)."
                    ),
                    reference="WCAG 1.4.10",
                    document_order=int(primary.get("index", 0)) if primary else 0,
                )
            )
        return issues

    if scroll_w > client_w + tol:
        sev, conf = _rule_meta(cfg, "page-overflow-x")
        primary = pruned[0][2] if pruned else None
        offender_list = [f"{e['selector']} ({round(edge, 1)}px)" for _, edge, e in pruned]
        offender_summary = f" Offenders: {', '.join(offender_list)}." if offender_list else ""
        issues.append(
            rep_mod.Issue(
                type="page-overflow-x",
                severity=sev,
                confidence=conf,
                viewport=vp,
                scheme=scheme,
                selector=primary["selector"] if primary else "html",
                text_snippet=primary.get("text_snippet", "") if primary else "",
                rect=primary.get("rect") if primary else None,
                measured={"scroll_width": round(scroll_w, 1), "client_width": round(client_w, 1), "offenders": offender_list},
                threshold=round(client_w + tol, 1),
                message=(
                    f"Page scrolls horizontally: scrollWidth {int(round(scroll_w))}px > "
                    f"clientWidth {int(round(client_w))}px.{offender_summary}"
                ),
                fix_hint=(
                    "Make wide elements fit the viewport (max-width: 100%, min-width: 0 on flex/grid children, "
                    "or wrap wide tables in an overflow-x: auto container)."
                ),
                reference="WCAG 1.4.10",
                document_order=int(primary.get("index", 0)) if primary else 0,
            )
        )
    return issues


def check_content_clipped(snapshot: Dict[str, Any], cfg: Dict[str, Any]) -> List[rep_mod.Issue]:
    """Detect text lines sticking out of hidden/clip containers (`content-clipped` or `text-truncated`)."""
    th = cfg["thresholds"]
    max_clip_ratio = float(th["clip_area_ratio"])
    vp = _vp_label(snapshot)
    scheme = str(snapshot.get("scheme", "light"))
    issues: List[rep_mod.Issue] = []

    for el in snapshot.get("elements", []):
        if not el.get("visible") or el.get("sr_only") or el.get("char_count", 0) <= 0:
            continue
        style = el.get("style", {})
        if style.get("has_scrollable_x_ancestor"):
            continue
        eff_clip = _effective_clip_for_element(el)
        if eff_clip is None:
            continue

        line_rects = el.get("text_line_rects", [])
        if not line_rects:
            continue

        worst_ratio = 0.0
        for lr in line_rects:
            area = _rect_area(lr)
            if area <= 0.5:
                continue
            inter = _intersect_rects(lr, eff_clip)
            inter_area = _rect_area(inter) if inter else 0.0
            clipped_frac = max(0.0, (area - inter_area) / area)
            if clipped_frac > worst_ratio:
                worst_ratio = clipped_frac

        is_ellipsis = (
            style.get("text_overflow") == "ellipsis"
            and style.get("white_space") in ("nowrap", "pre")
            and (style.get("overflow_x") in ("hidden", "clip") or el.get("clip_rect") is not None)
        )
        # Also detect intentional ellipsis when scrollWidth exceeds clientWidth even if Range collapsed.
        ellipsis_overflow = is_ellipsis and float(el.get("scroll_width", 0)) > float(el.get("client_width", 0)) + 1.0

        if worst_ratio > max_clip_ratio or ellipsis_overflow:
            if is_ellipsis:
                sev, conf = _rule_meta(cfg, "text-truncated")
                issues.append(
                    rep_mod.Issue(
                        type="text-truncated",
                        severity=sev,
                        confidence=conf,
                        viewport=vp,
                        scheme=scheme,
                        selector=str(el["selector"]),
                        text_snippet=str(el.get("text_snippet", "")),
                        rect=el.get("rect"),
                        measured=round(worst_ratio * 100.0, 1) if worst_ratio > 0 else "ellipsis",
                        threshold=f"{round(max_clip_ratio * 100, 1)}%",
                        message="Text is intentionally truncated with text-overflow: ellipsis.",
                        fix_hint="Verify full text is reachable (e.g. tooltip, wrapping on mobile, or detail view).",
                        document_order=int(el.get("index", 0)),
                    )
                )
            else:
                sev, conf = _rule_meta(cfg, "content-clipped")
                issues.append(
                    rep_mod.Issue(
                        type="content-clipped",
                        severity=sev,
                        confidence=conf,
                        viewport=vp,
                        scheme=scheme,
                        selector=str(el["selector"]),
                        text_snippet=str(el.get("text_snippet", "")),
                        rect=el.get("rect"),
                        measured=f"{round(worst_ratio * 100.0, 1)}% clipped",
                        threshold=f"<= {round(max_clip_ratio * 100.0, 1)}%",
                        message=f"Text extends past its overflow-clipped container ({round(worst_ratio * 100.0, 1)}% clipped).",
                        fix_hint="Replace fixed height/overflow: hidden with min-height, allow text wrapping, or add overflow-wrap: anywhere.",
                        document_order=int(el.get("index", 0)),
                    )
                )
    return issues


def check_text_overlap(snapshot: Dict[str, Any], cfg: Dict[str, Any]) -> List[rep_mod.Issue]:
    """Detect overlapping text line rects from different elements using 100px spatial buckets."""
    th = cfg["thresholds"]
    err_ratio = float(th["overlap_error_ratio"])
    min_area = float(th["overlap_min_area_px"])
    vp = _vp_label(snapshot)
    scheme = str(snapshot.get("scheme", "light"))

    # Track nearest fixed/sticky ancestor with a visible background so opaque fixed bars
    # floating over scrolling flow text are not falsely flagged as text-on-text overlap.
    elements_all = snapshot.get("elements", [])

    def _opaque_fixed_ancestor(el_item: Dict[str, Any]) -> Optional[int]:
        cur: Optional[Dict[str, Any]] = el_item
        while cur is not None:
            pos = cur.get("style", {}).get("position", "static")
            if pos in ("fixed", "sticky") and cur.get("style", {}).get("has_visible_background"):
                return int(cur.get("index", -1))
            p_idx = cur.get("parent_index")
            cur = elements_all[p_idx] if p_idx is not None and 0 <= p_idx < len(elements_all) else None
        return None

    # Gather clipped-to-visible text line boxes keyed by element.
    boxes: List[Tuple[int, Dict[str, Any], Dict[str, float], Optional[int]]] = []
    for el in elements_all:
        if not el.get("visible") or el.get("sr_only") or el.get("char_count", 0) <= 0:
            continue
        eff_clip = _effective_clip_for_element(el)
        idx = int(el.get("index", 0))
        fixed_anc = _opaque_fixed_ancestor(el)
        for lr in el.get("text_line_rects", []):
            vis_lr = _intersect_rects(lr, eff_clip) if eff_clip is not None else lr
            if vis_lr is None or _rect_area(vis_lr) < 2.0:
                continue
            boxes.append((idx, el, vis_lr, fixed_anc))

    bucket_size = 100.0
    buckets: Dict[Tuple[int, int], List[int]] = {}
    for b_idx, (_, _, r, _) in enumerate(boxes):
        x0 = int(math.floor(r["x"] / bucket_size))
        y0 = int(math.floor(r["y"] / bucket_size))
        x1 = int(math.floor((r["x"] + r["width"]) / bucket_size))
        y1 = int(math.floor((r["y"] + r["height"]) / bucket_size))
        for bx in range(x0, x1 + 1):
            for by in range(y0, y1 + 1):
                buckets.setdefault((bx, by), []).append(b_idx)

    seen_pairs: Set[Tuple[int, int]] = set()
    worst_per_pair: Dict[Tuple[int, int], Tuple[float, Dict[str, Any], Dict[str, Any], Dict[str, float]]] = {}

    for idxs in buckets.values():
        if len(idxs) < 2:
            continue
        for i in range(len(idxs)):
            a_pos = idxs[i]
            el_a_idx, el_a, ra, fixed_a = boxes[a_pos]
            for j in range(i + 1, len(idxs)):
                b_pos = idxs[j]
                el_b_idx, el_b, rb, fixed_b = boxes[b_pos]
                if el_a_idx == el_b_idx:
                    continue
                if fixed_a != fixed_b:
                    continue
                pair_key = (min(el_a_idx, el_b_idx), max(el_a_idx, el_b_idx))
                if pair_key in seen_pairs and pair_key not in worst_per_pair:
                    continue
                inter = _intersect_rects(ra, rb)
                if inter is None:
                    continue
                inter_area = _rect_area(inter)
                if inter_area < min_area:
                    continue
                # Require meaningful overlap on both axes (> 2px) to avoid font leading micro-touches.
                if inter["width"] <= 2.0 or inter["height"] <= 2.0:
                    continue
                smaller = min(_rect_area(ra), _rect_area(rb))
                if smaller <= 0:
                    continue
                ratio = inter_area / smaller
                if ratio < 0.02:
                    continue
                seen_pairs.add(pair_key)
                prev = worst_per_pair.get(pair_key)
                if prev is None or ratio > prev[0]:
                    # Report on the later element in DOM order (or first if clearer).
                    later = el_b if el_b_idx > el_a_idx else el_a
                    other = el_a if later is el_b else el_b
                    worst_per_pair[pair_key] = (ratio, later, other, inter)

    issues: List[rep_mod.Issue] = []
    for pair_key in sorted(worst_per_pair.keys()):
        ratio, target_el, other_el, inter = worst_per_pair[pair_key]
        sev_override = "error" if ratio >= err_ratio else "warning"
        sev, conf = _rule_meta(cfg, "text-overlap", severity_override=sev_override)
        issues.append(
            rep_mod.Issue(
                type="text-overlap",
                severity=sev,
                confidence=conf,
                viewport=vp,
                scheme=scheme,
                selector=str(target_el["selector"]),
                text_snippet=str(target_el.get("text_snippet", "")),
                rect=target_el.get("rect"),
                measured=f"{round(ratio * 100.0, 1)}% overlap ({round(_rect_area(inter), 1)}px^2)",
                threshold=f"< {round(err_ratio * 100.0, 1)}% (error)",
                message=f"Text overlaps with {other_el['selector']} by {round(ratio * 100.0, 1)}% of the smaller line box.",
                fix_hint="Remove rigid heights, negative margins, or overlapping absolute positioning so text blocks flow cleanly.",
                document_order=int(target_el.get("index", 0)),
            )
        )
    return issues


def check_control_obscured(snapshot: Dict[str, Any], cfg: Dict[str, Any]) -> List[rep_mod.Issue]:
    """Detect interactive controls whose center point is covered by an unrelated element."""
    vp = _vp_label(snapshot)
    scheme = str(snapshot.get("scheme", "light"))
    elements = snapshot.get("elements", [])
    sev, conf = _rule_meta(cfg, "control-obscured")
    issues: List[rep_mod.Issue] = []

    for ht in snapshot.get("hit_tests", []):
        if ht.get("is_self_or_related", True):
            continue
        idx = int(ht.get("element_index", -1))
        el = elements[idx] if 0 <= idx < len(elements) else None
        if el is not None and (not el.get("visible") or el.get("disabled")):
            continue
        top_sel = str(ht.get("topmost_selector", "unknown"))
        sel = str(ht.get("selector", ""))
        issues.append(
            rep_mod.Issue(
                type="control-obscured",
                severity=sev,
                confidence=conf,
                viewport=vp,
                scheme=scheme,
                selector=sel,
                text_snippet=str(el.get("text_snippet", "")) if el else "",
                rect=el.get("rect") if el else None,
                measured=f"covered by {top_sel}",
                threshold="unobscured hit test at center",
                message=f"Control center is covered by {top_sel} and cannot be clicked cleanly.",
                fix_hint="Adjust z-index, layout spacing, or dismiss overlapping banners/overlays so the control is exposed.",
                document_order=idx if idx >= 0 else 0,
            )
        )
    return issues


def check_control_labels(snapshot: Dict[str, Any], cfg: Dict[str, Any]) -> List[rep_mod.Issue]:
    """Flag visible enabled interactive buttons/links lacking an accessible text label."""
    vp = _vp_label(snapshot)
    scheme = str(snapshot.get("scheme", "light"))
    sev, conf = _rule_meta(cfg, "control-no-label")
    issues: List[rep_mod.Issue] = []

    for el in snapshot.get("elements", []):
        if not el.get("visible") or el.get("sr_only") or el.get("disabled"):
            continue
        if el.get("has_accessible_name") is not False:
            continue
        r = el.get("rect") or {}
        if float(r.get("width", 0.0)) <= 0.0 or float(r.get("height", 0.0)) <= 0.0:
            continue
        issues.append(
            rep_mod.Issue(
                type="control-no-label",
                severity=sev,
                confidence=conf,
                viewport=vp,
                scheme=scheme,
                selector=str(el.get("selector", "")),
                text_snippet=str(el.get("text_snippet", "")),
                rect=r,
                measured="empty accessible name",
                threshold="visible text or non-empty aria-label / title",
                message="Interactive control has no visible text, aria-label, or title for screen readers.",
                fix_hint='Add clear button text or a descriptive aria-label (e.g. aria-label="Close dialog").',
                reference="WCAG 4.1.2",
                document_order=int(el.get("index", 0)),
            )
        )
    return issues


def _circle_intersects_rect(cx: float, cy: float, radius: float, rect: Dict[str, float]) -> bool:
    rx = float(rect["x"])
    ry = float(rect["y"])
    rw = float(rect["width"])
    rh = float(rect["height"])
    closest_x = max(rx, min(cx, rx + rw))
    closest_y = max(ry, min(cy, ry + rh))
    dx = cx - closest_x
    dy = cy - closest_y
    return (dx * dx + dy * dy) < (radius * radius - 1e-6)


def _passes_wcag_spacing_exception(
    target_idx: int,
    targets: Sequence[Tuple[int, Dict[str, Any]]],
    min_size: float = 24.0,
) -> bool:
    """Implement WCAG 2.2 SC 2.5.8 Target Size (Minimum) Spacing exception exactly.

    A 24px diameter circle (radius 12px) centered on the undersized target's bounding
    box must not intersect any other target's bounding box OR any other undersized
    target's 24px diameter circle.
    """
    radius = min_size / 2.0
    t_el = targets[target_idx][1]
    tr = t_el["rect"]
    cx = float(tr["x"]) + float(tr["width"]) / 2.0
    cy = float(tr["y"]) + float(tr["height"]) / 2.0

    for other_pos, (_, u_el) in enumerate(targets):
        if other_pos == target_idx:
            continue
        ur = u_el["rect"]
        uw = float(ur["width"])
        uh = float(ur["height"])
        if _circle_intersects_rect(cx, cy, radius, ur):
            return False
        if uw < min_size or uh < min_size:
            ucx = float(ur["x"]) + uw / 2.0
            ucy = float(ur["y"]) + uh / 2.0
            dx = cx - ucx
            dy = cy - ucy
            if (dx * dx + dy * dy) < (min_size * min_size - 1e-6):
                return False
    return True


def check_tap_targets(snapshot: Dict[str, Any], cfg: Dict[str, Any]) -> List[rep_mod.Issue]:
    """Check interactive tap-target sizes on touch viewports (width <= 1024)."""
    th = cfg["thresholds"]
    vp_info = snapshot.get("viewport", {})
    vp_width = float(vp_info.get("width", 0.0))
    if vp_width > float(th["touch_viewport_max_width"]):
        return []

    err_px = float(th["tap_target_error_px"])
    warn_px = float(th["tap_target_warning_px"])
    vp = _vp_label(snapshot)
    scheme = str(snapshot.get("scheme", "light"))

    targets: List[Tuple[int, Dict[str, Any]]] = []
    for el in snapshot.get("elements", []):
        if not el.get("interactive") or not el.get("visible") or el.get("sr_only") or el.get("disabled"):
            continue
        if el.get("inline_in_text"):
            continue
        r = el.get("rect") or {}
        if float(r.get("width", 0.0)) <= 0 or float(r.get("height", 0.0)) <= 0:
            continue
        targets.append((int(el.get("index", 0)), el))

    issues: List[rep_mod.Issue] = []
    for t_pos, (el_idx, el) in enumerate(targets):
        r = el["rect"]
        w = float(r["width"])
        h = float(r["height"])
        if w >= warn_px and h >= warn_px:
            continue

        below_24 = w < err_px or h < err_px
        spacing_ok = False
        if below_24:
            spacing_ok = _passes_wcag_spacing_exception(t_pos, targets, min_size=err_px)

        if below_24 and not spacing_ok:
            sev, conf = _rule_meta(cfg, "tap-target-small", severity_override="error")
            msg = f"Touch target is {round(w, 1)}x{round(h, 1)}px (< {int(err_px)}x{int(err_px)}px minimum without 24px spacing clearance)."
            thresh = f">= {int(err_px)}x{int(err_px)}px (recommended {int(warn_px)}x{int(warn_px)}px)"
        else:
            sev, conf = _rule_meta(cfg, "tap-target-small", severity_override="warning")
            extra = " (passes 24px spacing exception, but below 44px comfort target)" if below_24 else ""
            msg = f"Touch target is {round(w, 1)}x{round(h, 1)}px (< {int(warn_px)}x{int(warn_px)}px recommended){extra}."
            thresh = f">= {int(warn_px)}x{int(warn_px)}px"

        issues.append(
            rep_mod.Issue(
                type="tap-target-small",
                severity=sev,
                confidence=conf,
                viewport=vp,
                scheme=scheme,
                selector=str(el["selector"]),
                text_snippet=str(el.get("text_snippet", "")),
                rect=r,
                measured=f"{round(w, 1)}x{round(h, 1)}px",
                threshold=thresh,
                message=msg,
                fix_hint="Increase padding or min-width/min-height to at least 44x44px (minimum 24x24px with spacing).",
                reference="WCAG 2.5.8",
                document_order=el_idx,
            )
        )
    return issues


def check_viewport_meta(snapshot: Dict[str, Any], cfg: Dict[str, Any]) -> List[rep_mod.Issue]:
    """Flag missing or non-responsive viewport meta on mobile viewports."""
    th = cfg["thresholds"]
    vp_info = snapshot.get("viewport", {})
    doc = snapshot.get("document", {})
    emulated_w = float(vp_info.get("width", 0.0))
    if emulated_w <= 0 or emulated_w > float(th["mobile_viewport_max_width"]):
        return []

    meta_present = bool(doc.get("viewport_meta_present", False))
    meta_content = str(doc.get("viewport_meta_content", "")).lower()
    has_device_width = meta_present and ("device-width" in meta_content or "width=" not in meta_content)
    if has_device_width:
        return []

    inner_w = float(vp_info.get("inner_width", emulated_w))
    tol = float(th["viewport_meta_tolerance_px"])
    if inner_w > emulated_w + tol:
        sev, conf = _rule_meta(cfg, "viewport-meta-missing")
        return [
            rep_mod.Issue(
                type="viewport-meta-missing",
                severity=sev,
                confidence=conf,
                viewport=_vp_label(snapshot),
                scheme=str(snapshot.get("scheme", "light")),
                selector="head",
                text_snippet="",
                rect=None,
                measured=f"innerWidth={int(round(inner_w))}px",
                threshold=f"<= {int(round(emulated_w + tol))}px",
                message=f"Mobile viewport lays out as desktop ({int(round(inner_w))}px wide on a {int(round(emulated_w))}px screen).",
                fix_hint="Add <meta name=\"viewport\" content=\"width=device-width, initial-scale=1\"> inside <head>.",
                reference="WCAG 1.4.10",
                document_order=0,
            )
        ]
    return []


# ---------------------------------------------------------------------------
# Batch 2 Analyzers: Contrast, Typography, Spacing, Media, Fixed Bars,
# Runtime Events, Blank/Empty Regions, Focus
# ---------------------------------------------------------------------------

def check_contrast(snapshot: Dict[str, Any], cfg: Dict[str, Any]) -> List[rep_mod.Issue]:
    """Check WCAG 2.x text contrast (1.4.3) and flag indeterminate backgrounds."""
    th = cfg["thresholds"]
    normal_min = float(th["contrast_normal_min"])
    large_min = float(th["contrast_large_min"])
    err_below = float(th["contrast_error_below"])
    vp = _vp_label(snapshot)
    scheme = str(snapshot.get("scheme", "light"))
    doc = snapshot.get("document", {})
    root_cs = str(doc.get("root_color_scheme", "normal")).lower()
    # Browser default canvas is white unless color-scheme: dark is explicitly active.
    canvas_base = (18.0, 18.0, 18.0) if (scheme == "dark" and "dark" in root_cs) else (255.0, 255.0, 255.0)

    issues: List[rep_mod.Issue] = []
    for el in snapshot.get("elements", []):
        if not el.get("visible") or el.get("sr_only") or el.get("disabled"):
            continue
        if el.get("char_count", 0) <= 0 or not str(el.get("text_snippet", "")).strip():
            continue
        r = el.get("rect") or {}
        if float(r.get("width", 0.0)) <= 0 or float(r.get("height", 0.0)) <= 0:
            continue
        eff_op = float(el.get("effective_opacity", 1.0))
        if eff_op <= 0.01:
            continue

        if el.get("contrast_indeterminate"):
            sev, conf = _rule_meta(cfg, "contrast-indeterminate")
            reason = str(el.get("indeterminate_reason") or "background-image/gradient/blend/filter")
            issues.append(
                rep_mod.Issue(
                    type="contrast-indeterminate",
                    severity=sev,
                    confidence=conf,
                    viewport=vp,
                    scheme=scheme,
                    selector=str(el["selector"]),
                    text_snippet=str(el.get("text_snippet", "")),
                    rect=r,
                    measured=f"indeterminate ({reason})",
                    threshold="inspect screenshot manually",
                    message=f"Contrast cannot be computed reliably due to {reason}; inspect the screenshot visually.",
                    fix_hint="Verify text contrast visually on the rendered screenshot and add a solid/scrim backing if needed.",
                    reference="WCAG 1.4.3",
                    document_order=int(el.get("index", 0)),
                )
            )
            continue

        style = el.get("style", {})
        try:
            fg_raw = colorlib.parse_css_color(str(el.get("fg_color", "black")))
            layers = [colorlib.parse_css_color(str(c)) for c in el.get("bg_layers", [])]
        except colorlib.ColorError:
            continue

        bg_rgb = colorlib.composite_layers(layers, base=canvas_base)
        fg_alpha = fg_raw[3] * (eff_op if not style.get("has_visible_background") else 1.0)
        fg_rgb = colorlib.composite((fg_raw[0], fg_raw[1], fg_raw[2], fg_alpha), bg_rgb)

        ratio = colorlib.contrast_ratio(fg_rgb, bg_rgb)
        large = colorlib.is_large_text(float(style.get("font_size", 16.0)), style.get("font_weight", 400))
        required = large_min if large else normal_min

        if ratio < required:
            sev_override = "error" if ratio < err_below else "warning"
            sev, conf = _rule_meta(cfg, "low-contrast", severity_override=sev_override)
            fg_hex = colorlib.rgb_to_hex(fg_rgb)
            bg_hex = colorlib.rgb_to_hex(bg_rgb)
            try:
                sug_hex, sug_ratio = colorlib.suggest_foreground(fg_rgb, bg_rgb, required)
                sug_hint = f" Change foreground from {fg_hex} to {sug_hex} ({sug_ratio:.2f}:1) on {bg_hex}."
            except colorlib.ColorError:
                sug_hint = f" Darken or lighten foreground ({fg_hex}) relative to background ({bg_hex})."

            issues.append(
                rep_mod.Issue(
                    type="low-contrast",
                    severity=sev,
                    confidence=conf,
                    viewport=vp,
                    scheme=scheme,
                    selector=str(el["selector"]),
                    text_snippet=str(el.get("text_snippet", "")),
                    rect=r,
                    measured=f"{ratio:.2f}:1 ({fg_hex} on {bg_hex})",
                    threshold=f">= {required:.1f}:1 ({'large' if large else 'normal'} text)",
                    message=f"Text contrast {ratio:.2f}:1 is below the {required:.1f}:1 WCAG AA threshold.",
                    fix_hint=f"Measured contrast is {ratio:.2f}:1.{sug_hint}",
                    reference="WCAG 1.4.3",
                    document_order=int(el.get("index", 0)),
                )
            )
    return issues


def check_typography(snapshot: Dict[str, Any], cfg: Dict[str, Any]) -> List[rep_mod.Issue]:
    """Check font-too-small, line-too-long, line-too-short, and line-height-tight."""
    th = cfg["thresholds"]
    font_err = float(th["font_error_px"])
    font_warn = float(th["font_warning_px"])
    long_min_chars = int(th["line_long_min_chars"])
    long_max_cpl = float(th["line_long_max_cpl"])
    short_min_cpl = float(th["line_short_min_cpl"])
    lh_min_ratio = float(th["line_height_min_ratio"])

    vp = _vp_label(snapshot)
    scheme = str(snapshot.get("scheme", "light"))
    issues: List[rep_mod.Issue] = []

    heading_tags = {"h1", "h2", "h3", "h4", "h5", "h6"}
    for el in snapshot.get("elements", []):
        if not el.get("visible") or el.get("sr_only"):
            continue
        style = el.get("style", {})
        tag = str(el.get("tag", ""))
        r = el.get("rect") or {}
        if float(r.get("width", 0.0)) <= 0 or float(r.get("height", 0.0)) <= 0:
            continue

        # 1. font-too-small on visible direct text
        if el.get("char_count", 0) > 0 and str(el.get("text_snippet", "")).strip():
            fpx = float(style.get("font_size", 16.0))
            if fpx < font_warn:
                sev_override = "error" if fpx < font_err else "warning"
                sev, conf = _rule_meta(cfg, "font-too-small", severity_override=sev_override)
                issues.append(
                    rep_mod.Issue(
                        type="font-too-small",
                        severity=sev,
                        confidence=conf,
                        viewport=vp,
                        scheme=scheme,
                        selector=str(el["selector"]),
                        text_snippet=str(el.get("text_snippet", "")),
                        rect=r,
                        measured=f"{round(fpx, 1)}px",
                        threshold=f">= {int(font_warn)}px (error < {int(font_err)}px)",
                        message=f"Font size {round(fpx, 1)}px is hard to read.",
                        fix_hint=f"Increase font-size to at least {int(font_warn)}px (16px recommended for body text).",
                        document_order=int(el.get("index", 0)),
                    )
                )

        # 2. Measure and line-height checks on leaf text blocks
        if not el.get("is_leaf_text_block"):
            continue
        b_chars = int(el.get("block_char_count", 0))
        b_lines = int(el.get("block_line_count", 0))
        if b_chars <= 0 or b_lines <= 0:
            continue

        avg_cpl = b_chars / float(b_lines)
        if b_chars >= long_min_chars and avg_cpl > long_max_cpl:
            sev, conf = _rule_meta(cfg, "line-too-long")
            issues.append(
                rep_mod.Issue(
                    type="line-too-long",
                    severity=sev,
                    confidence=conf,
                    viewport=vp,
                    scheme=scheme,
                    selector=str(el["selector"]),
                    text_snippet=str(el.get("text_snippet", "")),
                    rect=r,
                    measured=f"{round(avg_cpl, 1)} chars/line ({b_chars} chars over {b_lines} lines)",
                    threshold=f"<= {int(long_max_cpl)} chars/line",
                    message=f"Lines average {round(avg_cpl, 1)} characters, making long reading uncomfortable.",
                    fix_hint="Constrain prose width with max-width: 65ch (or 70ch) so lines stay readable.",
                    document_order=int(el.get("index", 0)),
                )
            )
        elif tag not in heading_tags and tag not in ("td", "th") and b_lines >= 3 and b_chars >= 30 and avg_cpl < short_min_cpl:
            sev, conf = _rule_meta(cfg, "line-too-short")
            issues.append(
                rep_mod.Issue(
                    type="line-too-short",
                    severity=sev,
                    confidence=conf,
                    viewport=vp,
                    scheme=scheme,
                    selector=str(el["selector"]),
                    text_snippet=str(el.get("text_snippet", "")),
                    rect=r,
                    measured=f"{round(avg_cpl, 1)} chars/line ({b_lines} lines)",
                    threshold=f">= {int(short_min_cpl)} chars/line",
                    message=f"Multi-line text column averages only {round(avg_cpl, 1)} characters per line.",
                    fix_hint="Widen the container or stack columns on narrow viewports so prose flows naturally.",
                    document_order=int(el.get("index", 0)),
                )
            )

        if tag not in heading_tags and b_lines >= 2 and b_chars >= 40:
            fpx = float(style.get("font_size", 16.0))
            lh_px = float(style.get("line_height_px", fpx * 1.2))
            if fpx > 0 and lh_px < (lh_min_ratio * fpx - 0.05):
                ratio = lh_px / fpx
                sev, conf = _rule_meta(cfg, "line-height-tight")
                issues.append(
                    rep_mod.Issue(
                        type="line-height-tight",
                        severity=sev,
                        confidence=conf,
                        viewport=vp,
                        scheme=scheme,
                        selector=str(el["selector"]),
                        text_snippet=str(el.get("text_snippet", "")),
                        rect=r,
                        measured=f"{ratio:.2f}x ({round(lh_px, 1)}px / {round(fpx, 1)}px)",
                        threshold=f">= {lh_min_ratio:.2f}x",
                        message=f"Multi-line body text has tight line-height ({ratio:.2f}x font-size).",
                        fix_hint="Set line-height: 1.5 (or at least 1.25) on multi-line body text.",
                        document_order=int(el.get("index", 0)),
                    )
                )
    return issues


def check_spacing(snapshot: Dict[str, Any], cfg: Dict[str, Any]) -> List[rep_mod.Issue]:
    """Check cramped-padding, heading-proximity, and uneven-gaps."""
    th = cfg["thresholds"]
    pad_h_min = float(th["cramped_pad_h_min_px"])
    pad_h_em = float(th["cramped_pad_h_em"])
    pad_v_min = float(th["cramped_pad_v_min_px"])
    pad_v_em = float(th["cramped_pad_v_em"])
    heading_diff = float(th["heading_proximity_diff_px"])
    gap_diff = float(th["uneven_gaps_diff_px"])
    min_siblings = int(th["uneven_gaps_min_siblings"])

    vp = _vp_label(snapshot)
    scheme = str(snapshot.get("scheme", "light"))
    vp_info = snapshot.get("viewport", {})
    vp_w = float(vp_info.get("width", 1280.0))
    vp_h = float(vp_info.get("height", 800.0))
    elements = snapshot.get("elements", [])
    issues: List[rep_mod.Issue] = []

    # Map parent -> ordered child elements for descendant text lookup and sibling gap analysis.
    children_by_parent: Dict[int, List[Dict[str, Any]]] = {}
    for el in elements:
        p = el.get("parent_index")
        if p is not None:
            children_by_parent.setdefault(int(p), []).append(el)

    def _collect_text_boxes_without_subcard(container_idx: int) -> Tuple[List[Dict[str, float]], float]:
        """Collect visible/clipped text line rects inside container without descending into nested visual cards."""
        boxes: List[Dict[str, float]] = []
        max_font = 0.0
        queue = [container_idx]
        while queue:
            cur_idx = queue.pop(0)
            cur_el = elements[cur_idx]
            if not cur_el.get("visible") or cur_el.get("sr_only"):
                continue
            if cur_idx != container_idx:
                cs = cur_el.get("style", {})
                if cs.get("has_visible_background") or cs.get("has_visible_border"):
                    continue
            eff_clip = _effective_clip_for_element(cur_el)
            for lr in cur_el.get("text_line_rects", []):
                vis_lr = _intersect_rects(lr, eff_clip) if eff_clip is not None else lr
                if vis_lr is not None and _rect_area(vis_lr) > 0.5:
                    boxes.append(vis_lr)
            if cur_el.get("char_count", 0) > 0:
                max_font = max(max_font, float(cur_el.get("style", {}).get("font_size", 16.0)))
            for ch in children_by_parent.get(cur_idx, []):
                queue.append(int(ch["index"]))
        return boxes, max_font

    def _has_distinct_surface_or_border(el: Dict[str, Any]) -> bool:
        style = el.get("style", {})
        if style.get("has_visible_border"):
            return True
        if not style.get("has_visible_background"):
            return False
        if el.get("contrast_indeterminate"):
            return True
        p_idx = el.get("parent_index")
        if p_idx is None or p_idx < 0 or p_idx >= len(elements):
            return True
        try:
            self_bg = colorlib.composite_layers([colorlib.parse_css_color(c) for c in el.get("bg_layers", [])])
            parent_bg = colorlib.composite_layers([colorlib.parse_css_color(c) for c in elements[p_idx].get("bg_layers", [])])
            return colorlib.contrast_ratio(self_bg, parent_bg) > 1.05
        except colorlib.ColorError:
            return True

    # 1. cramped-padding
    skip_pad_tags = {"html", "body", "table", "thead", "tbody", "tfoot", "tr"}
    for el in elements:
        if not el.get("visible") or el.get("sr_only") or el.get("inline_in_text"):
            continue
        tag = str(el.get("tag", ""))
        if tag in skip_pad_tags:
            continue
        style = el.get("style", {})
        if not _has_distinct_surface_or_border(el):
            continue
        r = el.get("rect") or {}
        rw = float(r.get("width", 0.0))
        rh = float(r.get("height", 0.0))
        if rw <= 0 or rh <= 0:
            continue
        # Ignore full-bleed page wrappers that only supply page background without borders.
        frame_w = float(snapshot.get("document", {}).get("client_width") or vp_w)
        frame_h = float(snapshot.get("document", {}).get("client_height") or vp_h)
        if not style.get("has_visible_border") and rw >= frame_w * 0.98 and rh >= frame_h * 0.8:
            continue

        idx = int(el.get("index", 0))
        text_boxes, font_px = _collect_text_boxes_without_subcard(idx)
        if not text_boxes:
            continue
        if font_px <= 0:
            font_px = float(style.get("font_size", 16.0))

        inner_left = float(r["x"]) + float(style.get("border_left", 0.0))
        inner_right = float(r["x"]) + rw - float(style.get("border_right", 0.0))
        inner_top = float(r["y"]) + float(style.get("border_top", 0.0))
        inner_bottom = float(r["y"]) + rh - float(style.get("border_bottom", 0.0))

        t_left = min(float(b["x"]) for b in text_boxes)
        t_right = max(float(b["x"]) + float(b["width"]) for b in text_boxes)
        t_top = min(float(b["y"]) for b in text_boxes)
        t_bottom = max(float(b["y"]) + float(b["height"]) for b in text_boxes)

        req_h = max(pad_h_min, pad_h_em * font_px)
        req_v = max(pad_v_min, pad_v_em * font_px)

        gap_left = max(0.0, t_left - inner_left)
        gap_right = max(0.0, inner_right - t_right)
        gap_top = max(0.0, t_top - inner_top)
        gap_bottom = max(0.0, inner_bottom - t_bottom)

        min_h = min(gap_left, gap_right)
        min_v = min(gap_top, gap_bottom)
        if min_h < req_h - 0.5 or min_v < req_v - 0.5:
            sev, conf = _rule_meta(cfg, "cramped-padding")
            issues.append(
                rep_mod.Issue(
                    type="cramped-padding",
                    severity=sev,
                    confidence=conf,
                    viewport=vp,
                    scheme=scheme,
                    selector=str(el["selector"]),
                    text_snippet=str(el.get("text_snippet", "")),
                    rect=r,
                    measured=f"min clearance h={round(min_h, 1)}px, v={round(min_v, 1)}px",
                    threshold=f"h >= {round(req_h, 1)}px, v >= {round(req_v, 1)}px",
                    message=f"Text sits very close to container edges (horizontal {round(min_h, 1)}px, vertical {round(min_v, 1)}px).",
                    fix_hint=f"Increase padding so text has at least {round(req_h, 1)}px horizontal and {round(req_v, 1)}px vertical breathing room.",
                    document_order=idx,
                )
            )

    # 2. heading-proximity
    heading_tags = {"h1", "h2", "h3", "h4", "h5", "h6"}

    def _find_visible_sibling(start_idx: Optional[int], key: str) -> Optional[Dict[str, Any]]:
        cur = start_idx
        while cur is not None and 0 <= cur < len(elements):
            cand = elements[cur]
            cr = cand.get("rect") or {}
            cpos = cand.get("style", {}).get("position", "static")
            if (
                cand.get("visible")
                and not cand.get("sr_only")
                and cpos not in ("absolute", "fixed")
                and float(cr.get("width", 0.0)) > 0
                and float(cr.get("height", 0.0)) > 0
            ):
                return cand
            cur = cand.get(key)
        return None

    for el in elements:
        if str(el.get("tag", "")) not in heading_tags:
            continue
        if not el.get("visible") or el.get("sr_only"):
            continue
        if el.get("style", {}).get("position") in ("absolute", "fixed"):
            continue
        hr = el.get("rect") or {}
        if float(hr.get("height", 0.0)) <= 0:
            continue
        prev_el = _find_visible_sibling(el.get("prev_sibling_index"), "prev_sibling_index")
        next_el = _find_visible_sibling(el.get("next_sibling_index"), "next_sibling_index")
        if prev_el is None or next_el is None:
            continue
        pr = prev_el["rect"]
        nr = next_el["rect"]
        gap_above = float(hr["y"]) - (float(pr["y"]) + float(pr["height"]))
        gap_below = float(nr["y"]) - (float(hr["y"]) + float(hr["height"]))
        if gap_above < -2.0 or gap_below < -2.0:
            continue
        if gap_below - gap_above > heading_diff:
            sev, conf = _rule_meta(cfg, "heading-proximity")
            issues.append(
                rep_mod.Issue(
                    type="heading-proximity",
                    severity=sev,
                    confidence=conf,
                    viewport=vp,
                    scheme=scheme,
                    selector=str(el["selector"]),
                    text_snippet=str(el.get("text_snippet", "")),
                    rect=hr,
                    measured=f"gap_above={round(gap_above, 1)}px, gap_below={round(gap_below, 1)}px",
                    threshold=f"gap_below - gap_above <= {round(heading_diff, 1)}px",
                    message=(
                        f"Heading sits {round(gap_below - gap_above, 1)}px closer to the preceding block "
                        "than to the content it introduces."
                    ),
                    fix_hint="Increase top margin above the heading and reduce bottom margin so it visually groups with its following block.",
                    document_order=int(el.get("index", 0)),
                )
            )

    # 3. uneven-gaps across 3+ similar in-flow siblings along a single axis
    for parent_idx, kids in children_by_parent.items():
        if parent_idx < 0 or parent_idx >= len(elements):
            continue
        parent_el = elements[parent_idx]
        if parent_el.get("tag") in ("html", "head"):
            continue
        visible_kids = [
            k for k in kids
            if k.get("visible")
            and not k.get("sr_only")
            and k.get("style", {}).get("position") not in ("absolute", "fixed")
            and float((k.get("rect") or {}).get("width", 0.0)) > 0
            and float((k.get("rect") or {}).get("height", 0.0)) > 0
        ]
        if len(visible_kids) < min_siblings:
            continue

        by_tag: Dict[str, List[Dict[str, Any]]] = {}
        for k in visible_kids:
            by_tag.setdefault(str(k.get("tag", "")), []).append(k)

        for _, group in by_tag.items():
            if len(group) < min_siblings:
                continue
            # Check vertical stack (non-overlapping in Y, roughly aligned horizontally)
            vertical_gaps: List[float] = []
            is_vertical_stack = True
            for a, b in zip(group, group[1:]):
                ar, br = a["rect"], b["rect"]
                gap = float(br["y"]) - (float(ar["y"]) + float(ar["height"]))
                if gap < -1.0:
                    is_vertical_stack = False
                    break
                vertical_gaps.append(gap)

            gaps_to_check: Optional[List[float]] = None
            axis = ""
            if is_vertical_stack and len(vertical_gaps) >= min_siblings - 1:
                gaps_to_check = vertical_gaps
                axis = "vertical"
            else:
                # Check single-row horizontal sequence (same row, non-overlapping in X)
                row_ys = [float(k["rect"]["y"]) for k in group]
                if max(row_ys) - min(row_ys) <= 8.0:
                    horiz_gaps: List[float] = []
                    is_row = True
                    for a, b in zip(group, group[1:]):
                        ar, br = a["rect"], b["rect"]
                        gap = float(br["x"]) - (float(ar["x"]) + float(ar["width"]))
                        if gap < -1.0:
                            is_row = False
                            break
                        horiz_gaps.append(gap)
                    if is_row and len(horiz_gaps) >= min_siblings - 1:
                        gaps_to_check = horiz_gaps
                        axis = "horizontal"

            if gaps_to_check is not None:
                spread = max(gaps_to_check) - min(gaps_to_check)
                if spread >= gap_diff:
                    sev, conf = _rule_meta(cfg, "uneven-gaps")
                    issues.append(
                        rep_mod.Issue(
                            type="uneven-gaps",
                            severity=sev,
                            confidence=conf,
                            viewport=vp,
                            scheme=scheme,
                            selector=str(parent_el["selector"]),
                            text_snippet=str(parent_el.get("text_snippet", "")),
                            rect=parent_el.get("rect"),
                            measured=f"{axis} gaps {[round(g, 1) for g in gaps_to_check]} (spread {round(spread, 1)}px)",
                            threshold=f"spread < {round(gap_diff, 1)}px",
                            message=f"Similar sibling elements have uneven {axis} spacing (spread {round(spread, 1)}px).",
                            fix_hint="Use consistent flex/grid gap or uniform margins across sibling cards and list items.",
                            document_order=parent_idx,
                        )
                    )
                    break

    return issues


def check_images(snapshot: Dict[str, Any], cfg: Dict[str, Any]) -> List[rep_mod.Issue]:
    """Check image-broken, image-distorted, and image-missing-alt."""
    th = cfg["thresholds"]
    distort_thresh = float(th["image_distorted_ratio"])
    vp = _vp_label(snapshot)
    scheme = str(snapshot.get("scheme", "light"))
    issues: List[rep_mod.Issue] = []

    for el in snapshot.get("elements", []):
        img = el.get("image")
        if img is None:
            continue
        if not el.get("visible") or el.get("sr_only"):
            continue
        idx = int(el.get("index", 0))
        sel = str(el["selector"])
        r = el.get("rect")
        style = el.get("style", {})

        nat_w = int(img.get("naturalWidth", 0))
        nat_h = int(img.get("naturalHeight", 0))
        complete = bool(img.get("complete", False))

        if not complete or nat_w == 0:
            sev, conf = _rule_meta(cfg, "image-broken")
            issues.append(
                rep_mod.Issue(
                    type="image-broken",
                    severity=sev,
                    confidence=conf,
                    viewport=vp,
                    scheme=scheme,
                    selector=sel,
                    text_snippet=str(img.get("alt", "")),
                    rect=r,
                    measured=f"complete={complete}, naturalWidth={nat_w}",
                    threshold="complete=True and naturalWidth > 0",
                    message=f"Image failed to load (src={img.get('src', '')!r}).",
                    fix_hint="Verify the image file path/URL exists and returns a valid image asset.",
                    document_order=idx,
                )
            )
            continue

        ren_w = float(img.get("renderedWidth", 0.0))
        ren_h = float(img.get("renderedHeight", 0.0))
        obj_fit = str(style.get("object_fit", "fill")).lower()
        if nat_h > 0 and ren_w > 0 and ren_h > 0 and obj_fit == "fill":
            nat_ar = nat_w / float(nat_h)
            ren_ar = ren_w / ren_h
            rel_diff = abs(ren_ar - nat_ar) / nat_ar
            if rel_diff > distort_thresh:
                sev, conf = _rule_meta(cfg, "image-distorted")
                issues.append(
                    rep_mod.Issue(
                        type="image-distorted",
                        severity=sev,
                        confidence=conf,
                        viewport=vp,
                        scheme=scheme,
                        selector=sel,
                        text_snippet=str(img.get("alt", "")),
                        rect=r,
                        measured=f"rendered {round(ren_w)}x{round(ren_h)} (AR {ren_ar:.2f}) vs natural {nat_w}x{nat_h} (AR {nat_ar:.2f}, {round(rel_diff * 100, 1)}% diff)",
                        threshold=f"<= {round(distort_thresh * 100, 1)}% AR diff",
                        message=f"Image aspect ratio is distorted by {round(rel_diff * 100, 1)}% with object-fit: fill.",
                        fix_hint="Set height: auto (or width: auto) or apply object-fit: cover / contain instead of stretching.",
                        document_order=idx,
                    )
                )

        if not img.get("alt_present"):
            sev, conf = _rule_meta(cfg, "image-missing-alt")
            issues.append(
                rep_mod.Issue(
                    type="image-missing-alt",
                    severity=sev,
                    confidence=conf,
                    viewport=vp,
                    scheme=scheme,
                    selector=sel,
                    text_snippet="",
                    rect=r,
                    measured="alt attribute missing",
                    threshold="alt attribute present",
                    message="Image is missing an alt attribute.",
                    fix_hint="Add a descriptive alt='...' attribute, or alt='' if the image is purely decorative.",
                    document_order=idx,
                )
            )
    return issues


def check_fixed_bars(snapshot: Dict[str, Any], cfg: Dict[str, Any]) -> List[rep_mod.Issue]:
    """Check fixed-too-large and fixed-covers-content at bottom scroll."""
    th = cfg["thresholds"]
    max_ratio = float(th["fixed_max_height_ratio"])
    vp = _vp_label(snapshot)
    scheme = str(snapshot.get("scheme", "light"))
    elements = snapshot.get("elements", [])
    issues: List[rep_mod.Issue] = []

    for fe in snapshot.get("fixed_elements", []):
        hr = float(fe.get("height_ratio", 0.0))
        if hr > max_ratio:
            sev, conf = _rule_meta(cfg, "fixed-too-large")
            issues.append(
                rep_mod.Issue(
                    type="fixed-too-large",
                    severity=sev,
                    confidence=conf,
                    viewport=vp,
                    scheme=scheme,
                    selector=str(fe["selector"]),
                    text_snippet="",
                    rect=fe.get("rect"),
                    measured=f"{round(hr * 100.0, 1)}% of viewport height",
                    threshold=f"<= {round(max_ratio * 100.0, 1)}%",
                    message=f"Fixed/sticky element occupies {round(hr * 100.0, 1)}% of viewport height.",
                    fix_hint="Shrink the fixed/sticky bar height or unstick it on compact mobile viewports.",
                    document_order=int(fe.get("element_index", 0)),
                )
            )

    bottom = snapshot.get("bottom_scroll_state", {})
    reported_pairs: Set[Tuple[str, str]] = set()
    for chk in bottom.get("last10_checks", []):
        if not chk.get("covered_by_fixed"):
            continue
        el_sel = str(chk.get("selector", ""))
        cov_sel = str(chk.get("coverer_selector", ""))
        if (el_sel, cov_sel) in reported_pairs:
            continue
        reported_pairs.add((el_sel, cov_sel))
        idx = int(chk.get("element_index", 0))
        el = elements[idx] if 0 <= idx < len(elements) else None
        sev, conf = _rule_meta(cfg, "fixed-covers-content")
        issues.append(
            rep_mod.Issue(
                type="fixed-covers-content",
                severity=sev,
                confidence=conf,
                viewport=vp,
                scheme=scheme,
                selector=el_sel,
                text_snippet=str(chk.get("text_snippet", "")),
                rect=el.get("rect") if el else None,
                measured=f"covered at bottom scroll by {cov_sel}",
                threshold="unobstructed content at bottom scroll",
                message=f"Fixed/sticky element {cov_sel} covers {el_sel} even when scrolled to the bottom.",
                fix_hint="Add padding-bottom to body/main equal to the fixed bar's height (and scroll-padding-top for sticky headers).",
                document_order=idx,
            )
        )
    return issues


def check_runtime_events(snapshot: Dict[str, Any], cfg: Dict[str, Any]) -> List[rep_mod.Issue]:
    """Report de-duplicated console errors, page errors, failed requests (not ERR_ABORTED), and HTTP >= 400."""
    events = snapshot.get("events", {})
    vp = _vp_label(snapshot)
    scheme = str(snapshot.get("scheme", "light"))
    issues: List[rep_mod.Issue] = []

    def _group_counts(items: Sequence[Dict[str, Any]], key_fn: Any) -> Dict[Any, int]:
        counts: Dict[Any, int] = {}
        for item in items:
            k = key_fn(item)
            counts[k] = counts.get(k, 0) + 1
        return counts

    for text, count in _group_counts(events.get("console_errors", []), lambda x: str(x.get("text", ""))).items():
        sev, conf = _rule_meta(cfg, "console-error")
        issues.append(
            rep_mod.Issue(
                type="console-error",
                severity=sev,
                confidence=conf,
                viewport=vp,
                scheme=scheme,
                selector="window.console",
                text_snippet=text[:60],
                measured=f"{count} occurrence(s)",
                threshold="0 console errors",
                message=f"Console error ({count}x): {text[:160]}",
                fix_hint="Fix the JavaScript/resource error logged to the browser console.",
            )
        )

    for text, count in _group_counts(events.get("page_errors", []), lambda x: str(x.get("text", ""))).items():
        sev, conf = _rule_meta(cfg, "page-error")
        issues.append(
            rep_mod.Issue(
                type="page-error",
                severity=sev,
                confidence=conf,
                viewport=vp,
                scheme=scheme,
                selector="window",
                text_snippet=text[:60],
                measured=f"{count} occurrence(s)",
                threshold="0 uncaught page errors",
                message=f"Uncaught page error ({count}x): {text[:160]}",
                fix_hint="Fix the uncaught runtime exception in page scripts.",
            )
        )

    filtered_reqs = [
        r for r in events.get("request_failed", [])
        if "ERR_ABORTED" not in str(r.get("failure", ""))
    ]
    def _safe_event_target(raw_url: str) -> str:
        if raw_url.startswith("file://"):
            from urllib.parse import unquote, urlparse
            p_str = unquote(urlparse(raw_url).path)
            try:
                rel = Path(p_str).resolve().relative_to(Path.cwd().resolve()).as_posix()
                return rel
            except Exception:
                parts = [p for p in p_str.split("/") if p]
                return "/".join(parts[-2:]) if len(parts) >= 2 else (parts[-1] if parts else raw_url)
        return raw_url

    for (url, failure), count in _group_counts(
        filtered_reqs, lambda x: (str(x.get("url", "")), str(x.get("failure", "")))
    ).items():
        sev, conf = _rule_meta(cfg, "request-failed")
        safe_url = _safe_event_target(url)
        issues.append(
            rep_mod.Issue(
                type="request-failed",
                severity=sev,
                confidence=conf,
                viewport=vp,
                scheme=scheme,
                selector=safe_url[:80],
                text_snippet=failure[:60],
                measured=f"{count} failed request(s): {failure}",
                threshold="0 failed requests",
                message=f"Network request failed ({count}x): {safe_url} ({failure}).",
                fix_hint="Check the asset URL, local server path, or script import so the request succeeds.",
            )
        )

    for (url, status), count in _group_counts(
        events.get("http_errors", []), lambda x: (str(x.get("url", "")), int(x.get("status", 0)))
    ).items():
        sev, conf = _rule_meta(cfg, "http-error")
        safe_url = _safe_event_target(url)
        issues.append(
            rep_mod.Issue(
                type="http-error",
                severity=sev,
                confidence=conf,
                viewport=vp,
                scheme=scheme,
                selector=safe_url[:80],
                text_snippet=f"HTTP {status}",
                measured=f"HTTP {status} ({count}x)",
                threshold="HTTP status < 400",
                message=f"Resource returned HTTP {status} ({count}x): {safe_url}.",
                fix_hint="Fix the missing route or broken asset returning a 4xx/5xx status code.",
            )
        )
    return issues


def check_blank_and_empty_regions(snapshot: Dict[str, Any], cfg: Dict[str, Any]) -> List[rep_mod.Issue]:
    """Detect blank pages (`page-blank`) and tall full-width empty vertical bands (`large-empty-region`)."""
    th = cfg["thresholds"]
    min_chars = int(th["blank_min_text_chars"])
    min_empty_h = float(th["empty_region_min_height_px"])
    vp = _vp_label(snapshot)
    scheme = str(snapshot.get("scheme", "light"))

    total_chars = 0
    has_media_or_control = False
    media_tags = {"svg", "canvas", "video"}

    for el in snapshot.get("elements", []):
        if not el.get("visible") or el.get("sr_only"):
            continue
        total_chars += int(el.get("char_count", 0))
        tag = str(el.get("tag", ""))
        r = el.get("rect") or {}
        has_box = float(r.get("width", 0.0)) > 1.0 and float(r.get("height", 0.0)) > 1.0
        if tag == "img":
            img = el.get("image") or {}
            if img.get("complete") and int(img.get("naturalWidth", 0)) > 0 and has_box:
                has_media_or_control = True
        elif tag in media_tags and has_box:
            has_media_or_control = True
        elif el.get("interactive") and has_box:
            has_media_or_control = True

    def _has_frame_content(frames: Sequence[Dict[str, Any]]) -> bool:
        for fr in frames or ():
            if not isinstance(fr, dict) or not fr.get("accessible"):
                continue
            csnap = fr.get("snapshot")
            if not isinstance(csnap, dict):
                continue
            c_chars = 0
            for cel in csnap.get("elements", []):
                if not cel.get("visible") or cel.get("sr_only"):
                    continue
                c_chars += int(cel.get("char_count", 0))
                cr = cel.get("rect") or {}
                c_box = float(cr.get("width", 0.0)) > 1.0 and float(cr.get("height", 0.0)) > 1.0
                ctag = str(cel.get("tag", ""))
                if ctag == "img":
                    cimg = cel.get("image") or {}
                    if cimg.get("complete") and int(cimg.get("naturalWidth", 0)) > 0 and c_box:
                        return True
                elif (ctag in media_tags or cel.get("interactive")) and c_box:
                    return True
            if c_chars >= min_chars or _has_frame_content(csnap.get("frames") or []):
                return True
        return False

    if not has_media_or_control and _has_frame_content(snapshot.get("frames") or []):
        has_media_or_control = True

    issues: List[rep_mod.Issue] = []
    if total_chars < min_chars and not has_media_or_control:
        sev, conf = _rule_meta(cfg, "page-blank")
        issues.append(
            rep_mod.Issue(
                type="page-blank",
                severity=sev,
                confidence=conf,
                viewport=vp,
                scheme=scheme,
                selector="body",
                text_snippet="",
                measured=f"{total_chars} visible text chars, 0 media/controls",
                threshold=f">= {min_chars} chars or visible media/control",
                message=f"Page appears blank ({total_chars} visible characters and no visible images or controls).",
                fix_hint="Check script/CSS errors, hidden root containers, or rendering failures preventing visible output.",
            )
        )
        return issues

    grid = snapshot.get("coverage_grid", {})
    band_px = float(grid.get("band_px", 25.0))
    total_h = float(grid.get("total_height", 0.0))
    inner_h = float(snapshot.get("viewport", {}).get("inner_height", 0.0))
    doc = snapshot.get("document", {})
    meta_ok = bool(doc.get("viewport_meta_present", True))
    has_horiz_overflow = float(doc.get("scroll_width", 0.0)) > float(doc.get("client_width", 0.0)) + float(th["overflow_tolerance_px"])

    for band in grid.get("empty_bands", []):
        bh = float(band.get("height", 0.0))
        y0 = float(band.get("y_start", 0.0))
        y1 = float(band.get("y_end", 0.0))
        # Ignore empty space after the end of a short page that simply fits inside the viewport
        # (or mobile layout-viewport inflation caused by missing viewport meta / horizontal overflow).
        is_trailing = y1 >= total_h - band_px
        if is_trailing and (y1 <= inner_h + 2.0 or not meta_ok or has_horiz_overflow):
            continue
        if bh >= min_empty_h:
            sev, conf = _rule_meta(cfg, "large-empty-region")
            issues.append(
                rep_mod.Issue(
                    type="large-empty-region",
                    severity=sev,
                    confidence=conf,
                    viewport=vp,
                    scheme=scheme,
                    selector="body",
                    text_snippet="",
                    rect={"x": 0.0, "y": y0, "width": float(snapshot.get("document", {}).get("client_width", 320)), "height": bh},
                    measured=f"{round(bh, 1)}px empty band (y={int(y0)}..{int(y1)})",
                    threshold=f"< {int(min_empty_h)}px",
                    message=f"Full-width empty vertical gap of {round(bh, 1)}px detected between y={int(y0)} and y={int(y1)}.",
                    fix_hint="Inspect oversized min-height, spacers, or collapsed/invisible sections creating excessive vertical whitespace.",
                )
            )
    return issues


def check_focus_visibility(snapshot: Dict[str, Any], cfg: Dict[str, Any]) -> List[rep_mod.Issue]:
    """Flag focusable elements lacking visible outline/box-shadow change when probed with --check-focus."""
    checks = snapshot.get("focus_checks") or []
    if not checks:
        return []
    vp = _vp_label(snapshot)
    scheme = str(snapshot.get("scheme", "light"))
    sev, conf = _rule_meta(cfg, "focus-not-visible")
    issues: List[rep_mod.Issue] = []

    for chk in checks:
        if chk.get("has_visible_focus"):
            continue
        issues.append(
            rep_mod.Issue(
                type="focus-not-visible",
                severity=sev,
                confidence=conf,
                viewport=vp,
                scheme=scheme,
                selector=str(chk.get("selector", "")),
                text_snippet=str(chk.get("text_snippet", "")),
                rect=chk.get("rect"),
                measured=f"outline={chk.get('focused_outline')}, box-shadow={chk.get('focused_box_shadow')}",
                threshold="visible outline or box-shadow change on focus",
                message="Focusable control shows no visible focus indicator when tabbed to.",
                fix_hint="Do not remove outlines globally; add a distinct :focus-visible outline or ring box-shadow.",
                reference="WCAG 2.4.7",
            )
        )
    return issues


# ---------------------------------------------------------------------------
# Entry point
# ---------------------------------------------------------------------------

def _run_frame_analyzers(
    snapshot: Dict[str, Any],
    resolved_cfg: Dict[str, Any],
    *,
    embedded: bool,
) -> Tuple[List[rep_mod.Issue], List[Dict[str, Any]], List[Dict[str, Any]]]:
    """Run applicable analyzers and inline/local suppressions on a single document snapshot."""
    invalid_sup_issues, inline_map, config_ignores = _collect_suppressions(snapshot, resolved_cfg)

    raw_issues: List[rep_mod.Issue] = []
    raw_issues.extend(invalid_sup_issues)
    raw_issues.extend(check_overflow(snapshot, resolved_cfg))
    raw_issues.extend(check_content_clipped(snapshot, resolved_cfg))
    raw_issues.extend(check_text_overlap(snapshot, resolved_cfg))
    raw_issues.extend(check_control_obscured(snapshot, resolved_cfg))
    raw_issues.extend(check_control_labels(snapshot, resolved_cfg))
    raw_issues.extend(check_tap_targets(snapshot, resolved_cfg))
    if not embedded:
        raw_issues.extend(check_viewport_meta(snapshot, resolved_cfg))
    raw_issues.extend(check_contrast(snapshot, resolved_cfg))
    raw_issues.extend(check_typography(snapshot, resolved_cfg))
    raw_issues.extend(check_spacing(snapshot, resolved_cfg))
    raw_issues.extend(check_images(snapshot, resolved_cfg))
    if not embedded:
        raw_issues.extend(check_fixed_bars(snapshot, resolved_cfg))
        raw_issues.extend(check_runtime_events(snapshot, resolved_cfg))
        raw_issues.extend(check_blank_and_empty_regions(snapshot, resolved_cfg))
        raw_issues.extend(check_focus_visibility(snapshot, resolved_cfg))

    kept, suppressed = _apply_suppressions(raw_issues, snapshot, resolved_cfg, inline_map, config_ignores)
    return kept, suppressed, config_ignores


def _translate_rect_into_parent(
    rect: Optional[Dict[str, Any]],
    origin_x: float,
    origin_y: float,
    clip_box: Optional[Dict[str, float]],
) -> Optional[Dict[str, float]]:
    """Map an iframe-local document rect into top-level document coordinates clipped by ancestor frames."""
    if not isinstance(rect, dict):
        return None
    rw = float(rect.get("width", 0.0))
    rh = float(rect.get("height", 0.0))
    if rw <= 0.0 or rh <= 0.0:
        return None
    shifted = {
        "x": round(origin_x + float(rect.get("x", 0.0)), 2),
        "y": round(origin_y + float(rect.get("y", 0.0)), 2),
        "width": round(rw, 2),
        "height": round(rh, 2),
    }
    if clip_box is None:
        return shifted
    clipped = _intersect_rects(shifted, clip_box)
    if clipped is None or clipped["width"] <= 1.0 or clipped["height"] <= 1.0:
        return None
    return {
        "x": round(clipped["x"], 2),
        "y": round(clipped["y"], 2),
        "width": round(clipped["width"], 2),
        "height": round(clipped["height"], 2),
    }


def _matches_scoped_ignore(
    rule: Dict[str, Any],
    issue_type: str,
    full_selector: str,
    leaf_el: Optional[Dict[str, Any]],
) -> bool:
    """Match a frame-scoped config ignore rule such as '#frame >> .hint'."""
    if rule.get("type") != issue_type:
        return False
    rule_sel = str(rule.get("selector", ""))
    if ">>" not in rule_sel:
        return False
    rule_parts = [p.strip() for p in rule_sel.split(">>") if p.strip()]
    sel_parts = [p.strip() for p in full_selector.split(">>") if p.strip()]
    if len(rule_parts) != len(sel_parts) or not rule_parts:
        return False
    for idx, (r_seg, s_seg) in enumerate(zip(rule_parts, sel_parts)):
        el_arg = leaf_el if idx == len(rule_parts) - 1 else None
        if not _selector_matches_rule(r_seg, s_seg, el_arg):
            return False
    return True


def _analyze_child_frames(
    parent_snapshot: Dict[str, Any],
    resolved_cfg: Dict[str, Any],
    *,
    parent_vp_label: str,
    config_ignores: Sequence[Dict[str, Any]],
    frame_prefix: str = "",
    origin_x: float = 0.0,
    origin_y: float = 0.0,
    clip_box: Optional[Dict[str, float]] = None,
    order_offset: int = 100000,
) -> Tuple[List[rep_mod.Issue], List[Dict[str, Any]]]:
    """Recursively analyze same-origin iframe snapshots, prefixing selectors and mapping coords."""
    kept_all: List[rep_mod.Issue] = []
    sup_all: List[Dict[str, Any]] = []
    no_suppress = bool(resolved_cfg.get("no_suppress"))

    for frame_pos, frame_entry in enumerate(parent_snapshot.get("frames") or []):
        if not isinstance(frame_entry, dict) or not frame_entry.get("accessible"):
            continue
        child_snap = frame_entry.get("snapshot")
        if not isinstance(child_snap, dict):
            continue

        raw_frame_sel = str(frame_entry.get("frame_selector", "")).strip() or "iframe"
        full_frame_sel = f"{frame_prefix} >> {raw_frame_sel}" if frame_prefix else raw_frame_sel
        cr = frame_entry.get("content_rect") or frame_entry.get("frame_rect") or {}
        raw_vp_box = {
            "x": origin_x + float(cr.get("x", 0.0)),
            "y": origin_y + float(cr.get("y", 0.0)),
            "width": float(cr.get("width", 0.0)),
            "height": float(cr.get("height", 0.0)),
        }
        next_clip = _intersect_rects(clip_box, raw_vp_box) if clip_box is not None else raw_vp_box
        child_scroll_x = float(frame_entry.get("scroll_x", 0.0))
        child_scroll_y = float(frame_entry.get("scroll_y", 0.0))
        next_origin_x = raw_vp_box["x"] - child_scroll_x
        next_origin_y = raw_vp_box["y"] - child_scroll_y

        c_kept, c_sup, _ = _run_frame_analyzers(child_snap, resolved_cfg, embedded=True)
        child_by_sel: Dict[str, Dict[str, Any]] = {
            str(e.get("selector", "")): e for e in child_snap.get("elements", [])
        }
        frame_idx = int(frame_entry.get("frame_element_index", frame_pos))
        base_order = order_offset + frame_idx * 10000

        for sup_entry in c_sup:
            raw_sel = str(sup_entry.get("selector", ""))
            sup_copy = dict(sup_entry)
            sup_copy["viewport"] = parent_vp_label
            sup_copy["selector"] = f"{full_frame_sel} >> {raw_sel}" if raw_sel else full_frame_sel
            sup_all.append(sup_copy)

        for iss in c_kept:
            raw_sel = str(iss.selector)
            prefixed_sel = f"{full_frame_sel} >> {raw_sel}" if raw_sel else full_frame_sel
            leaf_el = child_by_sel.get(raw_sel)

            if not no_suppress and iss.type != "suppression-invalid":
                matched_rule = next(
                    (rule for rule in config_ignores if _matches_scoped_ignore(rule, iss.type, prefixed_sel, leaf_el)),
                    None,
                )
                if matched_rule is not None:
                    sup_all.append(
                        {
                            "type": iss.type,
                            "severity": iss.severity,
                            "selector": prefixed_sel,
                            "viewport": parent_vp_label,
                            "scheme": iss.scheme,
                            "reason": matched_rule["reason"],
                            "source": "config",
                        }
                    )
                    continue

            iss.viewport = parent_vp_label
            iss.selector = prefixed_sel
            iss.rect = _translate_rect_into_parent(iss.rect, next_origin_x, next_origin_y, next_clip)
            iss.document_order = base_order + int(iss.document_order)
            iss.fingerprint = rep_mod.make_fingerprint(iss.type, iss.selector, iss.viewport, iss.scheme)
            if isinstance(iss.measured, dict) and isinstance(iss.measured.get("offenders"), list):
                iss.measured = dict(iss.measured)
                iss.measured["offenders"] = [f"{full_frame_sel} >> {o}" for o in iss.measured["offenders"]]
            kept_all.append(iss)

        nested_kept, nested_sup = _analyze_child_frames(
            child_snap,
            resolved_cfg,
            parent_vp_label=parent_vp_label,
            config_ignores=config_ignores,
            frame_prefix=full_frame_sel,
            origin_x=next_origin_x,
            origin_y=next_origin_y,
            clip_box=next_clip,
            order_offset=base_order + 5000,
        )
        kept_all.extend(nested_kept)
        sup_all.extend(nested_sup)

    return kept_all, sup_all


def analyze(
    snapshot: Dict[str, Any],
    cfg: Optional[Dict[str, Any]] = None,
    *,
    return_suppressed: bool = False,
) -> Any:
    """Run all enabled analyzers on a single DOM snapshot (and any accessible iframes).

    Returns list[Issue] by default, or (list[Issue], list[suppressed_dict]) when
    return_suppressed=True.
    """
    resolved_cfg = cfg if cfg is not None else cfg_mod.default_config()
    kept, suppressed, config_ignores = _run_frame_analyzers(snapshot, resolved_cfg, embedded=False)

    if snapshot.get("frames"):
        child_kept, child_sup = _analyze_child_frames(
            snapshot,
            resolved_cfg,
            parent_vp_label=_vp_label(snapshot),
            config_ignores=config_ignores,
        )
        kept.extend(child_kept)
        suppressed.extend(child_sup)

    if return_suppressed:
        return kept, suppressed
    return kept


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="analyzers.py",
        description="Analyze a saved ui-visual-qa DOM snapshot JSON file offline (no browser required).",
        epilog=(
            "Examples:\n"
            "  python analyzers.py --snapshot tests/fixtures/snapshots/overflow_table.json\n"
            "  python analyzers.py --snapshot snap.json --no-suppress --json"
        ),
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    parser.add_argument("--snapshot", required=True, help="Path to snapshot JSON (or browser.py output JSON)")
    parser.add_argument("--config", help="Optional uiqa.config.json path")
    parser.add_argument("--no-suppress", action="store_true", help="Disable suppressions")
    parser.add_argument("--fail-on", default="error", choices=("error", "warning", "never"), help="Exit 1 threshold")
    parser.add_argument("--json", action="store_true", dest="as_json", help="Print full JSON report")
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    parser = _build_parser()
    args = parser.parse_args(argv)
    try:
        cfg = cfg_mod.load_config(args.config, no_suppress=args.no_suppress)
        raw = json.loads(Path(args.snapshot).read_text(encoding="utf-8"))
    except (cfg_mod.ConfigError, OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
        print(f"Error: {exc}\nSTATUS: ERROR", file=sys.stderr)
        return 2

    snapshots: List[Dict[str, Any]] = []
    if isinstance(raw, dict) and "runs" in raw:
        for run in raw.get("runs", []):
            if run.get("snapshot"):
                snapshots.append(run["snapshot"])
    elif isinstance(raw, dict) and "elements" in raw:
        snapshots.append(raw)
    else:
        print("Error: Input JSON is neither a snapshot nor a browser run bundle.\nSTATUS: ERROR", file=sys.stderr)
        return 2

    all_issues: List[rep_mod.Issue] = []
    all_suppressed: List[Dict[str, Any]] = []
    for snap in snapshots:
        kept, sup = analyze(snap, cfg, return_suppressed=True)
        all_issues.extend(kept)
        all_suppressed.extend(sup)

    rep = rep_mod.build_report(all_issues, all_suppressed, target=args.snapshot, no_suppress=args.no_suppress)
    if args.as_json:
        print(json.dumps(rep, indent=2))
    else:
        print(rep_mod.format_report_summary(rep))

    counts = rep["summary"]["counts_by_severity"]
    if args.fail_on == "error" and counts.get("error", 0) > 0:
        return 1
    if args.fail_on == "warning" and (counts.get("error", 0) > 0 or counts.get("warning", 0) > 0):
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
