#!/usr/bin/env python3
"""Playwright orchestration for ui-visual-qa: browser detection, snapshots, focus checks, and captures.

Launches Chromium (or Chrome/Edge fallback) once per audit, opens fresh contexts per
(viewport, scheme), runs the read-only DOM probe, collects console/network events,
and optionally captures fold + tiled screenshots.
"""

from __future__ import annotations

import argparse
import hashlib
import importlib.metadata
import json
import sys
import time
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Sequence, Tuple
from urllib.parse import urlparse

_HERE = str(Path(__file__).resolve().parent)
if _HERE not in sys.path:
    sys.path.insert(0, _HERE)

import config as cfg_mod  # noqa: E402

PROBE_JS_PATH = Path(__file__).resolve().parent / "probe.js"
INSTALL_GUIDANCE = (
    "Playwright or a Chromium browser binary is unavailable.\n"
    "Install commands (run with user approval):\n"
    "  python -m pip install playwright\n"
    "  python -m playwright install chromium"
)

ALLOWED_BROWSER_PREFS = ("auto", "chromium", "chrome", "msedge", "webkit")


class BrowserUnavailableError(RuntimeError):
    """Raised when Playwright or a Chromium/Chrome/Edge browser cannot be launched (exit 3)."""


class TargetError(ValueError):
    """Raised when a target URL or local path violates safety rules or does not exist."""


def _get_playwright_version() -> str:
    try:
        return importlib.metadata.version("playwright")
    except Exception:
        return "unknown"


def check_environment() -> Dict[str, Any]:
    """Inspect Python, Playwright package, and launchable browser availability without installing anything."""
    py_ver = f"{sys.version_info.major}.{sys.version_info.minor}.{sys.version_info.micro}"
    result: Dict[str, Any] = {
        "python_version": py_ver,
        "playwright_installed": False,
        "playwright_version": None,
        "browsers": {},
        "selected_browser": None,
        "install_commands": [
            "python -m pip install playwright",
            "python -m playwright install chromium",
        ],
    }
    try:
        from playwright.sync_api import sync_playwright  # type: ignore
    except ImportError:
        result["status"] = "ERROR"
        return result

    result["playwright_installed"] = True
    result["playwright_version"] = _get_playwright_version()

    try:
        with sync_playwright() as p:
            for name, kwargs in (
                ("chromium", {"headless": True}),
                ("chrome", {"channel": "chrome", "headless": True}),
                ("msedge", {"channel": "msedge", "headless": True}),
            ):
                try:
                    browser = p.chromium.launch(**kwargs)
                    ver = browser.version
                    browser.close()
                    result["browsers"][name] = {"available": True, "version": ver}
                    if result["selected_browser"] is None:
                        result["selected_browser"] = {"name": name, "version": ver}
                except Exception as exc:
                    result["browsers"][name] = {"available": False, "reason": str(exc).splitlines()[0]}
            try:
                wb = p.webkit.launch(headless=True)
                wver = wb.version
                wb.close()
                result["browsers"]["webkit"] = {"available": True, "version": wver}
            except Exception as exc:
                result["browsers"]["webkit"] = {"available": False, "reason": str(exc).splitlines()[0]}
    except Exception as exc:
        result["error"] = str(exc)

    result["status"] = "PASS" if result["selected_browser"] else "ERROR"
    return result


def validate_target_url(target: str, allow_external: bool = False) -> Tuple[str, str]:
    """Validate and resolve a local file/URL target. Returns (resolved_url, display_target)."""
    parsed = urlparse(target)
    if parsed.scheme in ("http", "https"):
        host = (parsed.hostname or "").lower()
        local_hosts = {"localhost", "127.0.0.1", "::1"}
        if host not in local_hosts and not allow_external:
            raise TargetError(
                f"External host {host!r} blocked by URL safety policy. "
                "Audit only local files/localhost, or pass --allow-external with explicit permission."
            )
        return target, target
    if parsed.scheme == "file":
        return target, target
    if parsed.scheme and len(parsed.scheme) > 1:
        raise TargetError(f"Unsupported URL scheme {parsed.scheme!r}")

    path = Path(target)
    if not path.exists():
        raise FileNotFoundError(f"Target path not found: {target}")
    resolved = path.resolve()
    try:
        rel = resolved.relative_to(Path.cwd().resolve()).as_posix()
    except ValueError:
        rel = path.name
    if resolved.is_dir():
        index_html = resolved / "index.html"
        if not index_html.is_file():
            raise FileNotFoundError(f"Directory {target!r} has no index.html")
        return index_html.as_uri(), rel
    return resolved.as_uri(), rel


