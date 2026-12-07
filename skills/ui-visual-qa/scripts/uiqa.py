#!/usr/bin/env python3
"""Main CLI entrypoint for ui-visual-qa: env, audit, compare, serve, and selftest."""

from __future__ import annotations

import argparse
import json
import sys
import tempfile
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Tuple
from urllib.parse import urlparse

_HERE = str(Path(__file__).resolve().parent)
if _HERE not in sys.path:
    sys.path.insert(0, _HERE)

import analyzers  # noqa: E402
import browser  # noqa: E402
import config as cfg_mod  # noqa: E402
import report as rep_mod  # noqa: E402
import serve as serve_mod  # noqa: E402

ALLOWED_STEP_ACTIONS = frozenset(
    {"goto", "click", "fill", "press", "hover", "scroll", "wait_for", "wait_ms", "set_scheme"}
)


class StepsError(ValueError):
    """Raised when a declarative steps JSON file fails validation (exit 2)."""


def load_and_validate_steps(steps_path: str | Path, *, allow_external: bool = False) -> List[Dict[str, Any]]:
    """Validate declarative JSON steps without executing arbitrary code (max 50 steps)."""
    path = Path(steps_path)
    if not path.is_file():
        raise StepsError(f"Steps file not found: {steps_path}")
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise StepsError(f"Invalid steps JSON in {steps_path}: {exc}") from exc

    if not isinstance(raw, list):
        raise StepsError("Steps file must be a JSON array of action objects")
    if len(raw) > 50:
        raise StepsError(f"Steps file exceeds 50-step limit (got {len(raw)})")

    validated: List[Dict[str, Any]] = []
    for idx, step in enumerate(raw):
        if not isinstance(step, dict):
            raise StepsError(f"steps[{idx}] must be an object")
        action = step.get("action")
        if not isinstance(action, str) or action not in ALLOWED_STEP_ACTIONS:
            raise StepsError(f"steps[{idx}].action {action!r} invalid; expected {sorted(ALLOWED_STEP_ACTIONS)}")

        if action == "goto":
            url = str(step.get("url", ""))
            if not url:
                raise StepsError(f"steps[{idx}] goto requires 'url'")
            parsed = urlparse(url)
            if parsed.scheme in ("http", "https"):
                host = (parsed.hostname or "").lower()
                if host not in {"localhost", "127.0.0.1", "::1"} and not allow_external:
                    raise StepsError(f"steps[{idx}] goto external host {host!r} blocked without --allow-external")
        elif action in ("click", "hover", "wait_for", "fill"):
            if not isinstance(step.get("selector"), str) or not step["selector"].strip():
                raise StepsError(f"steps[{idx}] {action} requires a non-empty 'selector'")
            if action == "fill" and not isinstance(step.get("value"), str):
                raise StepsError(f"steps[{idx}] fill requires string 'value'")
        elif action == "press":
            if not isinstance(step.get("key"), str) or not step["key"].strip():
                raise StepsError(f"steps[{idx}] press requires 'key'")
        elif action == "wait_ms":
            ms = step.get("ms")
            if not isinstance(ms, int) or isinstance(ms, bool) or ms < 0 or ms > 5000:
                raise StepsError(f"steps[{idx}] wait_ms requires integer 'ms' in 0..5000")
        elif action == "set_scheme":
            scheme = str(step.get("scheme", "")).lower()
            if scheme not in ("light", "dark"):
                raise StepsError(f"steps[{idx}] set_scheme requires 'light' or 'dark'")

        validated.append(dict(step))
    return validated


