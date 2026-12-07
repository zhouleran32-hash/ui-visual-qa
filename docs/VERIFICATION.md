# Verification Log

Tracks all tests, checks, environment versions, and anything unverified.

## Environment Snapshot

- **OS:** macOS (Apple Silicon arm64)
- **Python (`.venv`):** Python 3.14.6
- **System Python:** Python 3.9.6 (`/usr/bin/python3`)
- **Playwright:** 1.65.3 (installed in `.venv`; absent in system Python 3.9.6)
- **Browser:** Bundled Chromium `159.0.8154.6` (fallback Chrome `158.0.8127.108`; WebKit `27.2`; Edge not installed)

## Verification Matrix (V1–V14)

| ID | Check | Status | Notes |
|---|---|---|---|
| V1 | Unit tests (`colorlib`, `config`, `report`, `analyzers`, `serve`) | PASS | Covered across `tests/test_*.py` |
| V2 | 500-pair independent WCAG contrast cross-check | PASS | `test_500_random_pairs_independent_crosscheck` (Fraction + 50-digit Decimal, delta <= 0.01) |
| V3 | Property tests (`suggest_foreground`, alpha 0/1, fingerprint stability) | PASS | `test_compositing_alpha_zero_and_one_exact`, `test_suggest_foreground_properties`, `test_merge_rank_and_order_independence` |
| V4 | Known-answer WCAG & boundary tests | PASS | Contrast pairs, large-text boundaries, tap-target `23/24` & `43/44` & WCAG 2.5.8 spacing cases |
| V5 | Snapshot-based analyzer tests (no browser) | PASS | Hand-made boundary/false-positive tests + all 24 committed snapshots in `tests/fixtures/snapshots/` |
| V6 | Browser fixture suite (24 pages + manifest) | PASS | All 24 pages in `tests/fixtures/manifest.json` verified live against Chromium `159.0.8154.6` |
| V7 | Robustness tests | PASS | 10k elements (`truncated=True`), infinite animation, never-idle SSE/fetch, nonexistent file (exit 3), blocked external URL (exit 2), partial viewport timeout recovery |
| V8 | Manual mutation checks (7 injected bugs) | PASS | All 7 injected bugs caught by tests and reverted cleanly (details below) |
| V9 | Skill validator + no-playwright import check | PASS | `tools/validate_skill.py` passes (`skills-ref` not installed -> UNVERIFIED for reference binary); AST + runtime isolation verified for `analyzers`, `colorlib`, `report`, `config` |
| V10 | CLI `--help` + `doc_commands.txt` + `selftest` | PASS | All script `--help` flags exit 0; all commands in `tests/doc_commands.txt` pass; `uiqa.py selftest` passes |
| V11 | Performance sanity (mid-size page x 5 viewports x 2 schemes) | PASS | `examples/demo-before.html`: **7.67s**, **1 browser launch**, 10 runs, 10 screenshots |
| V12 | Fresh-clone test | PASS | Cloned repo to `/tmp/uiqa-fresh-clone-*` outside project, ran `validate_skill.py` (`PASS`) and `unittest` (`53/53 OK` in 84.774s), then deleted temp folder |
| V13 | Evals harness & synthetic honest vs cheat verification | PASS | `evals/independent_metrics.py` passes `honest_after.html` (100.0) and flags `cheat_after.html` (`CHEAT`, 0.0); `score.py` & `make_blind_sheet.py` verified; live 8-task agent eval arms UNVERIFIED |
| V14 | Antigravity install discovery check | UNVERIFIED (partial) | Copied to temporary `.agents/skills/ui-visual-qa/`; `validate_skill.py` and `uiqa.py selftest` PASS from installed path, but live fresh-session Antigravity auto-discovery could not be started automatically |

## V8 Mutation Checks Detail

All 7 mutations were applied temporarily in the working tree, verified to fail the targeted unit/browser tests, and reverted cleanly:
1. Flip contrast comparison (`ratio < required` -> `ratio > required` in `analyzers.py`): **CAUGHT** by `Batch2SnapshotUnitTests` & `FullManifestBrowserTests` (exit 1).
2. Break fg/bg contrast comparison (`contrast_ratio(bg_rgb, bg_rgb)` in `analyzers.py`): **CAUGHT** by `test_committed_real_snapshots_match_manifest`, `test_contrast_thresholds_disabled_and_indeterminate`, `FullManifestBrowserTests` (exit 1).
3. Drop `+1` overflow tolerance (`tol = 0.0` in `analyzers.py`): **CAUGHT** by `test_overflow_boundary_and_false_positives` (exit 1).
4. Treat masked overflow as fine (`if masks_x: return issues` in `analyzers.py`): **CAUGHT** by `test_batch1_browser_fixtures`, `test_masked_overflow_never_reports_page_overflow_x` (exit 1).
5. Make inline suppression reason optional in `config.py`: **CAUGHT** by `test_inline_ignore_parser` (exit 1).
6. Skip `dark` scheme in `browser.py`: **CAUGHT** by `FullManifestBrowserTests` (exit 1).
7. Ignore alpha in `colorlib.composite()`: **CAUGHT** by `test_500_random_pairs_independent_crosscheck`, `test_compositing_alpha_zero_and_one_exact` (exit 1).

## Explicitly Unverified Items

