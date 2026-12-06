#!/usr/bin/env python3
"""Pure-Python sRGB color parsing, alpha compositing, and WCAG 2.x contrast utilities.

This module intentionally has zero third-party dependencies (never imports playwright)
so contrast checks and color suggestions run anywhere and can be unit-tested offline.
"""

from __future__ import annotations

import argparse
import json
import math
import re
import sys
from typing import Iterable, List, Sequence, Tuple, Union

RGB = Tuple[float, float, float]
RGBA = Tuple[float, float, float, float]
ColorTuple = Union[Tuple[float, float, float], Tuple[float, float, float, float]]


class ColorError(ValueError):
    """Raised when a CSS color string or color operation is invalid."""


_NAMED_COLORS = {
    "black": (0.0, 0.0, 0.0, 1.0),
    "white": (255.0, 255.0, 255.0, 1.0),
    "transparent": (0.0, 0.0, 0.0, 0.0),
}

_HEX_RE = re.compile(r"^#([0-9a-f]{3}|[0-9a-f]{4}|[0-9a-f]{6}|[0-9a-f]{8})$")
_FUNC_RE = re.compile(r"^(rgba?)\((.*)\)$")
_NUM_RE = re.compile(r"^[+-]?(?:\d+(?:\.\d+)?|\.\d+)(?:%)?$")


def _clamp(value: float, low: float, high: float) -> float:
    if not math.isfinite(value):
        raise ColorError(f"Non-finite numeric value in color: {value!r}")
    return max(low, min(high, value))


def _parse_channel(token: str) -> float:
    token = token.strip()
    if not _NUM_RE.match(token):
        raise ColorError(f"Invalid RGB channel token: {token!r}")
    if token.endswith("%"):
        pct = float(token[:-1])
        return _clamp((pct / 100.0) * 255.0, 0.0, 255.0)
    return _clamp(float(token), 0.0, 255.0)


def _parse_alpha(token: str) -> float:
    token = token.strip()
    if not _NUM_RE.match(token):
        raise ColorError(f"Invalid alpha token: {token!r}")
    if token.endswith("%"):
        return _clamp(float(token[:-1]) / 100.0, 0.0, 1.0)
    return _clamp(float(token), 0.0, 1.0)


def parse_css_color(value: str) -> Tuple[int, int, int, float]:
    """Parse a normalized CSS color string into (r, g, b, a).

    Supports:
    - Keywords: black, white, transparent
    - Hex: #rgb, #rgba, #rrggbb, #rrggbbaa
    - Functional: rgb(...) and rgba(...) in comma or CSS Color 4 space syntax,
      with numeric or percentage channels and numeric or percentage alpha.
    """
    if not isinstance(value, str):
        raise ColorError(f"Expected color string, got {type(value).__name__}")
    text = value.strip().lower()
    if not text:
        raise ColorError("Empty color string")

    if text in _NAMED_COLORS:
        r, g, b, a = _NAMED_COLORS[text]
        return (int(r), int(g), int(b), float(a))

    hex_match = _HEX_RE.match(text)
    if hex_match:
        digits = hex_match.group(1)
        if len(digits) in (3, 4):
            r = int(digits[0] * 2, 16)
            g = int(digits[1] * 2, 16)
            b = int(digits[2] * 2, 16)
            a = int(digits[3] * 2, 16) / 255.0 if len(digits) == 4 else 1.0
            return (r, g, b, a)
        r = int(digits[0:2], 16)
        g = int(digits[2:4], 16)
        b = int(digits[4:6], 16)
        a = int(digits[6:8], 16) / 255.0 if len(digits) == 8 else 1.0
        return (r, g, b, a)

    func_match = _FUNC_RE.match(text)
    if not func_match:
        raise ColorError(f"Unsupported CSS color format: {value!r}")

    inner = func_match.group(2).strip()
    if not inner:
        raise ColorError(f"Empty arguments in {value!r}")

    if "," in inner:
        if "/" in inner:
            raise ColorError(f"Cannot mix commas and '/' in {value!r}")
        parts = [part.strip() for part in inner.split(",")]
        if len(parts) not in (3, 4):
            raise ColorError(f"Expected 3 or 4 comma-separated components in {value!r}")
        r = int(round(_parse_channel(parts[0])))
        g = int(round(_parse_channel(parts[1])))
        b = int(round(_parse_channel(parts[2])))
        a = _parse_alpha(parts[3]) if len(parts) == 4 else 1.0
        return (r, g, b, a)

    # Space-separated CSS Color 4 syntax: rgb(r g b) or rgb(r g b / a)
    if "/" in inner:
        slash_parts = inner.split("/")
        if len(slash_parts) != 2:
            raise ColorError(f"Invalid '/' alpha separator in {value!r}")
        rgb_part, alpha_part = slash_parts[0].strip(), slash_parts[1].strip()
        if not alpha_part:
            raise ColorError(f"Missing alpha value after '/' in {value!r}")
        a = _parse_alpha(alpha_part)
    else:
        rgb_part = inner
        a = 1.0

    channels = rgb_part.split()
    if len(channels) != 3:
        raise ColorError(f"Expected 3 space-separated RGB channels in {value!r}")
    r = int(round(_parse_channel(channels[0])))
    g = int(round(_parse_channel(channels[1])))
    b = int(round(_parse_channel(channels[2])))
    return (r, g, b, a)


