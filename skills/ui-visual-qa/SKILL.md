---
name: ui-visual-qa
description: >-
  Visually QA a web page or web app you built or changed: audits it at several
  screen sizes and in light and dark mode, measures real layout problems
  (horizontal overflow, clipped or overlapping text, covered buttons, tiny tap
  targets, low contrast, small or cramped text, broken images, console errors),
  saves annotated screenshots, returns a prioritized fix list, and compares
  before and after. Use after creating or editing any HTML/CSS/JS UI, before
  delivering a page, or when the user says a UI looks cramped, hard to read,
  or broken on mobile, or asks to review or polish a layout. Not for backend
  work, copywriting, brand design, or full accessibility certification.
license: MIT
compatibility: Requires Python 3.9+ and Playwright with Chromium, Chrome, Edge, or optional WebKit.
metadata:
  author: zhouleran32-hash
  version: "0.1.0"
---

# UI Visual QA

Measure rendered layout, contrast, readability, and runtime breakage in Chromium across viewports and light/dark color schemes before declaring a web UI done.

## 1. When to use / when NOT to use

**Use when:**
- You created or edited HTML, CSS, templates, or frontend components.
- The user asks to review, polish, or check mobile responsiveness or dark mode.
- The user reports overlapping elements, clipping, cramped cards, tiny controls, or unreadable text.

**Do NOT use for:**
- Backend APIs, CLI tools, or non-browser code.
- Writing marketing copy, choosing brand voice, or judging aesthetic taste.
- Full WCAG 2.2 legal certification or cross-browser (Firefox/WebKit) sign-off.

## 2. Setup

Check that Python (`python3`, `.venv/bin/python`, or `python`), Playwright, and a Chromium/WebKit browser are ready:

```bash
python3 scripts/uiqa.py env
```

*(Replace `python` below with `.venv/bin/python` or `python3` if your shell uses a virtual environment or lacks a `python` alias.)*

If Playwright or a browser is missing, `env` prints the exact install commands and exits `3`. Show those commands to the user and **ask before installing anything**.

For a quick verification of the installed skill itself:

```bash
python scripts/uiqa.py selftest
```

## 3. The audit-fix-verify loop

1. **Serve or target locally:** Pass an HTML file, a build folder containing `index.html` (served temporarily on `127.0.0.1`), or a running `http://localhost` / `http://127.0.0.1` URL.
2. **Audit baseline:**
   ```bash
   python scripts/uiqa.py audit <target> --out uiqa-out/before
   ```
   Optional flags: `--viewports` accepts `WxH` sizes or presets (`mobile`, `tablet`, `desktop`, `wide`, `standard`, `all`), `--steps steps.json` for interactive states/modals ([references/steps-format.md](references/steps-format.md)), `--check-focus` for keyboard Tab focus rings, `--text-zoom 2.0` for 200% root text scaling, `--screenshots smart` to capture only narrowest/widest + failing runs, `--browser webkit` (when installed), `--config uiqa.config.json` (generate a starter via `python scripts/uiqa.py init`).
3. **Read `report.md` first:** Open `uiqa-out/before/report.md`, not the raw `report.json` (which can be large).
4. **Inspect screenshots:** If your environment supports viewing images, open the annotated fold/tile screenshots listed for the top issues on the narrowest (`320x640`) and widest (`1440x900`) viewports (plus `dark` when dark mode differs). Otherwise rely on the measured values in `report.md`.
5. **Fix root causes:** Check the project's CSS stack first (plain CSS, Tailwind utilities, CSS Modules) and fix the highest-severity issues in source code matching project conventions. See [references/fix-playbook.md](references/fix-playbook.md).
6. **Re-audit and compare:**
   ```bash
   python scripts/uiqa.py audit <target> --out uiqa-out/after
   python scripts/uiqa.py compare uiqa-out/before/report.json uiqa-out/after/report.json
   ```
7. **Stop rule:** Stop when zero `error` issues remain (`compare` exits `0`) or after **3 rounds**, whichever comes first, and report any remaining issues honestly.

## 4. Hard rules (anti-cheat)