def _pick_top_screenshots(screenshots: Sequence[Dict[str, Any]], report_data: Dict[str, Any]) -> List[str]:
    """Select up to 3 most useful screenshots (narrowest fold, widest fold, dark or secondary)."""
    folds = [s for s in screenshots if s.get("kind") == "fold"]
    if not folds:
        return [str(s["path"]) for s in screenshots[:3]]

    def vp_width(sc: Dict[str, Any]) -> int:
        vp = str(sc.get("viewport", "0x0")).split("_")[0]
        try:
            return int(vp.split("x")[0])
        except ValueError:
            return 0

    chosen: List[str] = []
    light_folds = sorted([s for s in folds if s.get("scheme") == "light"], key=vp_width)
    dark_folds = sorted([s for s in folds if s.get("scheme") == "dark"], key=vp_width)

    if light_folds:
        chosen.append(str(light_folds[0]["path"]))
        if len(light_folds) > 1 and str(light_folds[-1]["path"]) not in chosen:
            chosen.append(str(light_folds[-1]["path"]))
    if dark_folds and not report_data.get("dark_mode_no_difference"):
        for df in dark_folds:
            if str(df["path"]) not in chosen:
                chosen.append(str(df["path"]))
                break
    for s in folds + list(screenshots):
        if len(chosen) >= 3:
            break
        if str(s["path"]) not in chosen:
            chosen.append(str(s["path"]))
    return chosen[:3]


def _make_rel_out_path(path: Path) -> str:
    try:
        return path.resolve().relative_to(Path.cwd().resolve()).as_posix()
    except ValueError:
        return path.as_posix()