def _as_rgb3(color: Sequence[float]) -> RGB:
    if len(color) not in (3, 4):
        raise ColorError(f"Expected 3- or 4-tuple color, got length {len(color)}")
    return (
        _clamp(float(color[0]), 0.0, 255.0),
        _clamp(float(color[1]), 0.0, 255.0),
        _clamp(float(color[2]), 0.0, 255.0),
    )


def _as_rgba4(color: Sequence[float]) -> RGBA:
    if len(color) == 3:
        r, g, b = _as_rgb3(color)
        return (r, g, b, 1.0)
    if len(color) == 4:
        r, g, b = _as_rgb3(color)
        a = _clamp(float(color[3]), 0.0, 1.0)
        return (r, g, b, a)
    raise ColorError(f"Expected 3- or 4-tuple color, got length {len(color)}")


def composite(fg_rgba: Sequence[float], bg_rgb: Sequence[float]) -> RGB:
    """Alpha-blend fg_rgba over opaque bg_rgb in sRGB space (matching browser compositing).

    Preserves floating-point channel precision so multi-layer compositing and
    contrast calculations avoid premature integer rounding drift.
    """
    fr, fg, fb, a = _as_rgba4(fg_rgba)
    br, bg, bb = _as_rgb3(bg_rgb)
    if a <= 0.0:
        return (br, bg, bb)
    if a >= 1.0:
        return (fr, fg, fb)
    inv = 1.0 - a
    return (
        fr * a + br * inv,
        fg * a + bg * inv,
        fb * a + bb * inv,
    )


def composite_layers(
    layers: Iterable[Sequence[float]],
    base: Sequence[float] = (255.0, 255.0, 255.0),
) -> RGB:
    """Composite a top-to-bottom sequence of RGBA layers into one opaque sRGB color.

    Any layers below the first fully opaque layer are ignored because they are
    visually occluded. If no layer is fully opaque, layers are composited over
    `base` (defaults to the white browser canvas).
    """
    normalized: List[RGBA] = [_as_rgba4(layer) for layer in layers]
    if not normalized:
        return _as_rgb3(base)

    start_idx = None
    for idx, layer in enumerate(normalized):
        if layer[3] >= 1.0:
            start_idx = idx
            break

    if start_idx is not None:
        acc: RGB = (normalized[start_idx][0], normalized[start_idx][1], normalized[start_idx][2])
        for idx in range(start_idx - 1, -1, -1):
            acc = composite(normalized[idx], acc)
        return acc

    acc = _as_rgb3(base)
    for layer in reversed(normalized):
        acc = composite(layer, acc)
    return acc


def relative_luminance(rgb: Sequence[float]) -> float:
    """Compute WCAG 2.1/2.2 relative luminance in [0.0, 1.0] for an sRGB color."""
    r8, g8, b8 = _as_rgb3(rgb)
    channels = []
    for c in (r8, g8, b8):
        srgb = c / 255.0
        # W3C WCAG 2.1/2.2 errata specifies 0.04045 so linear/gamma segments meet smoothly.
        linear = srgb / 12.92 if srgb <= 0.04045 else ((srgb + 0.055) / 1.055) ** 2.4
        channels.append(linear)
    return 0.2126 * channels[0] + 0.7152 * channels[1] + 0.0722 * channels[2]


def contrast_ratio(rgb1: Sequence[float], rgb2: Sequence[float]) -> float:
    """Compute WCAG 2.x contrast ratio in [1.0, 21.0] between two opaque sRGB colors."""
    l1 = relative_luminance(rgb1)
    l2 = relative_luminance(rgb2)
    lighter = max(l1, l2)
    darker = min(l1, l2)
    return (lighter + 0.05) / (darker + 0.05)


