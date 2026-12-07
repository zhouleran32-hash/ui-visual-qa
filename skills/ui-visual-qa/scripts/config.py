#!/usr/bin/env python3
"""Configuration loader, schema validator, thresholds, and inline suppression parser.

Never imports playwright; all analyzer thresholds, severities, and confidence levels
live here as structured data rather than hardcoded constants across analyzer checks.
"""

from __future__ import annotations

import argparse
import copy
import json
import re
import sys
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Union

MIN_IGNORE_REASON_LEN = 15
VALID_SCHEMES = ("light", "dark")
VALID_SEVERITIES = ("error", "warning", "info")
VALID_CONFIDENCES = ("high", "medium", "low")

DEFAULT_VIEWPORTS: List[Dict[str, Any]] = [
    {"name": "mobile-narrow", "width": 320, "height": 640},
    {"name": "mobile", "width": 375, "height": 812},
    {"name": "tablet", "width": 768, "height": 1024},
    {"name": "desktop", "width": 1280, "height": 800},
    {"name": "desktop-wide", "width": 1440, "height": 900},
]

DEFAULT_SCHEMES: List[str] = ["light", "dark"]

DEFAULT_THRESHOLDS: Dict[str, float] = {
    "overflow_tolerance_px": 1.0,
    "overflow_max_offenders": 5,
    "clip_area_ratio": 0.15,
    "overlap_error_ratio": 0.30,
    "overlap_min_area_px": 1.0,
    "touch_viewport_max_width": 1024,
    "mobile_viewport_max_width": 480,
    "tap_target_error_px": 24.0,
    "tap_target_warning_px": 44.0,
    "contrast_normal_min": 4.5,
    "contrast_large_min": 3.0,
    "contrast_error_below": 3.0,
    "large_text_px": 24.0,
    "large_text_bold_px": 18.66,
    "large_text_bold_weight": 700,
    "font_error_px": 9.0,
    "font_warning_px": 12.0,
    "line_long_min_chars": 200,
    "line_long_max_cpl": 100.0,
    "line_short_min_cpl": 20.0,
    "line_height_min_ratio": 1.2,
    "cramped_pad_h_min_px": 4.0,
    "cramped_pad_h_em": 0.35,
    "cramped_pad_v_min_px": 2.0,
    "cramped_pad_v_em": 0.20,
    "heading_proximity_diff_px": 4.0,
    "uneven_gaps_diff_px": 8.0,
    "uneven_gaps_min_siblings": 3,
    "image_distorted_ratio": 0.05,
    "fixed_max_height_ratio": 0.30,
    "blank_min_text_chars": 20,
    "empty_region_min_height_px": 800.0,
    "viewport_meta_tolerance_px": 10.0,
}

# Rule metadata stored as data: default severity and confidence per issue type.
DEFAULT_RULES: Dict[str, Dict[str, str]] = {
    "page-overflow-x": {"severity": "error", "confidence": "high"},
    "masked-overflow-x": {"severity": "error", "confidence": "high"},
    "content-clipped": {"severity": "error", "confidence": "high"},
    "text-truncated": {"severity": "info", "confidence": "high"},
    "text-overlap": {"severity": "warning", "confidence": "high"},
    "control-obscured": {"severity": "error", "confidence": "high"},
    "control-no-label": {"severity": "warning", "confidence": "high"},
    "tap-target-small": {"severity": "warning", "confidence": "high"},
    "low-contrast": {"severity": "warning", "confidence": "high"},
    "contrast-indeterminate": {"severity": "info", "confidence": "low"},
    "font-too-small": {"severity": "warning", "confidence": "high"},
    "line-too-long": {"severity": "warning", "confidence": "medium"},
    "line-too-short": {"severity": "info", "confidence": "low"},
    "line-height-tight": {"severity": "warning", "confidence": "medium"},
    "cramped-padding": {"severity": "warning", "confidence": "medium"},
    "heading-proximity": {"severity": "warning", "confidence": "medium"},
    "uneven-gaps": {"severity": "info", "confidence": "low"},
    "image-broken": {"severity": "error", "confidence": "high"},
    "image-distorted": {"severity": "warning", "confidence": "high"},
    "image-missing-alt": {"severity": "info", "confidence": "high"},
    "fixed-covers-content": {"severity": "error", "confidence": "high"},
    "fixed-too-large": {"severity": "warning", "confidence": "medium"},
    "console-error": {"severity": "error", "confidence": "high"},
    "page-error": {"severity": "error", "confidence": "high"},
    "request-failed": {"severity": "error", "confidence": "high"},
    "http-error": {"severity": "error", "confidence": "high"},
    "page-blank": {"severity": "error", "confidence": "high"},
    "large-empty-region": {"severity": "info", "confidence": "low"},
    "viewport-meta-missing": {"severity": "warning", "confidence": "high"},
    "focus-not-visible": {"severity": "warning", "confidence": "medium"},
    "suppression-invalid": {"severity": "error", "confidence": "high"},
    "viewport-failed": {"severity": "error", "confidence": "high"},
}