def run_audit(
    target: str,
    *,
    cfg: Dict[str, Any],
    out_dir: Path,
    browser_pref: str = "auto",
    dpr: float = 1.0,
    text_zoom: float = 1.0,
    timeout_s: float = 30.0,
    max_runtime_s: float = 180.0,
    settle_ms: int = 500,
    wait_selector: Optional[str] = None,
    max_elements: int = 6000,
    max_issues: int = 25,
    tiles: int = 4,
    no_screenshots: bool = False,
    screenshots_mode: str = "all",
    check_focus: bool = False,
    steps: Optional[Sequence[Dict[str, Any]]] = None,
    allow_external: bool = False,
) -> Dict[str, Any]:
    """Execute full browser + analyzer + report audit and write report.json, report.md, and PNGs."""
    target_path = Path(target)
    is_local_dir = target_path.exists() and target_path.is_dir()
    skip_shots = no_screenshots or screenshots_mode == "none"

    def _run_against_url(url: str, display_target: str) -> Dict[str, Any]:
        shots_dir = None if skip_shots else (out_dir / "screenshots")
        cached_analysis: Dict[str, Any] = {}

        def _analyze_runs(runs: Sequence[Dict[str, Any]]) -> Tuple[List[rep_mod.Issue], List[Dict[str, Any]], List[Dict[str, Any]], int]:
            all_issues: List[rep_mod.Issue] = []
            all_suppressed: List[Dict[str, Any]] = []
            run_meta: List[Dict[str, Any]] = []
            steps_count = 0

            for r in runs:
                vp_name = str(r["viewport"])
                scheme = str(r["scheme"])
                if r.get("error"):
                    sev = cfg["rules"]["viewport-failed"]["severity"]
                    conf = cfg["rules"]["viewport-failed"]["confidence"]
                    all_issues.append(
                        rep_mod.Issue(
                            type="viewport-failed",
                            severity=sev,
                            confidence=conf,
                            viewport=vp_name,
                            scheme=scheme,
                            selector="page",
                            measured=r["error"],
                            threshold="clean page load",
                            message=f"Viewport audit failed: {r['error']}",
                            fix_hint="Verify page loads cleanly without timing out or crashing.",
                        )
                    )
                    run_meta.append({"viewport": vp_name, "scheme": scheme, "error": r["error"]})
                    continue

                snap = r["snapshot"]
                kept, sup = analyzers.analyze(snap, cfg, return_suppressed=True)
                all_issues.extend(kept)
                all_suppressed.extend(sup)
                run_meta.append(
                    {
                        "viewport": vp_name,
                        "scheme": scheme,
                        "error": None,
                        "color_fingerprint": r.get("color_fingerprint", ""),
                        "truncated": bool(snap.get("truncated", False)),
                    }
                )
                for step_entry in r.get("step_snapshots", []):
                    steps_count += 1
                    s_kept, s_sup = analyzers.analyze(step_entry["snapshot"], cfg, return_suppressed=True)
                    step_label = step_entry["name"]
                    for iss in s_kept:
                        iss.viewport = f"{vp_name}[{step_label}]"
                        iss.fingerprint = rep_mod.make_fingerprint(iss.type, iss.selector, iss.viewport, iss.scheme)
                    all_issues.extend(s_kept)
                    all_suppressed.extend(s_sup)

            return all_issues, all_suppressed, run_meta, steps_count

        def _post_probe_callback(runs: List[Dict[str, Any]]) -> Dict[str, Any]:
            all_issues, all_suppressed, run_meta, steps_count = _analyze_runs(runs)
            prelim_report = rep_mod.build_report(
                all_issues,
                all_suppressed,
                target=display_target,
                viewports=[f"{v['width']}x{v['height']}" for v in cfg["viewports"]],
                schemes=cfg["schemes"],
                run_meta=run_meta,
                focus_checked=check_focus,
                steps_executed=steps_count,
                no_suppress=bool(cfg.get("no_suppress", False)),
            )
            cached_analysis["issues"] = all_issues
            cached_analysis["suppressed"] = all_suppressed
            cached_analysis["run_meta"] = run_meta
            cached_analysis["steps_count"] = steps_count

            boxes_by_run: Dict[Tuple[str, str], List[Dict[str, Any]]] = {}
            capture_keys = None
            if screenshots_mode == "smart":
                capture_keys = set()
                vps = [f"{v['width']}x{v['height']}" for v in cfg["viewports"]]
                if vps:
                    capture_keys.add((vps[0], "light"))
                    capture_keys.add((vps[-1], "light"))
            for item in prelim_report["issues"]:
                for occ in item.get("occurrences", []):
                    key = (str(occ["viewport"]), str(occ["scheme"]))
                    if capture_keys is not None:
                        capture_keys.add(key)
                    if not occ.get("rect"):
                        continue
                    boxes_by_run.setdefault(key, []).append(
                        {"id": item["id"], "severity": item["severity"], "rect": occ["rect"]}
                    )
            return {
                "boxes_by_run": boxes_by_run,
                "capture_keys": capture_keys,
                "dark_mode_no_difference": prelim_report.get("dark_mode_no_difference", False),
            }

        browser_res = browser.audit_url_in_browser(
            url,
            cfg,
            browser_pref=browser_pref,
            dpr=dpr,
            text_zoom=text_zoom,
            timeout_s=timeout_s,
            max_runtime_s=max_runtime_s,
            settle_ms=settle_ms,
            wait_selector=wait_selector,
            max_elements=max_elements,
            check_focus=check_focus,
            steps=steps,
            screenshots_dir=shots_dir,
            tiles=tiles,
            post_probe_callback=_post_probe_callback if shots_dir is not None else None,
        )

        if "issues" not in cached_analysis:
            all_issues, all_suppressed, run_meta, steps_count = _analyze_runs(browser_res["runs"])
        else:
            all_issues = cached_analysis["issues"]
            all_suppressed = cached_analysis["suppressed"]
            run_meta = cached_analysis["run_meta"]
            steps_count = cached_analysis["steps_count"]

        screenshots: List[Dict[str, Any]] = []
        for r in browser_res["runs"]:
            screenshots.extend(r.get("screenshots", []))
            for st in r.get("step_snapshots", []):
                screenshots.extend(st.get("screenshots", []))

        out_dir.mkdir(parents=True, exist_ok=True)
        files_index = {
            "report_md": "report.md",
            "report_json": "report.json",
        }
        if screenshots:
            files_index["screenshots_dir"] = "screenshots/"

        report_data = rep_mod.build_report(
            all_issues,
            all_suppressed,
            target=display_target,
            browser_info=browser_res["browser"],
            viewports=[f"{v['width']}x{v['height']}" for v in cfg["viewports"]],
            schemes=cfg["schemes"],
            run_meta=run_meta,
            screenshots=screenshots,
            files_index=files_index,
            focus_checked=check_focus,
            steps_executed=steps_count,
            no_suppress=bool(cfg.get("no_suppress", False)),
        )
        report_data["browser_launches"] = browser_res["browser_launches"]

        report_json_path = out_dir / "report.json"
        report_md_path = out_dir / "report.md"
        report_json_path.write_text(json.dumps(report_data, indent=2), encoding="utf-8")
        report_md_path.write_text(rep_mod.render_markdown(report_data, max_issues=max_issues), encoding="utf-8")

        return {
            "report": report_data,
            "report_json": report_json_path,
            "report_md": report_md_path,
            "top_screenshots": _pick_top_screenshots(screenshots, report_data),
        }

    if is_local_dir:
        index_html = target_path / "index.html"
        if not index_html.is_file():
            raise FileNotFoundError(f"Directory {target!r} has no index.html")
        try:
            display = target_path.resolve().relative_to(Path.cwd().resolve()).as_posix()
        except ValueError:
            display = target_path.name
        with serve_mod.serve_directory(target_path, port=0, quiet=True) as served_url:
            return _run_against_url(served_url, display)

    url, display_target = browser.validate_target_url(target, allow_external=allow_external)
    return _run_against_url(url, display_target)