Never clear an issue by hiding, suppressing, or weakening the check:
- **No `overflow-x: hidden` or `clip` on `html`/`body`** to hide horizontal overflow (`masked-overflow-x` catches and flags this).
- **No `display: none`, `visibility: hidden`, `opacity: 0`, or deleting visible content/controls** unless the user asked to remove them.
- **No shrinking text** below `12px` (`9px` error) or cramping buttons below `24x24px` (`44x44px` recommended) to squeeze a layout.
- **No `!important` stacking** to override your own styles; fix the conflicting rule directly.
- **No editing thresholds or adding broad `ignore` rules** in `uiqa.config.json` to force a pass.
- **Use suppressions sparingly:** Only suppress genuinely intentional cases (e.g., a decorative watermark) via `data-uiqa-ignore="type: reason"` or `uiqa.config.json` with a specific reason (`>= 15` characters) a human reviewer would accept.
- **Report regressions:** If fixing one viewport breaks or worsens another viewport or color scheme, report it explicitly.

## 5. Reading the report

- **Severity (`error` > `warning` > `info`):** Fix all `error` issues before handing off. Fix `warning` issues when feasible without hurting layout. Review `info` items for context.
- **Confidence (`high`, `medium`, `low`):** High-confidence findings come from direct DOM geometry or WCAG formulas. Medium/low heuristics (such as `uneven-gaps` or `large-empty-region`) can have intentional false positives.
- **`contrast-indeterminate`:** Text sits over a gradient, image, filter, or blend mode where CSS colors alone cannot prove contrast. Open the annotated screenshot and verify readability by eye.
- **`masked-overflow-x`:** Content extends beyond the viewport while `html`/`body` hides horizontal scrollbars—users cannot scroll to reach cut-off content.
- **Same-origin `<iframe>` & open Shadow DOM:** Visible same-origin iframes (`frame >> child`) and open Web Component `shadowRoot` trees (`host ::shadow child`) are audited recursively; cross-origin iframes are skipped safely.
- **`control-no-label`:** Visible icon-only buttons or links lacking visible text, `aria-label`, or `title` need an accessible name for screen readers.
- **Merged issues & suppressed counts:** Identical `(type, selector)` issues across viewports/schemes merge into one numbered entry (`#1`, `#2`, matching screenshot boxes). Suppressed issues are always counted and listed with their reasons. See [references/checks.md](references/checks.md) and [references/report-schema.md](references/report-schema.md).

## 6. Fix playbook summary

- Horizontal overflow -> `max-width: 100%` on media, `min-width: 0` on flex/grid children, `overflow-x: auto` wrapper around wide tables, `overflow-wrap: anywhere` on long strings.
- Clipped text -> Replace fixed `height` + `overflow: hidden` with `min-height` and allow wrapping.
- Tiny tap targets -> `min-width: 44px; min-height: 44px` with `gap >= 8px`.
- Low contrast -> Use the exact `suggest_foreground` hex from `report.md` or run `python scripts/colorlib.py --fg ... --bg ...`.
- Fixed bar covers content -> Add `padding-bottom` on `body`/`main` >= bar height, and `scroll-padding-top` for sticky headers.
- Mobile desktop zoom -> `<meta name="viewport" content="width=device-width, initial-scale=1">`.

Full recipes: [references/fix-playbook.md](references/fix-playbook.md). Worked outputs: [references/examples.md](references/examples.md).

## 7. Final-answer template

When reporting back to the user, include:
1. **Before / After counts by severity** (`error`, `warning`, `info`, plus suppressed count).
2. **Fixes made:** One line per change explaining what changed and why.
3. **Remaining issues:** Any unfixed warnings/errors with concrete reasons.
4. **Screenshots viewed:** Exact paths inspected (or state clearly if image viewing was unavailable).
5. **Limitations:** Note Chromium-only scope, heuristic checks, and that aesthetic taste and full WCAG certification were not judged.

## 8. Safety

- **Local targets only by default:** Audits allow only `file://`, `localhost`, `127.0.0.1`, and `[::1]`. External URLs require `--allow-external` and explicit permission.
- **Keep screenshots private:** `uiqa-out/` screenshots may show internal data—never upload, commit, or share private UI captures.
- **No credentials:** Never enter passwords, API keys, or secrets in `--steps` flows.
- **Read-only probe:** `probe.js` never clicks, types, or submits forms; mutations happen only if you supply an explicit `--steps` JSON flow.