def is_large_text(font_px: float, weight: Union[int, float, str]) -> bool:
    """Return True if text qualifies as WCAG large text (>= 24px, or >= 18.66px at weight >= 700)."""
    if isinstance(weight, str):
        w_norm = weight.strip().lower()
        if w_norm == "bold":
            numeric_weight = 700.0
        elif w_norm == "normal":
            numeric_weight = 400.0
        else:
            try:
                numeric_weight = float(w_norm)
            except ValueError as exc:
                raise ColorError(f"Invalid font weight: {weight!r}") from exc
    else:
        numeric_weight = float(weight)

    return float(font_px) >= 24.0 or (float(font_px) >= 18.66 and numeric_weight >= 700.0)


def rgb_to_hex(rgb: Sequence[float]) -> str:
    """Format an sRGB 3- or 4-tuple as lowercase #rrggbb (rounding channels to 8-bit ints)."""
    r, g, b = _as_rgb3(rgb)
    ri = max(0, min(255, int(round(r))))
    gi = max(0, min(255, int(round(g))))
    bi = max(0, min(255, int(round(b))))
    return f"#{ri:02x}{gi:02x}{bi:02x}"


def _quantize_toward(color: RGB, target: RGB) -> Tuple[int, int, int]:
    """Round channels toward target so quantized hex doesn't fall short of contrast."""
    out = []
    for c, t in zip(color, target):
        if t < c:
            out.append(max(0, min(255, int(math.floor(c)))))
        elif t > c:
            out.append(max(0, min(255, int(math.ceil(c)))))
        else:
            out.append(max(0, min(255, int(round(c)))))
    return (out[0], out[1], out[2])


def _nudge_until_compliant(
    start_rgb: Tuple[int, int, int],
    target_end: Tuple[int, int, int],
    bg_rgb: RGB,
    target_ratio: float,
) -> Tuple[int, int, int]:
    """Ensure integer 8-bit RGB candidate strictly meets target_ratio by stepping toward target_end."""
    r, g, b = start_rgb
    tr, tg, tb = target_end
    for _ in range(256):
        if contrast_ratio((r, g, b), bg_rgb) >= target_ratio:
            return (r, g, b)
        changed = False
        if r != tr:
            r += 1 if tr > r else -1
            changed = True
        if g != tg:
            g += 1 if tg > g else -1
            changed = True
        if b != tb:
            b += 1 if tb > b else -1
            changed = True
        if not changed:
            break
    return (r, g, b)