_SELFTEST_BROKEN_HTML = """<!doctype html>
<html lang="en">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>Self-test Broken Page</title>
  <style>
    body { margin: 0; padding: 16px; font-family: system-ui, sans-serif; background: #ffffff; color: #111827; }
    .wide { width: 640px; height: 40px; background: #e5e7eb; }
    .faint { color: #bbbbbb; background: #ffffff; font-size: 16px; }
    .btn-row { display: flex; gap: 2px; margin-top: 12px; }
    .tiny { width: 18px; height: 18px; padding: 0; background: #1d4ed8; color: #fff; border: none; }
    .neighbor { width: 28px; height: 28px; padding: 0; background: #1d4ed8; color: #fff; border: none; }
  </style>
</head>
<body>
  <main>
    <h1>Self-test Broken</h1>
    <div id="wide-box" class="wide">Wide overflow element</div>
    <p id="faint-text" class="faint">Very low contrast text</p>
    <div class="btn-row">
      <button id="tiny-btn" class="tiny" type="button">x</button>
      <button id="ok-btn" class="neighbor" type="button">Ok</button>
    </div>
  </main>
</body>
</html>
"""

_SELFTEST_CLEAN_HTML = """<!doctype html>
<html lang="en">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>Self-test Clean Page</title>
  <style>
    * { box-sizing: border-box; }
    body { margin: 0; padding: 20px; font-family: system-ui, sans-serif; font-size: 16px; line-height: 1.5; background: #ffffff; color: #111827; }
    main { max-width: 65ch; margin: 0 auto; }
    button { min-height: 44px; min-width: 88px; padding: 10px 16px; background: #1d4ed8; color: #ffffff; border: none; border-radius: 6px; font-size: 16px; }
  </style>
</head>
<body>
  <main>
    <h1>Self-test Clean</h1>
    <p>Everything in this small self-test control fits cleanly within the viewport with high contrast and large targets.</p>
    <button type="button">Continue</button>
  </main>
</body>
</html>
"""