KNOWN_ISSUE_TYPES = frozenset(DEFAULT_RULES.keys())

_ALLOWED_TOP_KEYS = frozenset({"viewports", "schemes", "thresholds", "rules", "ignore"})
_ALLOWED_VIEWPORT_KEYS = frozenset({"name", "width", "height"})
_ALLOWED_IGNORE_KEYS = frozenset({"type", "selector", "reason"})
_ALLOWED_RULE_KEYS = frozenset({"severity", "confidence"})
_VIEWPORT_STR_RE = re.compile(r"^\s*(\d+)\s*[xX×]\s*(\d+)\s*$")


class ConfigError(ValueError):
    """Raised when configuration loading or validation fails (maps to exit code 2)."""


def default_config() -> Dict[str, Any]:
    """Return a fresh deep copy of the default ui-visual-qa configuration."""
    return copy.deepcopy(
        {
            "viewports": DEFAULT_VIEWPORTS,
            "schemes": DEFAULT_SCHEMES,
            "thresholds": DEFAULT_THRESHOLDS,
            "rules": DEFAULT_RULES,
            "ignore": [],
        }
    )


def parse_viewport_spec(spec: Union[str, Dict[str, Any]]) -> Dict[str, Any]:
    """Parse a viewport from 'WxH' string or {'width': W, 'height': H, 'name': ...} dict."""
    if isinstance(spec, str):
        m = _VIEWPORT_STR_RE.match(spec)
        if not m:
            raise ConfigError(f"Invalid viewport string {spec!r}; expected WIDTHxHEIGHT (e.g. 375x812)")
        w, h = int(m.group(1)), int(m.group(2))
        name = f"{w}x{h}"
    elif isinstance(spec, dict):
        unknown = set(spec.keys()) - _ALLOWED_VIEWPORT_KEYS
        if unknown:
            raise ConfigError(f"Unknown viewport key(s): {sorted(unknown)}")
        if "width" not in spec or "height" not in spec:
            raise ConfigError("Viewport dict must include 'width' and 'height'")
        w_raw, h_raw = spec["width"], spec["height"]
        if not isinstance(w_raw, int) or isinstance(w_raw, bool) or not isinstance(h_raw, int) or isinstance(h_raw, bool):
            raise ConfigError(f"Viewport width/height must be integers, got {w_raw!r}x{h_raw!r}")
        w, h = w_raw, h_raw
        name = str(spec.get("name") or f"{w}x{h}")
    else:
        raise ConfigError(f"Invalid viewport entry type: {type(spec).__name__}")

    if w < 100 or w > 10000 or h < 100 or h > 10000:
        raise ConfigError(f"Viewport dimensions {w}x{h} out of valid range (100..10000)")
    return {"name": name, "width": w, "height": h}


VIEWPORT_PRESETS: Dict[str, List[str]] = {
    "mobile": ["320x640", "375x812"],
    "tablet": ["768x1024"],
    "desktop": ["1280x800", "1440x900"],
    "wide": ["1920x1080"],
    "standard": ["375x812", "768x1024", "1280x800", "1920x1080"],
    "default": [f"{v['width']}x{v['height']}" for v in DEFAULT_VIEWPORTS],
    "all": [f"{v['width']}x{v['height']}" for v in DEFAULT_VIEWPORTS],
}


def parse_viewports_arg(value: str) -> List[Dict[str, Any]]:
    """Parse comma-separated WIDTHxHEIGHT viewports or presets (mobile, tablet, desktop, wide, standard, all)."""
    parts = [p.strip() for p in value.split(",") if p.strip()]
    if not parts:
        raise ConfigError("--viewports must list at least one WIDTHxHEIGHT value or preset")
    expanded: List[Dict[str, Any]] = []
    seen_dims = set()
    for part in parts:
        preset_specs = VIEWPORT_PRESETS.get(part.lower())
        raw_items = preset_specs if preset_specs is not None else [part]
        for item in raw_items:
            vp = parse_viewport_spec(item)
            key = (vp["width"], vp["height"])
            if key not in seen_dims:
                seen_dims.add(key)
                expanded.append(vp)
    return expanded


def parse_schemes_arg(value: str) -> List[str]:
    """Parse a comma-separated --schemes CLI argument such as 'light,dark'."""
    parts = [p.strip().lower() for p in value.split(",") if p.strip()]
    if not parts:
        raise ConfigError("--schemes must list at least one of: light, dark")
    deduped: List[str] = []
    for scheme in parts:
        if scheme not in VALID_SCHEMES:
            raise ConfigError(f"Unknown color scheme {scheme!r}; expected one of {VALID_SCHEMES}")
        if scheme not in deduped:
            deduped.append(scheme)
    return deduped