- **`skills-ref` reference CLI:** Not installed in this environment; validated via `tools/validate_skill.py` instead.
- **Firefox rendering:** Out of scope (Chromium + optional WebKit verified).
- **V14 live fresh-session Antigravity agent auto-discovery:** Installed-path layout, validator, and `selftest` passed from `.agents/skills/ui-visual-qa/`, while starting a separate interactive Antigravity agent session to observe automatic invocation remains manual.
- **V13 live 8-task agent eval arms (`with` vs `without`):** Harness, independent metrics, cheat detectors, and blind sheet generator are verified with synthetic honest/cheat fixtures; human-session runs across the 8 `evals/tasks.json` prompts have not yet been executed (results must never be fabricated).

## Run Log

- **2026-12-06 (M1):** `.venv` Python 3.14 -> 20/20 PASS; System Python 3.9.6 -> 20/20 PASS.
- **2026-12-06 (M2):** `.venv` Python 3.14 -> 22/22 PASS (Chromium `159.0.8154.6`); System Python 3.9.6 -> 21 PASS, 1 skipped loudly (no Playwright).
- **2026-12-06 (M3):** `.venv` Python 3.14 -> 29/29 PASS; System Python 3.9.6 -> 27 PASS, 2 skipped loudly.
- **2026-12-06 (M4):** `.venv` Python 3.14 -> 36/36 PASS (all 24 browser fixtures + 24 offline snapshots); System Python 3.9.6 -> 33 PASS, 3 skipped loudly.
- **2026-12-06 (M5):** `.venv` Python 3.14 -> 42/42 PASS; System Python 3.9.6 -> 36 PASS, 6 skipped loudly.
- **2026-12-06 (M6):** `demo-before.html` (`6 errors, 5 warnings`) -> `demo-after.html` (`0 errors, 0 warnings`), `compare` exit 0 (`92 resolved, 0 new`); `.venv` -> 42/42 PASS.
- **2026-12-06 (M7):** `.venv` Python 3.14 -> **53/53 PASS** (83.901s); System Python 3.9.6 -> **42 PASS, 11 browser tests skipped loudly** (2.602s). V8 (7/7 mutations caught), V11 (7.67s, 1 browser launch), V14 installed-path validator + `selftest` PASS.
- **2026-12-06 (M8):** V12 fresh-clone test -> `validate_skill.py` PASS + **53/53 PASS** (84.774s). Privacy & secret scan on working tree and git history clean (zero leaked tokens, personal emails, or home-directory paths).
- **2026-12-06 (Post-STOP-2 improvements):** Added overlapping-media `contrast-indeterminate`, left/RTL overflow, `--text-zoom`, `--screenshots smart|all|none`, `uiqa.py init`, and `--browser webkit` option (exit 3 verified when WebKit missing). `.venv` Python 3.14 -> **58/58 PASS**; System Python 3.9.6 -> **45 PASS, 13 skipped loudly** (2.881s).
- **2026-12-06 (Same-origin iframe probing):** Added recursive same-origin `iframe` probing in `probe.js` (`maxFrameDepth=3`, `maxFrames=10`, shared `maxElements`, parent backdrop inheritance, safe cross-origin skip), `analyzers.py` (`>>` selectors, frame rect translation/clipping, embedded-only check filtering, parent non-blank detection), `browser.py` (recursive URL sanitization, iframe-aware color fingerprints & `--text-zoom`), docs/schema updates, and `tests/test_iframes.py`. `.venv` Python 3.14 -> **63/63 PASS** (91.653s); System Python 3.9.6 -> **48 PASS, 15 skipped loudly** (2.843s); `validate_skill.py` & `uiqa.py selftest` -> **PASS**.
- **2026-12-06 (Live WebKit verification):** Installed Playwright WebKit `27.2` (`webkit-2388`), verified `0` failures across all 24 manifest fixture pages (`28` viewport/scheme cases), `demo-before.html` (`7 errors, 6 warnings`) -> `demo-after.html` (`0 errors, 0 warnings`), `iframes`, `--steps`, `--text-zoom 2.0`, and `--check-focus`; fixed macOS WebKit `Alt+Tab` focus navigation in `browser.py` and WebKit unchecked cross-browser note in `report.py`; added live/offline WebKit tests in `tests/test_improvements.py`. `.venv` Python 3.14 -> **65/65 PASS** (101.171s); System Python 3.9.6 -> **49 PASS, 16 skipped loudly** (2.830s); `validate_skill.py` -> **PASS**.
- **2026-12-08 (Shadow DOM, accessible labels, presets & docs):** Added open Shadow DOM (`shadowRoot`, `host ::shadow child`) traversal and `control-no-label` (`WCAG 4.1.2`) check in `probe.js` / `analyzers.py` / `config.py`, fixed `isInlineInRunningText` (`display === "inline"`) and `<slot>` hit-test matching in `probe.js`, added named `--viewports` presets (`mobile`, `tablet`, `desktop`, `wide`, `standard`, `all`), added Tailwind fix recipes + stack detection in `SKILL.md` / `fix-playbook.md`, updated `docs/PRIOR_ART.md` & `docs/DECISIONS.md`, and added tests in `tests/test_improvements.py`. `ruff check` (`All checks passed!`), `mypy` (`0` issues across 24 files), `validate_skill.py` (`PASS`), `.venv` Python 3.14 -> **68/68 PASS** (105.580s), System Python 3.9.6 -> **51 PASS, 17 skipped loudly** (2.997s).