def run_selftest(as_json: bool = False) -> int:
    """Run an embedded broken page (3 defects) and clean page through the full audit pipeline."""
    cfg = cfg_mod.default_config()
    cfg["viewports"] = [{"name": "mobile-narrow", "width": 320, "height": 640}]
    cfg["schemes"] = ["light"]

    with tempfile.TemporaryDirectory() as tmp:
        tmp_path = Path(tmp)
        broken_html = tmp_path / "broken.html"
        clean_html = tmp_path / "clean.html"
        broken_html.write_text(_SELFTEST_BROKEN_HTML, encoding="utf-8")
        clean_html.write_text(_SELFTEST_CLEAN_HTML, encoding="utf-8")

        try:
            broken_res = run_audit(
                str(broken_html),
                cfg=cfg,
                out_dir=tmp_path / "out_broken",
                settle_ms=30,
                no_screenshots=True,
            )
            clean_res = run_audit(
                str(clean_html),
                cfg=cfg,
                out_dir=tmp_path / "out_clean",
                settle_ms=30,
                no_screenshots=True,
            )
        except browser.BrowserUnavailableError as exc:
            if as_json:
                print(json.dumps({"status": "ERROR", "error": str(exc)}))
            else:
                print(f"{exc}\nSTATUS: ERROR", file=sys.stderr)
            return 3
        except Exception as exc:
            if as_json:
                print(json.dumps({"status": "ERROR", "error": str(exc)}))
            else:
                print(f"Selftest error: {exc}\nSTATUS: ERROR", file=sys.stderr)
            return 3

        broken_types = {i["type"] for i in broken_res["report"]["issues"]}
        expected_broken = {"page-overflow-x", "low-contrast", "tap-target-small"}
        missing = sorted(expected_broken - broken_types)
        clean_bad = [
            i for i in clean_res["report"]["issues"] if i["severity"] in ("error", "warning")
        ]

        passed = not missing and not clean_bad
        payload = {
            "broken_found_types": sorted(broken_types),
            "broken_missing_expected": missing,
            "clean_errors_or_warnings": len(clean_bad),
            "browser": broken_res["report"]["browser"],
            "status": "PASS" if passed else "FAIL",
        }
        if as_json:
            print(json.dumps(payload, indent=2))
        else:
            print(f"Browser: {payload['browser']['name']} ({payload['browser']['version']})")
            print(f"Broken page detected: {', '.join(payload['broken_found_types'])}")
            print(f"Clean page errors/warnings: {payload['clean_errors_or_warnings']}")
            if missing:
                print(f"Missing expected defects: {', '.join(missing)}")
            print(f"STATUS: {payload['status']}")
        return 0 if passed else 1


def _cmd_env(args: argparse.Namespace) -> int:
    env = browser.check_environment()
    if args.as_json:
        print(json.dumps(env, indent=2))
    else:
        print(f"Python: {env['python_version']}")
        print(f"Playwright installed: {env['playwright_installed']} ({env['playwright_version'] or 'n/a'})")
        for bname, info in env["browsers"].items():
            state = f"available ({info['version']})" if info.get("available") else f"unavailable ({info.get('reason', '')})"
            print(f"  - {bname}: {state}")
        if env["status"] != "PASS":
            print("Install commands (ask user approval first):")
            for cmd in env["install_commands"]:
                print(f"  {cmd}")
        print(f"STATUS: {env['status']}")
    return 0 if env["status"] == "PASS" else 3


def _cmd_compare(args: argparse.Namespace) -> int:
    try:
        before_data = json.loads(Path(args.before).read_text(encoding="utf-8"))
        after_data = json.loads(Path(args.after).read_text(encoding="utf-8"))
        diff = rep_mod.compare_reports(before_data, after_data)
    except (OSError, UnicodeDecodeError, json.JSONDecodeError, KeyError, TypeError) as exc:
        if args.as_json:
            print(json.dumps({"error": str(exc), "status": "ERROR"}))
        else:
            print(f"Compare error: {exc}\nSTATUS: ERROR", file=sys.stderr)
        return 2

    if args.as_json:
        print(json.dumps(diff, indent=2))
    else:
        print(rep_mod.format_compare_summary(diff))
    return 0 if diff["passed"] else 1