def suggest_foreground(
    fg: Sequence[float],
    bg: Sequence[float],
    target_ratio: float = 4.5,
) -> Tuple[str, float]:
    """Find the nearest compliant foreground hex color by blending toward black or white.

    Returns `(hex_color, achieved_ratio)` where `achieved_ratio` is computed on the
    returned hex color itself and is guaranteed to be >= `target_ratio`.
    Raises ColorError if neither pure black nor pure white can achieve `target_ratio`.
    """
    if target_ratio <= 1.0:
        target_ratio = 1.0

    bg_rgba = _as_rgba4(bg)
    bg_rgb: RGB = (
        (bg_rgba[0], bg_rgba[1], bg_rgba[2])
        if bg_rgba[3] >= 1.0
        else composite(bg_rgba, (255.0, 255.0, 255.0))
    )

    fg_rgba = _as_rgba4(fg)
    effective_fg: RGB = (
        (fg_rgba[0], fg_rgba[1], fg_rgba[2])
        if fg_rgba[3] >= 1.0
        else composite(fg_rgba, bg_rgb)
    )

    initial_hex = rgb_to_hex(effective_fg)
    initial_q = parse_css_color(initial_hex)[:3]
    initial_ratio = contrast_ratio(initial_q, bg_rgb)
    if initial_ratio >= target_ratio:
        return (initial_hex, initial_ratio)

    candidates: List[Tuple[float, str, float]] = []
    for end_int in ((0, 0, 0), (255, 255, 255)):
        end_float: RGB = (float(end_int[0]), float(end_int[1]), float(end_int[2]))
        if contrast_ratio(end_int, bg_rgb) < target_ratio:
            continue

        low = 0.0
        high = 1.0
        for _ in range(60):
            mid = (low + high) / 2.0
            blended = (
                effective_fg[0] + (end_float[0] - effective_fg[0]) * mid,
                effective_fg[1] + (end_float[1] - effective_fg[1]) * mid,
                effective_fg[2] + (end_float[2] - effective_fg[2]) * mid,
            )
            if contrast_ratio(blended, bg_rgb) >= target_ratio:
                high = mid
            else:
                low = mid

        best_float = (
            effective_fg[0] + (end_float[0] - effective_fg[0]) * high,
            effective_fg[1] + (end_float[1] - effective_fg[1]) * high,
            effective_fg[2] + (end_float[2] - effective_fg[2]) * high,
        )

        # Prefer standard rounding if it already passes; otherwise step toward endpoint.
        rounded = (
            max(0, min(255, int(round(best_float[0])))),
            max(0, min(255, int(round(best_float[1])))),
            max(0, min(255, int(round(best_float[2])))),
        )
        if contrast_ratio(rounded, bg_rgb) >= target_ratio:
            chosen = rounded
        else:
            directional = _quantize_toward(best_float, end_float)
            chosen = _nudge_until_compliant(directional, end_int, bg_rgb, target_ratio)

        achieved = contrast_ratio(chosen, bg_rgb)
        if achieved >= target_ratio:
            dist_sq = sum((c - orig) ** 2 for c, orig in zip(chosen, effective_fg))
            candidates.append((dist_sq, rgb_to_hex(chosen), achieved))

    if not candidates:
        raise ColorError(
            f"No opaque sRGB foreground reaches contrast ratio {target_ratio:.2f} against {rgb_to_hex(bg_rgb)}"
        )

    candidates.sort(key=lambda item: (item[0], item[1]))
    _, best_hex, best_ratio = candidates[0]
    return (best_hex, best_ratio)


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="colorlib.py",
        description="Check WCAG 2.x contrast ratio and suggest compliant foreground colors.",
        epilog=(
            "Examples:\n"
            "  python colorlib.py --fg '#777777' --bg '#ffffff'\n"
            "  python colorlib.py --fg 'rgba(0,0,0,0.45)' --bg '#f4f4f4' --target 4.5 --json"
        ),
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    parser.add_argument("--fg", required=True, help="Foreground CSS color (hex, rgb/rgba, or keyword)")
    parser.add_argument("--bg", required=True, help="Background CSS color (hex, rgb/rgba, or keyword)")
    parser.add_argument("--target", type=float, default=4.5, help="Target contrast ratio (default: 4.5)")
    parser.add_argument("--font-px", type=float, default=16.0, help="Font size in px for large-text info")
    parser.add_argument("--weight", default="400", help="Font weight for large-text info (default: 400)")
    parser.add_argument("--json", action="store_true", dest="as_json", help="Print full JSON output")
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    parser = _build_parser()
    args = parser.parse_args(argv)
    try:
        fg_rgba = parse_css_color(args.fg)
        bg_rgba = parse_css_color(args.bg)
        bg_rgb = composite(bg_rgba, (255.0, 255.0, 255.0))
        fg_rgb = composite(fg_rgba, bg_rgb)
        ratio = contrast_ratio(fg_rgb, bg_rgb)
        large = is_large_text(args.font_px, args.weight)
        passes = ratio >= args.target
        suggested_hex, suggested_ratio = suggest_foreground(fg_rgba, bg_rgb, args.target)
    except (ColorError, ValueError) as exc:
        if args.as_json:
            print(json.dumps({"error": str(exc), "status": "ERROR"}))
        else:
            print(f"Error: {exc}\nSTATUS: ERROR", file=sys.stderr)
        return 2

    payload = {
        "fg_effective_hex": rgb_to_hex(fg_rgb),
        "bg_effective_hex": rgb_to_hex(bg_rgb),
        "ratio": round(ratio, 4),
        "target": args.target,
        "large_text": large,
        "passes": passes,
        "suggested_hex": suggested_hex,
        "suggested_ratio": round(suggested_ratio, 4),
        "status": "PASS" if passes else "FAIL",
    }
    if args.as_json:
        print(json.dumps(payload, indent=2))
    else:
        print(
            f"fg={payload['fg_effective_hex']} bg={payload['bg_effective_hex']} "
            f"ratio={ratio:.2f}:1 target={args.target:.2f}:1 large_text={large}"
        )
        if not passes:
            print(f"Suggested foreground: {suggested_hex} ({suggested_ratio:.2f}:1)")
        print(f"STATUS: {payload['status']}")
    return 0 if passes else 1


if __name__ == "__main__":
    sys.exit(main())