def validate_ignore_rule(rule: Any, index: int = 0) -> Dict[str, str]:
    """Validate a config ignore entry {type, selector, reason} with reason >= 15 chars."""
    if not isinstance(rule, dict):
        raise ConfigError(f"ignore[{index}] must be an object, got {type(rule).__name__}")
    unknown = set(rule.keys()) - _ALLOWED_IGNORE_KEYS
    if unknown:
        raise ConfigError(f"Unknown key(s) in ignore[{index}]: {sorted(unknown)}")
    for required in ("type", "selector", "reason"):
        if required not in rule or not isinstance(rule[required], str):
            raise ConfigError(f"ignore[{index}].{required} must be a non-empty string")
    issue_type = rule["type"].strip()
    selector = rule["selector"].strip()
    reason = rule["reason"].strip()
    if issue_type not in KNOWN_ISSUE_TYPES:
        raise ConfigError(f"ignore[{index}].type {issue_type!r} is not a recognized issue type")
    if not selector:
        raise ConfigError(f"ignore[{index}].selector must not be empty")
    if len(reason) < MIN_IGNORE_REASON_LEN:
        raise ConfigError(
            f"ignore[{index}].reason must be at least {MIN_IGNORE_REASON_LEN} characters (got {len(reason)})"
        )
    return {"type": issue_type, "selector": selector, "reason": reason}


def parse_inline_ignore(raw: str) -> Dict[str, Any]:
    """Parse data-uiqa-ignore='type[,type]: reason'.

    Returns a dict with:
      - valid: bool
      - types: list[str]
      - reason: str
      - error: str | None
    Any missing reason (< 15 chars), missing ':', empty type, or unknown type marks
    the attribute invalid so analyzers emit `suppression-invalid` and ignore nothing.
    """
    if not isinstance(raw, str) or not raw.strip():
        return {"valid": False, "types": [], "reason": "", "error": "Empty data-uiqa-ignore attribute"}
    if ":" not in raw:
        return {
            "valid": False,
            "types": [],
            "reason": "",
            "error": "data-uiqa-ignore must follow 'type[,type]: reason' format",
        }
    types_part, reason_part = raw.split(":", 1)
    reason = reason_part.strip()
    types = [t.strip() for t in types_part.split(",") if t.strip()]
    if not types:
        return {"valid": False, "types": [], "reason": reason, "error": "No issue type listed before ':'"}
    unknown = [t for t in types if t not in KNOWN_ISSUE_TYPES]
    if unknown:
        return {
            "valid": False,
            "types": [],
            "reason": reason,
            "error": f"Unknown issue type(s) in data-uiqa-ignore: {', '.join(unknown)}",
        }
    if len(reason) < MIN_IGNORE_REASON_LEN:
        return {
            "valid": False,
            "types": [],
            "reason": reason,
            "error": f"Suppression reason must be at least {MIN_IGNORE_REASON_LEN} characters (got {len(reason)})",
        }
    return {"valid": True, "types": types, "reason": reason, "error": None}