def _cmd_audit(args: argparse.Namespace) -> int:
    try:
        cfg = cfg_mod.load_config(args.config, no_suppress=args.no_suppress)
        if args.viewports:
            cfg["viewports"] = cfg_mod.parse_viewports_arg(args.viewports)
        if args.schemes:
            cfg["schemes"] = cfg_mod.parse_schemes_arg(args.schemes)
        steps = load_and_validate_steps(args.steps, allow_external=args.allow_external) if args.steps else None
        # Validate target URL policy upfront so invalid/blocked URLs exit 2 immediately.
        target_path = Path(args.target)
        if not target_path.exists():
            browser.validate_target_url(args.target, allow_external=args.allow_external)
        elif target_path.is_dir() and not (target_path / "index.html").is_file():
            raise FileNotFoundError(f"Directory {args.target!r} has no index.html")
    except (cfg_mod.ConfigError, StepsError, browser.TargetError) as exc:
        if args.as_json:
            print(json.dumps({"error": str(exc), "status": "ERROR"}))
        else:
            print(f"Validation error: {exc}\nSTATUS: ERROR", file=sys.stderr)
        return 2
    except FileNotFoundError as exc:
        if args.as_json:
            print(json.dumps({"error": str(exc), "status": "ERROR"}))
        else:
            print(f"Target not found: {exc}\nSTATUS: ERROR", file=sys.stderr)
        return 3

    parsed_url = urlparse(args.target)
    if args.allow_external and parsed_url.scheme in ("http", "https") and (parsed_url.hostname or "").lower() not in {"localhost", "127.0.0.1", "::1"}:
        print(
            "WARNING: Auditing external URL with --allow-external. Ensure you have permission and never share private screenshots.",
            file=sys.stderr,
        )

    if args.out:
        out_dir = Path(args.out)
    else:
        stamp = datetime.now(timezone.utc).strftime("%Y%m%d-%H%M%S")
        out_dir = Path("uiqa-out") / stamp

    try:
        res = run_audit(
            args.target,
            cfg=cfg,
            out_dir=out_dir,
            browser_pref=args.browser,
            dpr=args.dpr,
            text_zoom=args.text_zoom,
            timeout_s=args.timeout,
            max_runtime_s=args.max_runtime,
            settle_ms=args.settle_ms,
            wait_selector=args.wait_selector,
            max_elements=args.max_elements,
            max_issues=args.max_issues,
            tiles=args.tiles,
            no_screenshots=args.no_screenshots,
            screenshots_mode=args.screenshots,
            check_focus=args.check_focus,
            steps=steps,
            allow_external=args.allow_external,
        )
    except browser.BrowserUnavailableError as exc:
        print(f"{exc}\nSTATUS: ERROR", file=sys.stderr)
        return 3
    except FileNotFoundError as exc:
        print(f"Target not found: {exc}\nSTATUS: ERROR", file=sys.stderr)
        return 3
    except Exception as exc:
        print(f"Audit runtime error: {exc}\nSTATUS: ERROR", file=sys.stderr)
        return 3

    rep = res["report"]
    if args.as_json:
        print(json.dumps(rep, indent=2))
    else:
        print(rep_mod.format_report_summary(rep))
        print(f"Report: {_make_rel_out_path(res['report_md'])}")
        for sc in res["top_screenshots"]:
            print(f"Screenshot: {_make_rel_out_path(out_dir / sc)}")

    counts = rep["summary"]["counts_by_severity"]
    if args.fail_on == "error" and counts.get("error", 0) > 0:
        return 1
    if args.fail_on == "warning" and (counts.get("error", 0) > 0 or counts.get("warning", 0) > 0):
        return 1
    return 0