def launch_browser(playwright_obj: Any, preference: str = "auto") -> Tuple[Any, Dict[str, str]]:
    """Launch bundled Chromium, then Google Chrome, then Microsoft Edge (or explicit choice including webkit)."""
    if preference not in ALLOWED_BROWSER_PREFS:
        raise ValueError(f"Invalid browser preference {preference!r}; expected one of {ALLOWED_BROWSER_PREFS}")

    if preference == "webkit":
        try:
            browser = playwright_obj.webkit.launch(headless=True)
            return browser, {
                "name": "webkit",
                "version": browser.version,
                "playwright_version": _get_playwright_version(),
            }
        except Exception as exc:
            raise BrowserUnavailableError(
                "Playwright WebKit browser is unavailable.\n"
                "Install command (run with user approval):\n"
                "  python -m playwright install webkit\n"
                f"Attempt: {str(exc).splitlines()[0]}"
            ) from exc

    order: List[Tuple[str, Dict[str, Any]]] = [
        ("chromium", {"headless": True}),
        ("chrome", {"channel": "chrome", "headless": True}),
        ("msedge", {"channel": "msedge", "headless": True}),
    ]
    if preference != "auto":
        order = [entry for entry in order if entry[0] == preference]

    errors: List[str] = []
    for name, kwargs in order:
        try:
            browser = playwright_obj.chromium.launch(**kwargs)
            return browser, {
                "name": name,
                "version": browser.version,
                "playwright_version": _get_playwright_version(),
            }
        except Exception as exc:
            errors.append(f"{name}: {str(exc).splitlines()[0]}")

    raise BrowserUnavailableError(f"{INSTALL_GUIDANCE}\nAttempts: {'; '.join(errors)}")


def sanitize_url_for_output(raw_url: str) -> str:
    """Convert local file:// URLs into relative paths so reports/snapshots leak no home directories."""
    if not raw_url.startswith("file://"):
        return raw_url
    from urllib.parse import unquote
    p_str = unquote(urlparse(raw_url).path)
    try:
        return Path(p_str).resolve().relative_to(Path.cwd().resolve()).as_posix()
    except Exception:
        parts = [p for p in p_str.split("/") if p]
        return "/".join(parts[-2:]) if len(parts) >= 2 else (parts[-1] if parts else raw_url)


def _sanitize_snapshot_tree(snap: Dict[str, Any]) -> None:
    """Recursively sanitize local file:// URLs across top-level and iframe snapshots."""
    snap["url"] = sanitize_url_for_output(str(snap.get("url", "")))
    for frame_entry in snap.get("frames") or ():
        if isinstance(frame_entry, dict) and isinstance(frame_entry.get("snapshot"), dict):
            _sanitize_snapshot_tree(frame_entry["snapshot"])