def validate_and_merge_config(raw: Any, no_suppress: bool = False) -> Dict[str, Any]:
    """Validate a raw user config dict against strict schema rules and merge with defaults."""
    if not isinstance(raw, dict):
        raise ConfigError(f"Config root must be a JSON object, got {type(raw).__name__}")

    unknown_top = set(raw.keys()) - _ALLOWED_TOP_KEYS
    if unknown_top:
        raise ConfigError(f"Unknown config key(s): {sorted(unknown_top)}")

    cfg = default_config()

    if "viewports" in raw:
        vps = raw["viewports"]
        if not isinstance(vps, list) or not vps:
            raise ConfigError("Config 'viewports' must be a non-empty list")
        cfg["viewports"] = [parse_viewport_spec(vp) for vp in vps]

    if "schemes" in raw:
        schemes = raw["schemes"]
        if not isinstance(schemes, list) or not schemes:
            raise ConfigError("Config 'schemes' must be a non-empty list")
        normalized_schemes: List[str] = []
        for item in schemes:
            if not isinstance(item, str) or item.lower() not in VALID_SCHEMES:
                raise ConfigError(f"Invalid scheme {item!r}; expected one of {VALID_SCHEMES}")
            s_lower = item.lower()
            if s_lower not in normalized_schemes:
                normalized_schemes.append(s_lower)
        cfg["schemes"] = normalized_schemes

    if "thresholds" in raw:
        th = raw["thresholds"]
        if not isinstance(th, dict):
            raise ConfigError("Config 'thresholds' must be an object")
        unknown_th = set(th.keys()) - set(DEFAULT_THRESHOLDS.keys())
        if unknown_th:
            raise ConfigError(f"Unknown threshold key(s): {sorted(unknown_th)}")
        for k, v in th.items():
            if not isinstance(v, (int, float)) or isinstance(v, bool):
                raise ConfigError(f"Threshold {k!r} must be numeric, got {type(v).__name__}")
            if v < 0:
                raise ConfigError(f"Threshold {k!r} must be >= 0, got {v}")
            cfg["thresholds"][k] = float(v) if isinstance(DEFAULT_THRESHOLDS[k], float) else int(v)

    if "rules" in raw:
        rules = raw["rules"]
        if not isinstance(rules, dict):
            raise ConfigError("Config 'rules' must be an object")
        unknown_rule_names = set(rules.keys()) - KNOWN_ISSUE_TYPES
        if unknown_rule_names:
            raise ConfigError(f"Unknown rule issue type(s): {sorted(unknown_rule_names)}")
        for issue_type, rule_cfg in rules.items():
            if not isinstance(rule_cfg, dict):
                raise ConfigError(f"rules[{issue_type!r}] must be an object")
            unknown_rk = set(rule_cfg.keys()) - _ALLOWED_RULE_KEYS
            if unknown_rk:
                raise ConfigError(f"Unknown key(s) in rules[{issue_type!r}]: {sorted(unknown_rk)}")
            if "severity" in rule_cfg:
                sev = rule_cfg["severity"]
                if sev not in VALID_SEVERITIES:
                    raise ConfigError(f"Invalid severity {sev!r} for {issue_type!r}")
                cfg["rules"][issue_type]["severity"] = sev
            if "confidence" in rule_cfg:
                conf = rule_cfg["confidence"]
                if conf not in VALID_CONFIDENCES:
                    raise ConfigError(f"Invalid confidence {conf!r} for {issue_type!r}")
                cfg["rules"][issue_type]["confidence"] = conf

    if "ignore" in raw:
        ignores = raw["ignore"]
        if not isinstance(ignores, list):
            raise ConfigError("Config 'ignore' must be a list")
        cfg["ignore"] = [validate_ignore_rule(item, idx) for idx, item in enumerate(ignores)]

    if no_suppress:
        cfg["ignore"] = []
    cfg["no_suppress"] = bool(no_suppress)
    return cfg


def load_config(
    config_path: Optional[Union[str, Path]] = None,
    no_suppress: bool = False,
    cwd: Optional[Path] = None,
) -> Dict[str, Any]:
    """Load configuration from explicit `--config` path, `./uiqa.config.json`, or defaults."""
    base_dir = cwd if cwd is not None else Path.cwd()
    target: Optional[Path] = None
    explicit = config_path is not None

    if explicit:
        target = Path(config_path)  # type: ignore[arg-type]
        if not target.is_file():
            raise ConfigError(f"Config file not found: {target}")
    else:
        auto_path = base_dir / "uiqa.config.json"
        if auto_path.is_file():
            target = auto_path

    if target is None:
        return validate_and_merge_config({}, no_suppress=no_suppress)

    try:
        text = target.read_text(encoding="utf-8")
        raw = json.loads(text)
    except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise ConfigError(f"Failed to parse config {target}: {exc}") from exc

    cfg = validate_and_merge_config(raw, no_suppress=no_suppress)
    cfg["_source_path"] = str(target)
    return cfg


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="config.py",
        description="Validate and inspect ui-visual-qa configuration.",
        epilog=(
            "Examples:\n"
            "  python config.py --json\n"
            "  python config.py --config uiqa.config.json"
        ),
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    parser.add_argument("--config", help="Path to uiqa.config.json")
    parser.add_argument("--no-suppress", action="store_true", help="Disable all suppressions")
    parser.add_argument("--json", action="store_true", dest="as_json", help="Print resolved JSON config")
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    parser = _build_parser()
    args = parser.parse_args(argv)
    try:
        cfg = load_config(args.config, no_suppress=args.no_suppress)
    except ConfigError as exc:
        if args.as_json:
            print(json.dumps({"error": str(exc), "status": "ERROR"}))
        else:
            print(f"Config validation failed: {exc}\nSTATUS: ERROR", file=sys.stderr)
        return 2

    if args.as_json:
        print(json.dumps(cfg, indent=2))
    else:
        src = cfg.get("_source_path", "<defaults>")
        vp_labels = ", ".join(f"{v['width']}x{v['height']}" for v in cfg["viewports"])
        print(f"Config source: {src}")
        print(f"Viewports: {vp_labels}")
        print(f"Schemes: {', '.join(cfg['schemes'])}")
        print(f"Ignore rules: {len(cfg['ignore'])} (no_suppress={cfg['no_suppress']})")
        print("STATUS: VALID")
    return 0


if __name__ == "__main__":
    sys.exit(main())