def _cmd_init(args: argparse.Namespace) -> int:
    """Create a starter uiqa.config.json file."""
    out_path = Path(args.out)
    if out_path.exists() and not args.force:
        print(f"Error: {out_path} already exists (pass --force to overwrite).\nSTATUS: ERROR", file=sys.stderr)
        return 2
    defaults = cfg_mod.default_config()
    starter = {
        "viewports": defaults["viewports"],
        "schemes": defaults["schemes"],
        "thresholds": defaults["thresholds"],
        "ignore": [],
    }
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(starter, indent=2) + "\n", encoding="utf-8")
    print(f"Created {out_path}\nSTATUS: PASS")
    return 0


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="uiqa.py",
        description="ui-visual-qa: deterministic layout, readability, and before/after visual QA for web UIs.",
        epilog=(
            "Examples:\n"
            "  python uiqa.py env\n"
            "  python uiqa.py init\n"
            "  python uiqa.py audit index.html --out uiqa-out/before\n"
            "  python uiqa.py compare uiqa-out/before/report.json uiqa-out/after/report.json\n"
            "  python uiqa.py serve ./dist\n"
            "  python uiqa.py selftest"
        ),
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    sub = parser.add_subparsers(dest="command", required=True)

    p_env = sub.add_parser("env", help="Check Python, Playwright, and browser availability")
    p_env.add_argument("--json", action="store_true", dest="as_json", help="Print JSON result")

    p_init = sub.add_parser("init", help="Create a starter uiqa.config.json in the current directory")
    p_init.add_argument("--out", default="uiqa.config.json", help="Output path (default: uiqa.config.json)")
    p_init.add_argument("--force", action="store_true", help="Overwrite existing config file")

    p_audit = sub.add_parser("audit", help="Audit a local HTML file, directory, or localhost URL")
    p_audit.add_argument("target", help="HTML file, directory (serves index.html), or localhost URL")
    p_audit.add_argument("--viewports", help="Comma-separated WIDTHxHEIGHT or presets (mobile, tablet, desktop, wide, standard, all)")
    p_audit.add_argument("--schemes", help="Comma-separated light,dark schemes")
    p_audit.add_argument("--out", help="Output directory (default: ./uiqa-out/<timestamp>)")
    p_audit.add_argument("--config", help="Path to uiqa.config.json")
    p_audit.add_argument("--steps", help="Path to declarative steps JSON file")
    p_audit.add_argument("--wait-selector", help="Wait for selector before probing")
    p_audit.add_argument("--settle-ms", type=int, default=500, help="Post-load settle time ms (default: 500)")
    p_audit.add_argument("--tiles", type=int, default=4, help="Max full-page tiles per run (default: 4)")
    p_audit.add_argument("--no-screenshots", action="store_true", help="Skip saving screenshots")
    p_audit.add_argument("--screenshots", default="all", choices=("all", "smart", "none"), help="Screenshot policy (default: all)")
    p_audit.add_argument("--fail-on", default="error", choices=("error", "warning", "never"), help="Exit 1 threshold")
    p_audit.add_argument("--allow-external", action="store_true", help="Allow non-local URLs (prints warning)")
    p_audit.add_argument("--max-elements", type=int, default=6000, help="DOM element cap (default: 6000)")
    p_audit.add_argument("--max-issues", type=int, default=25, help="Max issues in report.md (default: 25)")
    p_audit.add_argument("--check-focus", action="store_true", help="Check keyboard Tab focus visibility")
    p_audit.add_argument("--no-suppress", action="store_true", help="Disable all suppressions")
    p_audit.add_argument("--browser", default="auto", choices=browser.ALLOWED_BROWSER_PREFS, help="Browser engine/channel preference")
    p_audit.add_argument("--dpr", type=float, default=1.0, help="Device scale factor (default: 1)")
    p_audit.add_argument("--text-zoom", type=float, default=1.0, help="Root rem text zoom multiplier (e.g. 2.0 for 200%%)")
    p_audit.add_argument("--timeout", type=float, default=30.0, help="Per-page timeout seconds (default: 30)")
    p_audit.add_argument("--max-runtime", type=float, default=180.0, help="Global runtime cap seconds (default: 180)")
    p_audit.add_argument("--json", action="store_true", dest="as_json", help="Print full report.json to stdout")

    p_cmp = sub.add_parser("compare", help="Compare before/after report.json files")
    p_cmp.add_argument("before", help="Path to before report.json")
    p_cmp.add_argument("after", help="Path to after report.json")
    p_cmp.add_argument("--json", action="store_true", dest="as_json", help="Print JSON diff")

    p_srv = sub.add_parser("serve", help="Start a 127.0.0.1 static file server")
    p_srv.add_argument("dir", help="Directory to serve")
    p_srv.add_argument("--port", type=int, default=0, help="Port on 127.0.0.1 (default: free port)")

    p_self = sub.add_parser("selftest", help="Run embedded self-test (3 defects + 1 clean control)")
    p_self.add_argument("--json", action="store_true", dest="as_json", help="Print JSON result")

    return parser


def main(argv: Sequence[str] | None = None) -> int:
    parser = _build_parser()
    args = parser.parse_args(argv)
    if args.command == "env":
        return _cmd_env(args)
    if args.command == "init":
        return _cmd_init(args)
    if args.command == "audit":
        return _cmd_audit(args)
    if args.command == "compare":
        return _cmd_compare(args)
    if args.command == "serve":
        serve_args = [args.dir] + (["--port", str(args.port)] if args.port else [])
        return serve_mod.main(serve_args)
    if args.command == "selftest":
        return run_selftest(as_json=args.as_json)
    parser.error(f"Unknown command: {args.command}")
    return 2


if __name__ == "__main__":
    sys.exit(main())
