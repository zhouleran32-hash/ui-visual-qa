# Engineering Decisions

Short log of design decisions made where the specification allowed choices.

- **Python compatibility:** Target Python 3.9+ across all modules (`from __future__ import annotations`, `datetime.timezone.utc`), avoiding 3.10+ runtime syntax so browser-less checks run cleanly on both Python 3.9 and 3.14.
- **Script import layout:** Scripts under `skills/ui-visual-qa/scripts/` add their own parent directory to `sys.path` when invoked directly so every script runs standalone as a CLI (`--help`) and remains importable without requiring package installation or adding unrequested `__init__.py` files.
- **Alpha compositing precision (`colorlib.py`):** `composite()` and `composite_layers()` keep floating-point sRGB channel values (`0.0..255.0`) rather than rounding mid-pipeline to integers, avoiding luminance quantization error against exact rational math; `rgb_to_hex()` rounds to 8-bit integers, and `suggest_foreground()` verifies the quantized hex color actually meets `target_ratio`.
- **WCAG 2.2 linearization threshold (`colorlib.py`):** Uses `0.04045` (per W3C WCAG 2.1/2.2 sRGB relative luminance errata) instead of legacy `0.03928`; both give identical values for all 8-bit integer channels.
- **Dark-mode deduplication (`report.py`):** When `light` and `dark` schemes produce identical issue signatures and `color_fingerprint`s across viewports, `report.py` sets `dark_mode_no_difference = True` and records occurrences once with a note instead of duplicating every row.
- **Issue comparison granularity (`report.py`):** `compare()` matches at the per-occurrence `(type, selector, viewport, scheme)` fingerprint level (falling back to top-level merged issue fields if `occurrences` is omitted), so fixing one viewport/scheme while another stays broken is accurately reported.
- **WCAG 2.5.8 spacing exception + 44px tier (`analyzers.py`):** Targets smaller than 24×24px that pass the exact WCAG 2.5.8 24px-diameter circle spacing test do not emit an `error` and instead downgrade to `warning` under the 44×44px comfort target threshold.
- **Overflow offender aggregation (`analyzers.py`):** `page-overflow-x` and `masked-overflow-x` emit a single issue anchored on the widest non-nested offending element while listing up to 5 widest offenders in `measured` and `message`.
