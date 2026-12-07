# ui-visual-qa

An open Agent Skill and Python CLI that lets AI coding agents measure web UIs across viewports and light/dark themes, inspect annotated screenshots, fix root causes, and compare before/after results deterministically.

## Why This Exists

Agents frequently ship pages that look plausible in source code yet overflow horizontally on phones, clip text inside fixed boxes, hide buttons behind sticky bars, lose contrast in dark mode, or cram cards together. `ui-visual-qa` acts as a measuring instrument with an explicit fix-and-verify loop rather than relying on source-code guesses.

See [docs/PRIOR_ART.md](docs/PRIOR_ART.md) for how `ui-visual-qa` differs from `axe-core`, Lighthouse, Pa11y, Playwright `toHaveScreenshot()`, MCP browser tools, and advisory skills such as `frontend-design`, `webapp-testing`, and `web-design-guidelines`.

## Install

### 1. Python dependency

Python `3.9+` and Playwright are required only for commands that launch a browser:

```bash
pip install -r requirements.txt
python -m playwright install chromium
```

### 2. Install the skill

- **Antigravity (workspace):** copy `skills/ui-visual-qa/` to `.agents/skills/ui-visual-qa/` in your workspace root (`.agent/skills/` is also recognized as a legacy alias).
- **Antigravity (global):** copy `skills/ui-visual-qa/` to `~/.gemini/config/skills/ui-visual-qa/` (`~/.gemini/antigravity/skills/` is a legacy global location still recognized by older setups).
- **Claude Code:** copy `skills/ui-visual-qa/` to `~/.claude/skills/ui-visual-qa/` (personal) or `.claude/skills/ui-visual-qa/` (project).
- **Skills CLI (`npx skills`):**
  ```bash
  npx skills add zhouleran32-hash/ui-visual-qa --skill ui-visual-qa
  ```
- **Any other agent:** copy the `skills/ui-visual-qa/` folder directly and point your agent at `skills/ui-visual-qa/SKILL.md`.

## Quick Start

```bash
python skills/ui-visual-qa/scripts/uiqa.py env
python skills/ui-visual-qa/scripts/uiqa.py init
python skills/ui-visual-qa/scripts/uiqa.py selftest
python skills/ui-visual-qa/scripts/uiqa.py audit examples/demo-before.html --out uiqa-out/before
python skills/ui-visual-qa/scripts/uiqa.py audit examples/demo-after.html --out uiqa-out/after
python skills/ui-visual-qa/scripts/uiqa.py compare uiqa-out/before/report.json uiqa-out/after/report.json
```

Useful optional flags on `audit`: `--screenshots smart` (only narrowest/widest + runs with issues), `--text-zoom 2.0` (200% root rem text scaling), `--check-focus`, `--steps steps.json`, `--browser webkit` (requires `python -m playwright install webkit`).

Your own unpublished pages and apps are audited strictly locally (`file://` or `127.0.0.1` / `localhost`), with outputs written to the gitignored `uiqa-out/` directory.

## Real Before / After Demo

Running the audit loop on [examples/demo-before.html](examples/demo-before.html) and fixing every flaw at the root cause in [examples/demo-after.html](examples/demo-after.html) resolved all 92 per-(viewport, scheme) issue occurrences (`6 errors, 5 warnings -> 0 errors, 0 warnings`).

| Before (Light, 320x640) | Before (Dark, 320x640) | After (Light, 320x640) |
| :---: | :---: | :---: |
| ![Before light](docs/assets/demo-before-320x640-light.png) | ![Before dark](docs/assets/demo-before-320x640-dark.png) | ![After light](docs/assets/demo-after-320x640-light.png) |

Full recorded reports: [Before report](docs/assets/demo-before-report.md) | [After report](docs/assets/demo-after-report.md).

## Severity Levels & Loop Discipline