def compute_color_fingerprint(snapshot: Dict[str, Any]) -> str:
    """Compute a stable hash of computed foreground/background colors across elements and frames."""
    items: List[Any] = []

    def _collect(snap: Dict[str, Any], prefix: str = "") -> None:
        for el in snap.get("elements", []):
            if not el.get("visible"):
                continue
            sel = str(el.get("selector", ""))
            scoped = f"{prefix} >> {sel}" if prefix and sel else (sel or prefix)
            items.append((scoped, el.get("fg_color", ""), el.get("bg_layers", [])))
        for frame_entry in snap.get("frames") or ():
            if isinstance(frame_entry, dict) and frame_entry.get("accessible") and isinstance(frame_entry.get("snapshot"), dict):
                raw_fs = str(frame_entry.get("frame_selector", "")).strip() or "iframe"
                next_prefix = f"{prefix} >> {raw_fs}" if prefix else raw_fs
                _collect(frame_entry["snapshot"], next_prefix)

    _collect(snapshot)
    raw = json.dumps(items, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    return hashlib.sha256(raw).hexdigest()[:16]


def _perform_scroll_pass(page: Any, viewport_height: int) -> None:
    """Scroll down in steps and back to top to trigger lazy-loading images and elements."""
    scroll_height = page.evaluate("() => Math.max(document.documentElement.scrollHeight, document.body ? document.body.scrollHeight : 0)")
    step = max(200, min(int(viewport_height), 600))
    y = 0
    while y < scroll_height:
        y = min(scroll_height, y + step)
        page.evaluate("(pos) => window.scrollTo(0, pos)", y)
        page.wait_for_timeout(40)
    page.evaluate("() => window.scrollTo(0, 0)")
    page.wait_for_timeout(120)


def _run_focus_check(page: Any, max_tabs: int = 25, browser_name: str = "chromium") -> List[Dict[str, Any]]:
    """Tab through up to 25 focusable elements and check computed focus indicator changes."""
    findings: List[Dict[str, Any]] = []
    seen_selectors = set()
    # macOS WebKit only moves keyboard focus through buttons/links on Alt+Tab unless OS Full Keyboard Access is enabled.
    tab_key = "Alt+Tab" if browser_name == "webkit" and sys.platform == "darwin" else "Tab"
    page.evaluate("() => { if (document.activeElement && document.activeElement.blur) document.activeElement.blur(); }")

    for _ in range(max_tabs):
        # Capture active element's focused outline/boxShadow vs unfocused baseline after blurring briefly.
        page.keyboard.press(tab_key)
        page.wait_for_timeout(20)
        info = page.evaluate(
            """() => {
              const el = document.activeElement;
              if (!el || el === document.body || el === document.documentElement) return null;
              const r = el.getBoundingClientRect();
              if (r.width <= 0 || r.height <= 0) return null;
              const s = getComputedStyle(el);
              const tag = el.tagName.toLowerCase();
              const sel = el.id ? '#' + el.id : tag + (el.className && typeof el.className === 'string' && el.className.trim() ? '.' + el.className.trim().split(/\\s+/).slice(0, 2).join('.') : '');
              return {
                selector: sel,
                text: (el.textContent || '').replace(/\\s+/g, ' ').trim().slice(0, 60),
                rect: { x: r.left + window.scrollX, y: r.top + window.scrollY, width: r.width, height: r.height },
                outlineStyle: s.outlineStyle,
                outlineWidth: parseFloat(s.outlineWidth) || 0,
                outlineColor: s.outlineColor,
                boxShadow: s.boxShadow,
              };
            }"""
        )
        if not info:
            break
        sel = info["selector"]
        if sel in seen_selectors:
            break
        seen_selectors.add(sel)

        # Temporarily blur active element to measure unfocused baseline, then refocus to restore order.
        unfocused = page.evaluate(
            """() => {
              const el = document.activeElement;
              if (!el) return null;
              el.blur();
              const s = getComputedStyle(el);
              const res = {
                outlineStyle: s.outlineStyle,
                outlineWidth: parseFloat(s.outlineWidth) || 0,
                outlineColor: s.outlineColor,
                boxShadow: s.boxShadow,
              };
              el.focus({ preventScroll: true });
              return res;
            }"""
        )
        if unfocused is None:
            continue
        has_outline = info["outlineStyle"] != "none" and info["outlineWidth"] > 0 and (
            info["outlineWidth"] != unfocused["outlineWidth"]
            or info["outlineStyle"] != unfocused["outlineStyle"]
            or info["outlineColor"] != unfocused["outlineColor"]
        )
        has_shadow_change = info["boxShadow"] != "none" and info["boxShadow"] != unfocused["boxShadow"]
        findings.append(
            {
                "selector": sel,
                "text_snippet": info["text"],
                "rect": info["rect"],
                "has_visible_focus": bool(has_outline or has_shadow_change),
                "focused_outline": f"{info['outlineWidth']}px {info['outlineStyle']}",
                "focused_box_shadow": info["boxShadow"],
            }
        )
    return findings


def _execute_steps(page: Any, context: Any, steps: Sequence[Dict[str, Any]], timeout_ms: int) -> List[Dict[str, Any]]:
    """Execute declarative JSON step actions without arbitrary code evaluation."""
    if len(steps) > 50:
        raise ValueError(f"Steps list exceeds maximum of 50 steps (got {len(steps)})")
    checkpoints: List[Dict[str, Any]] = []
    for idx, step in enumerate(steps):
        action = step.get("action")
        name = str(step.get("name") or f"step-{idx + 1}-{action}")
        if action == "goto":
            page.goto(str(step["url"]), wait_until="load", timeout=timeout_ms)
        elif action == "click":
            page.locator(str(step["selector"])).first.click(timeout=timeout_ms)
        elif action == "fill":
            page.locator(str(step["selector"])).first.fill(str(step.get("value", "")), timeout=timeout_ms)
        elif action == "press":
            target_sel = step.get("selector")
            if target_sel:
                page.locator(str(target_sel)).first.press(str(step["key"]), timeout=timeout_ms)
            else:
                page.keyboard.press(str(step["key"]))
        elif action == "hover":
            page.locator(str(step["selector"])).first.hover(timeout=timeout_ms)
        elif action == "scroll":
            x = int(step.get("x", 0))
            y = int(step.get("y", 0))
            page.evaluate("([px, py]) => window.scrollTo(px, py)", [x, y])
        elif action == "wait_for":
            page.wait_for_selector(str(step["selector"]), timeout=timeout_ms)
        elif action == "wait_ms":
            ms = min(5000, max(0, int(step.get("ms", 250))))
            page.wait_for_timeout(ms)
        elif action == "set_scheme":
            scheme = str(step["scheme"]).lower()
            if scheme not in ("light", "dark"):
                raise ValueError(f"Invalid scheme in step {idx + 1}: {scheme!r}")
            page.emulate_media(color_scheme=scheme)
        else:
            raise ValueError(f"Unknown step action at index {idx}: {action!r}")

        if step.get("audit"):
            checkpoints.append({"step_index": idx, "name": name})
    return checkpoints


def capture_screenshots_for_run(
    page: Any,
    out_dir: Path,
    vp_name: str,
    scheme: str,
    tiles: int = 4,
    boxes: Optional[Sequence[Dict[str, Any]]] = None,
) -> List[Dict[str, Any]]:
    """Capture fold and tiled screenshots, optionally drawing numbered severity boxes."""
    out_dir.mkdir(parents=True, exist_ok=True)
    saved: List[Dict[str, Any]] = []
    safe_prefix = f"{vp_name}_{scheme}".replace("/", "_")

    if boxes:
        limited = list(boxes)[:30]
        page.evaluate(
            """(items) => {
              const old = document.getElementById('__uiqa_overlay__');
              if (old) old.remove();
              const root = document.createElement('div');
              root.id = '__uiqa_overlay__';
              root.style.cssText = 'position:absolute;left:0;top:0;width:100%;height:0;pointer-events:none;z-index:2147483647;';
              const colors = { error: '#dc2626', warning: '#d97706', info: '#2563eb' };
              for (const item of items) {
                const r = item.rect;
                if (!r || r.width <= 0 || r.height <= 0) continue;
                const color = colors[item.severity] || '#dc2626';
                const box = document.createElement('div');
                box.style.cssText = `position:absolute;left:${r.x}px;top:${r.y}px;width:${r.width}px;height:${r.height}px;border:2px solid ${color};box-sizing:border-box;background:transparent;pointer-events:none;`;
                const badge = document.createElement('span');
                badge.textContent = String(item.id || '');
                badge.style.cssText = `position:absolute;left:-2px;top:-18px;background:${color};color:#fff;font:bold 11px/16px monospace;padding:0 4px;border-radius:2px;white-space:nowrap;`;
                box.appendChild(badge);
                root.appendChild(box);
              }
              document.body ? document.body.appendChild(root) : document.documentElement.appendChild(root);
            }""",
            limited,
        )

    try:
        fold_path = out_dir / f"{safe_prefix}_fold.png"
        page.screenshot(path=str(fold_path), full_page=False, animations="disabled")
        saved.append(
            {
                "kind": "fold",
                "viewport": vp_name,
                "scheme": scheme,
                "path": f"screenshots/{fold_path.name}" if out_dir.name == "screenshots" else fold_path.name,
            }
        )

        if tiles > 0:
            dims = page.evaluate(
                "() => ({ w: window.innerWidth, h: window.innerHeight, sh: Math.max(document.documentElement.scrollHeight, document.body ? document.body.scrollHeight : 0) })"
            )
            vw = max(1, int(dims["w"]))
            vh = max(1, int(dims["h"]))
            sh = max(vh, int(dims["sh"]))
            if sh > vh + 20:
                tile_idx = 0
                y = 0
                while y < sh and tile_idx < tiles:
                    clip_h = min(vh, sh - y)
                    if clip_h <= 10:
                        break
                    tile_path = out_dir / f"{safe_prefix}_tile{tile_idx + 1}.png"
                    page.screenshot(
                        path=str(tile_path),
                        full_page=True,
                        clip={"x": 0, "y": y, "width": vw, "height": clip_h},
                        animations="disabled",
                    )
                    saved.append(
                        {
                            "kind": "tile",
                            "tile_index": tile_idx + 1,
                            "viewport": vp_name,
                            "scheme": scheme,
                            "path": f"screenshots/{tile_path.name}" if out_dir.name == "screenshots" else tile_path.name,
                        }
                    )
                    tile_idx += 1
                    y += vh
    finally:
        if boxes:
            page.evaluate("() => { const el = document.getElementById('__uiqa_overlay__'); if (el) el.remove(); }")

    return saved


def _apply_text_zoom(page: Any, text_zoom: float) -> None:
    """Scale root rem font-size across accessible frames when --text-zoom != 1.0."""
    if text_zoom == 1.0:
        return
    zoom_js = """(factor) => {
      const base = parseFloat(getComputedStyle(document.documentElement).fontSize) || 16;
      document.documentElement.style.fontSize = (base * factor) + 'px';
    }"""
    for frame in page.frames:
        try:
            frame.evaluate(zoom_js, float(text_zoom))
        except Exception:
            pass


def audit_url_in_browser(
    url: str,
    cfg: Dict[str, Any],
    *,
    browser_pref: str = "auto",
    dpr: float = 1.0,
    text_zoom: float = 1.0,
    timeout_s: float = 30.0,
    max_runtime_s: float = 180.0,
    settle_ms: int = 500,
    wait_selector: Optional[str] = None,
    max_elements: int = 6000,
    check_focus: bool = False,
    steps: Optional[Sequence[Dict[str, Any]]] = None,
    screenshots_dir: Optional[Path] = None,
    tiles: int = 4,
    annotation_provider: Optional[Callable[[Dict[str, Any]], Sequence[Dict[str, Any]]]] = None,
    post_probe_callback: Optional[Callable[[List[Dict[str, Any]]], Dict[str, Any]]] = None,
) -> Dict[str, Any]:
    """Run probe.js across all configured (viewport, scheme) pairs using one browser instance."""
    try:
        from playwright.sync_api import sync_playwright  # type: ignore
    except ImportError as exc:
        raise BrowserUnavailableError(INSTALL_GUIDANCE) from exc

    probe_source = PROBE_JS_PATH.read_text(encoding="utf-8")
    timeout_ms = int(max(1000, timeout_s * 1000))
    deadline = time.monotonic() + max_runtime_s

    runs: List[Dict[str, Any]] = []
    browser_info: Dict[str, str] = {"name": "none", "version": "n/a"}
    browser_launches = 0

    with sync_playwright() as p:
        browser, browser_info = launch_browser(p, preference=browser_pref)
        browser_launches = 1
        try:
            for vp in cfg["viewports"]:
                vp_w = int(vp["width"])
                vp_h = int(vp["height"])
                vp_name = f"{vp_w}x{vp_h}"
                is_mobile = vp_w <= int(cfg["thresholds"]["mobile_viewport_max_width"])
                has_touch = vp_w <= int(cfg["thresholds"]["touch_viewport_max_width"])

                for scheme in cfg["schemes"]:
                    if time.monotonic() > deadline:
                        runs.append(
                            {
                                "viewport": vp_name,
                                "scheme": scheme,
                                "error": f"Global --max-runtime ({max_runtime_s}s) exceeded before run started",
                                "snapshot": None,
                                "screenshots": [],
                            }
                        )
                        continue

                    context = None
                    run_record: Dict[str, Any] = {
                        "viewport": vp_name,
                        "scheme": scheme,
                        "error": None,
                        "snapshot": None,
                        "screenshots": [],
                        "color_fingerprint": "",
                    }
                    try:
                        context = browser.new_context(
                            viewport={"width": vp_w, "height": vp_h},
                            device_scale_factor=dpr,
                            color_scheme=scheme,
                            is_mobile=is_mobile,
                            has_touch=has_touch,
                        )
                        page = context.new_page()
                        page.set_default_timeout(timeout_ms)

                        events: Dict[str, List[Dict[str, Any]]] = {
                            "console_errors": [],
                            "page_errors": [],
                            "request_failed": [],
                            "http_errors": [],
                        }

                        def on_console(msg: Any) -> None:
                            if msg.type == "error":
                                events["console_errors"].append({"text": msg.text})

                        def on_pageerror(err: Any) -> None:
                            events["page_errors"].append({"text": str(err)})

                        def on_requestfailed(req: Any) -> None:
                            failure = req.failure or ""
                            if "ERR_ABORTED" in str(failure):
                                return
                            events["request_failed"].append({"url": req.url, "failure": str(failure)})

                        def on_response(resp: Any) -> None:
                            if resp.status >= 400:
                                events["http_errors"].append({"url": resp.url, "status": int(resp.status)})

                        page.on("console", on_console)
                        page.on("pageerror", on_pageerror)
                        page.on("requestfailed", on_requestfailed)
                        page.on("response", on_response)

                        page.goto(url, wait_until="load", timeout=timeout_ms)
                        if wait_selector:
                            page.wait_for_selector(wait_selector, timeout=timeout_ms)
                        _apply_text_zoom(page, text_zoom)
                        if settle_ms > 0:
                            page.wait_for_timeout(settle_ms)

                        _perform_scroll_pass(page, vp_h)

                        def collect_snap(label_suffix: str = "") -> Dict[str, Any]:
                            snap = page.evaluate(
                                f"({probe_source})",
                                {
                                    "maxElements": max_elements,
                                    "viewportName": vp_name,
                                    "viewportWidth": vp_w,
                                    "viewportHeight": vp_h,
                                    "scheme": scheme,
                                },
                            )
                            snap["events"] = {k: list(v) for k, v in events.items()}
                            for req_item in snap["events"].get("request_failed", []):
                                req_item["url"] = sanitize_url_for_output(str(req_item.get("url", "")))
                            for http_item in snap["events"].get("http_errors", []):
                                http_item["url"] = sanitize_url_for_output(str(http_item.get("url", "")))
                            _sanitize_snapshot_tree(snap)
                            snap["focus_checks"] = (
                                _run_focus_check(page, browser_name=browser_info.get("name", "chromium"))
                                if check_focus
                                else []
                            )
                            if label_suffix:
                                snap["step_label"] = label_suffix
                            return snap

                        snapshot = collect_snap()
                        run_record["snapshot"] = snapshot
                        run_record["color_fingerprint"] = compute_color_fingerprint(snapshot)

                        if screenshots_dir is not None and post_probe_callback is None:
                            boxes = annotation_provider(snapshot) if annotation_provider else None
                            run_record["screenshots"] = capture_screenshots_for_run(
                                page,
                                screenshots_dir,
                                vp_name,
                                scheme,
                                tiles=tiles,
                                boxes=boxes,
                            )

                        # Execute optional declarative steps and audit checkpoints.
                        if steps:
                            checkpoints = _execute_steps(page, context, steps, timeout_ms)
                            step_snaps = []
                            for cp in checkpoints:
                                cp_snap = collect_snap(cp["name"])
                                cp_shots = []
                                if screenshots_dir is not None:
                                    cp_boxes = annotation_provider(cp_snap) if annotation_provider else None
                                    cp_shots = capture_screenshots_for_run(
                                        page,
                                        screenshots_dir,
                                        f"{vp_name}_{cp['name']}",
                                        scheme,
                                        tiles=0,
                                        boxes=cp_boxes,
                                    )
                                step_snaps.append({"name": cp["name"], "snapshot": cp_snap, "screenshots": cp_shots})
                            run_record["step_snapshots"] = step_snaps

                    except Exception as exc:
                        run_record["error"] = str(exc).splitlines()[0]
                    finally:
                        if context is not None:
                            try:
                                context.close()
                            except Exception:
                                pass
                    runs.append(run_record)

            # Two-phase capture inside the SAME single browser launch so overlay box IDs
            # match the final cross-viewport merged report IDs (#1, #2, ...) exactly.
            if screenshots_dir is not None and post_probe_callback is not None:
                plan = post_probe_callback(runs)
                boxes_by_run = plan.get("boxes_by_run", {})
                skip_dark = bool(plan.get("dark_mode_no_difference", False))
                capture_keys = plan.get("capture_keys")
                for run_record in runs:
                    if run_record.get("error") or run_record.get("snapshot") is None:
                        continue
                    vp_name = run_record["viewport"]
                    scheme = run_record["scheme"]
                    if skip_dark and scheme == "dark":
                        continue
                    if capture_keys is not None and (vp_name, scheme) not in capture_keys:
                        continue
                    if time.monotonic() > deadline:
                        break
                    w_str, h_str = vp_name.split("x")
                    vp_w, vp_h = int(w_str), int(h_str)
                    is_mobile = vp_w <= int(cfg["thresholds"]["mobile_viewport_max_width"])
                    has_touch = vp_w <= int(cfg["thresholds"]["touch_viewport_max_width"])
                    context = None
                    try:
                        context = browser.new_context(
                            viewport={"width": vp_w, "height": vp_h},
                            device_scale_factor=dpr,
                            color_scheme=scheme,
                            is_mobile=is_mobile,
                            has_touch=has_touch,
                        )
                        page = context.new_page()
                        page.set_default_timeout(timeout_ms)
                        page.goto(url, wait_until="load", timeout=timeout_ms)
                        if wait_selector:
                            page.wait_for_selector(wait_selector, timeout=timeout_ms)
                        _apply_text_zoom(page, text_zoom)
                        if settle_ms > 0:
                            page.wait_for_timeout(min(settle_ms, 200))
                        _perform_scroll_pass(page, vp_h)
                        boxes = boxes_by_run.get((vp_name, scheme), [])
                        run_record["screenshots"] = capture_screenshots_for_run(
                            page,
                            screenshots_dir,
                            vp_name,
                            scheme,
                            tiles=tiles,
                            boxes=boxes,
                        )
                    except Exception:
                        pass
                    finally:
                        if context is not None:
                            try:
                                context.close()
                            except Exception:
                                pass
        finally:
            try:
                browser.close()
            except Exception:
                pass

    return {
        "browser": browser_info,
        "browser_launches": browser_launches,
        "runs": runs,
    }


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="browser.py",
        description="Run probe.js in Chromium across viewports and color schemes to dump DOM snapshots.",
        epilog=(
            "Examples:\n"
            "  python browser.py examples/demo-before.html --viewports 320x640,1280x800 --schemes light\n"
            "  python browser.py http://127.0.0.1:8000 --out uiqa-out/snap.json --json"
        ),
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    parser.add_argument("target", help="Local HTML file, directory (with index.html), or http://localhost URL")
    parser.add_argument("--viewports", help="Comma-separated WIDTHxHEIGHT list (default from config)")
    parser.add_argument("--schemes", help="Comma-separated light,dark list (default from config)")
    parser.add_argument("--out", help="Write full JSON output to this file path")
    parser.add_argument("--screenshots-dir", help="Optional folder to save fold/tile PNGs")
    parser.add_argument("--tiles", type=int, default=4, help="Max full-page tiles per run (default: 4)")
    parser.add_argument("--browser", default="auto", choices=ALLOWED_BROWSER_PREFS, help="Browser choice")
    parser.add_argument("--dpr", type=float, default=1.0, help="Device pixel ratio (default: 1)")
    parser.add_argument("--settle-ms", type=int, default=500, help="Post-load settle delay in ms (default: 500)")
    parser.add_argument("--wait-selector", help="Wait for CSS selector before probing")
    parser.add_argument("--max-elements", type=int, default=6000, help="DOM element cap (default: 6000)")
    parser.add_argument("--timeout", type=float, default=30.0, help="Per-page timeout seconds (default: 30)")
    parser.add_argument("--max-runtime", type=float, default=180.0, help="Overall audit cap seconds (default: 180)")
    parser.add_argument("--check-focus", action="store_true", help="Also probe keyboard Tab focus visibility")
    parser.add_argument("--allow-external", action="store_true", help="Allow non-local URLs")
    parser.add_argument("--json", action="store_true", dest="as_json", help="Print full JSON result")
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    parser = _build_parser()
    args = parser.parse_args(argv)
    try:
        cfg = cfg_mod.load_config()
        if args.viewports:
            cfg["viewports"] = cfg_mod.parse_viewports_arg(args.viewports)
        if args.schemes:
            cfg["schemes"] = cfg_mod.parse_schemes_arg(args.schemes)
        url, _ = validate_target_url(args.target, allow_external=args.allow_external)
    except (cfg_mod.ConfigError, TargetError) as exc:
        print(f"Error: {exc}\nSTATUS: ERROR", file=sys.stderr)
        return 2
    except FileNotFoundError as exc:
        print(f"Error: {exc}\nSTATUS: ERROR", file=sys.stderr)
        return 3

    try:
        shot_dir = Path(args.screenshots_dir) if args.screenshots_dir else None
        result = audit_url_in_browser(
            url,
            cfg,
            browser_pref=args.browser,
            dpr=args.dpr,
            timeout_s=args.timeout,
            max_runtime_s=args.max_runtime,
            settle_ms=args.settle_ms,
            wait_selector=args.wait_selector,
            max_elements=args.max_elements,
            check_focus=args.check_focus,
            screenshots_dir=shot_dir,
            tiles=args.tiles,
        )
    except BrowserUnavailableError as exc:
        print(f"{exc}\nSTATUS: ERROR", file=sys.stderr)
        return 3
    except Exception as exc:
        print(f"Browser execution error: {exc}\nSTATUS: ERROR", file=sys.stderr)
        return 3

    if args.out:
        out_path = Path(args.out)
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_text(json.dumps(result, indent=2), encoding="utf-8")

    failed_runs = [r for r in result["runs"] if r.get("error")]
    if args.as_json:
        print(json.dumps(result, indent=2))
    else:
        b = result["browser"]
        print(f"Browser: {b['name']} ({b['version']}) | Launches: {result['browser_launches']}")
        print(f"Runs completed: {len(result['runs']) - len(failed_runs)}/{len(result['runs'])}")
        for r in result["runs"][:10]:
            snap = r.get("snapshot") or {}
            el_count = len(snap.get("elements", []))
            status_txt = f"ERROR: {r['error']}" if r.get("error") else f"elements={el_count}, truncated={snap.get('truncated')}"
            print(f"  - {r['viewport']}/{r['scheme']}: {status_txt}")
        print(f"STATUS: {'FAIL' if failed_runs else 'PASS'}")
    return 1 if failed_runs else 0


if __name__ == "__main__":
    sys.exit(main())