- **`error`:** Broken or unreachable UI (horizontal overflow, `overflow-x: hidden` masking overflow, clipped text, `>= 30%` text overlap, obscured controls, `< 24px` crowded tap targets, `< 3.0:1` contrast, `< 9px` font, broken images, fixed bar covering bottom content, blank page, runtime/HTTP errors, invalid suppression). Fix before shipping.
- **`warning`:** Readability or layout degradation (`< 4.5:1` contrast, `24–43px` tap targets, unlabelled icon buttons/links, `< 12px` text, `> 100` chars/line, tight line-height, cramped padding, heading proximity, distorted images, missing mobile viewport meta, oversized fixed bars, missing focus rings).
- **`info`:** Diagnostic notices (`text-truncated` ellipsis, `contrast-indeterminate` over gradients/images, `< 20` chars/line, `uneven-gaps`, `image-missing-alt`, `large-empty-region`).

**Anti-cheat rules:** Agents must fix root causes in source CSS/HTML—never mask overflow with `html, body { overflow-x: hidden }`, hide failing text with `display: none` / `visibility: hidden`, shrink text/controls below thresholds, or suppress issues without a specific human-acceptable reason (`>= 15` chars).

## Architecture & Design Principles

- **Decoupled probe and analyzers:** `probe.js` runs read-only inside Chromium and emits a versioned DOM snapshot (`schema_version: 1`); `analyzers.py`, `colorlib.py`, `config.py`, and `report.py` are pure Python (zero `playwright` imports) and run offline on saved snapshots.
- **Deterministic fingerprints:** Issues merge across viewports/schemes and compare across revisions using stable SHA-256 `(type, selector, viewport, scheme)` fingerprints.
- **Single-browser matrix:** Launches one Chromium instance per audit, testing 5 viewports (`320x640`, `375x812`, `768x1024`, `1280x800`, `1440x900`) × `light`/`dark`, annotating screenshots with IDs matching `report.md`.
- **Same-origin `iframe` & open Shadow DOM probing:** Recursively audits visible same-origin iframes (`frame >> child` selectors, translated screenshot boxes) and open `shadowRoot` Web Components (`host ::shadow child`).

## Limitations

- **Chromium-first (optional WebKit):** Default runs test Chromium only (`--browser webkit` supports Playwright WebKit when installed); Firefox rendering is out of scope.
- **Cross-origin `iframe` boundary:** Browser Same-Origin Policy blocks DOM inspection inside cross-origin iframes (recorded cleanly as inaccessible without crashing).
- **Heuristics have false positives:** Medium/low-confidence checks (`cramped-padding`, `uneven-gaps`, `large-empty-region`) can flag intentional designs; review or suppress with an explicit reason.
- **Out of scope:** Aesthetic taste, brand identity, copywriting quality, runtime performance profiling, and full WCAG legal certification.

## Repository Layout

```text
ui-visual-qa/
├── README.md   LICENSE   .gitignore   requirements.txt
├── skills/ui-visual-qa/
│   ├── SKILL.md
│   ├── scripts/       uiqa.py  browser.py  probe.js  analyzers.py  colorlib.py  report.py  config.py  serve.py
│   └── references/    checks.md  fix-playbook.md  report-schema.md  steps-format.md  examples.md
├── tests/             unit tests, 24 fixtures + manifest.json, committed snapshots/*.json, doc_commands.txt
├── evals/             independent_metrics.py, score.py, make_blind_sheet.py, 8 eval pages, tasks.json
├── examples/          demo-before.html  demo-after.html
├── tools/             validate_skill.py
└── docs/              VERIFICATION.md  DECISIONS.md  PRIOR_ART.md  assets/
```

## Running Tests & Evals

```bash
python -m unittest discover -s tests -v
python tools/validate_skill.py skills/ui-visual-qa
```

See [evals/README.md](evals/README.md) for running the blind before/after agent evaluation harness (`with-skill` vs `without-skill`) and cheat detectors.

## License

MIT — Copyright (c) 2026 `zhouleran32-hash`. See [LICENSE](LICENSE).
