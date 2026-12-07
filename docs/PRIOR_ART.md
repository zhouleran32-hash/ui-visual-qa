# Prior-Art Survey

This survey reviews existing browser testing tools, accessibility engines, and agent skills related to web UI review, comparing what each provides against the `ui-visual-qa` specification.

## Summary Matrix

| Tool / Skill | License | What It Does | Key Gaps vs. `ui-visual-qa` |
|---|---|---|---|
| **Playwright** (`microsoft/playwright`) & **Playwright MCP** (`microsoft/playwright-mcp`) | Apache-2.0 | Cross-browser automation, `locator.boundingBox()`, `toHaveScreenshot()` pixel diffing against golden baselines, ARIA tree snapshots (MCP). | No built-in heuristic layout/readability analyzer (overflow, clipping, text overlap, obscured controls, contrast, typography, spacing); no baseline-free multi-viewport × light/dark report or CSS fix hints; no anti-cheat guardrails. |
| **axe-core** (`dequelabs/axe-core`) | MPL-2.0 | Automated DOM/CSS accessibility rule engine (WCAG 2.0/2.1/2.2 checks including contrast, ARIA, labels, and programmatic rules). | Accessibility/ARIA checker rather than a visual geometry instrument; does not systematically catch text overlap, `overflow: hidden` masking (`masked-overflow-x`), center hit-test occlusion, cramped card padding, heading proximity, long lines, distorted images, or dark-mode diffs; no annotated screenshots or before/after issue diffing. |
| **Google Lighthouse** (`GoogleChrome/lighthouse`) | Apache-2.0 | Single-profile page audit generating 0–100 scores for Performance, Accessibility (via an embedded `axe-core` subset), Best Practices, and SEO. | Does not run a multi-viewport × light/dark responsive matrix; relies on `axe-core` subset rather than measuring rendered text line-rect overlap, clipping, hit-test occlusion, spacing, or typography; no numbered issue-box overlays or before/after issue fingerprint diffs. |
| **Pa11y** (`pa11y/pa11y`) | LGPL-3.0-only | CLI and CI (`pa11y-ci`) accessibility runner built on HTML_CodeSniffer (default) or `axe-core`, outputting JSON/HTML violation lists. | Focuses on DOM/HTML WCAG rule inspection rather than rendered visual geometry across mobile/tablet/desktop and light/dark; produces no annotated screenshots, CSS fix playbooks, or agent anti-cheat enforcement. |
| **Anthropic `webapp-testing`** (`anthropics/skills`) | Apache-2.0 | Agent skill instructing agents how to test/debug web apps with Python + Playwright (server lifecycle, interactions, console logs, screenshots). | Procedural Playwright testing guide rather than a deterministic measurement instrument; no versioned DOM snapshot schema, no pure-Python layout/contrast/typography analyzers, no issue fingerprinting, no annotated issue boxes, and no anti-cheat rules. |
| **Anthropic `frontend-design`** (`anthropics/skills`) | Apache-2.0 | Design-direction prompt guidance helping agents make intentional typography, palette, and layout choices (e.g., advising `< 80` char lines). | Purely generative design guidance before/during authoring; runs no browser, takes no DOM or contrast measurements, catches no runtime CSS bugs, and performs no before/after verification. |
| **Vercel `web-design-guidelines`** (`vercel-labs/agent-skills`) | MIT | Agent skill that fetches Vercel's Web Interface Guidelines and reviews source files, outputting `file:line` findings. | Static source-file inspection rather than live rendered measurement; misses runtime layout bugs caused by real content widths, flexbox constraints, dark-mode CSS variable overrides, or mobile viewport scaling; produces no screenshots or before/after diffs. |
| **Chrome DevTools MCP** (`ChromeDevTools/chrome-devtools-mcp`) | Apache-2.0 | CDP/Puppeteer MCP server giving agents live Chrome DOM/a11y tree inspection, console/network telemetry, screenshots, and Lighthouse audits. | Requires an MCP server runtime and performs ad-hoc agent-driven debugging rather than a portable, repeatable CLI (`python + playwright`) with offline-testable analyzers, deterministic cross-viewport/scheme issue merging, numbered bounding-box annotations, and ground-truth anti-cheat checks. |

---

## Detailed Notes

### 1. Playwright & Playwright MCP
- **Source:** [microsoft/playwright](https://github.com/microsoft/playwright) and [microsoft/playwright-mcp](https://github.com/microsoft/playwright-mcp)
- **License:** Apache-2.0
- **Capabilities:** Playwright provides headless/headed browser automation, `locator.boundingBox()`, console/network event capture, and `toHaveScreenshot()` visual regression comparisons against stored reference images. Playwright MCP exposes accessibility-tree snapshots and browser actions to LLM agents.
- **What it does not cover:** `toHaveScreenshot()` requires a pre-approved golden image (not available when an agent builds a brand-new UI from scratch) and reports pixel diffs rather than semantic CSS causes. Neither Playwright nor Playwright MCP ships a deterministic DOM geometry/readability analyzer, multi-viewport × light/dark matrix aggregator, numbered issue overlays, or suppression/anti-cheat policies.

### 2. axe-core
- **Source:** [dequelabs/axe-core](https://github.com/dequelabs/axe-core)
- **License:** MPL-2.0
- **Capabilities:** Industry-standard automated accessibility engine checking DOM nodes, ARIA attributes, form labels, color contrast, and programmatic WCAG 2.0/2.1/2.2 rules across browsers and Playwright (`@axe-core/playwright`).
- **What it does not cover:** Built for accessibility conformance, not visual layout QA. DOM/ARIA inspection generally does not detect overlapping text lines, text clipped inside fixed boxes, `overflow-x: hidden` cutting off offscreen content (`masked-overflow-x`), interactive controls hidden behind fixed bars or overlays via hit-testing, cramped card padding, heading proximity, line-height/measure readability, or aspect-ratio-distorted images.

### 3. Google Lighthouse
- **Source:** [GoogleChrome/lighthouse](https://github.com/GoogleChrome/lighthouse)
- **License:** Apache-2.0
- **Capabilities:** Automated Chrome auditing tool producing 0–100 scores and remediation diagnostics for Performance, Accessibility (via an `axe-core` subset), Best Practices, and SEO, runnable in DevTools, Node, or CI (`@lhci/cli`).
- **What it does not cover:** Evaluates one emulation profile at a time rather than a paired mobile/tablet/desktop × light/dark matrix; does not inspect rendered text line rects for overlap/clipping, hit-test center occlusion, heading proximity, or sibling spacing consistency; does not emit numbered issue overlays or exact fingerprint-based before/after diffs.

### 4. Pa11y
- **Source:** [pa11y/pa11y](https://github.com/pa11y/pa11y)
- **License:** LGPL-3.0-only
- **Capabilities:** CLI and CI accessibility runner (`pa11y`, `pa11y-ci`) running HTML_CodeSniffer or `axe-core` against local/staging URLs and exporting structured reports.
- **What it does not cover:** Shares the DOM/WCAG-only scope of its underlying runners—does not measure visual layout breaks, responsive reflow across multiple viewports, dark-mode regressions, annotated visual evidence, or agent anti-cheat constraints.

### 5. Anthropic `webapp-testing` Skill
- **Source:** [anthropics/skills](https://github.com/anthropics/skills) (`webapp-testing`)
- **License:** Apache-2.0
- **Capabilities:** Agent skill teaching coding agents to launch dev servers, drive Playwright scripts, verify UI behavior, check console logs, and capture screenshots.
- **What it does not cover:** Leaves what to inspect and how to judge screenshots up to ad-hoc agent scripts/vision. Provides no fixed DOM snapshot schema, no deterministic pure-Python layout/contrast/typography analyzers, no issue fingerprinting or `compare` command, and no anti-cheat rules.

### 6. Anthropic `frontend-design` Skill
- **Source:** [anthropics/skills](https://github.com/anthropics/skills) (`frontend-design`)
- **License:** Apache-2.0
- **Capabilities:** Prompt engineering skill steering agents away from generic templated UIs toward deliberate aesthetics, typography (including `< 80` character line lengths), and hierarchy.
- **What it does not cover:** Design-time aesthetic guidance only—does not open a browser, measure rendered CSS geometry or contrast ratios, detect mobile/dark-mode regressions, or verify fixes after edits.

### 7. Vercel `web-design-guidelines` Skill
- **Source:** [vercel-labs/agent-skills](https://github.com/vercel-labs/agent-skills) (`web-design-guidelines`)
- **License:** MIT
- **Capabilities:** Instructs agents to fetch Vercel's Web Interface Guidelines and audit UI code files line-by-line across accessibility, typography, forms, focus states, and motion.
- **What it does not cover:** Inspects source files statically rather than measuring the rendered page in a real browser. Runtime issues—such as content-driven horizontal overflow, clipped lines, overlapping elements, occluded buttons, dark-mode CSS custom property contrast errors, or broken images—cannot be reliably caught from static source alone.

### 8. Chrome DevTools MCP & `a11y-debugging` Skill
- **Source:** [ChromeDevTools/chrome-devtools-mcp](https://github.com/ChromeDevTools/chrome-devtools-mcp)
- **License:** Apache-2.0
- **Capabilities:** Exposes live Chrome DevTools inspection (DOM/a11y snapshots, Lighthouse, console issues, screenshots) and accessibility-tree checklists (including unlabelled icon buttons, orphaned inputs, and Tab focus checks).
- **What it does not cover:** Depends on an MCP server integration and open-ended agent exploration rather than a standalone, cross-agent CLI (`python + playwright`) with decoupled JSON snapshots, pure-Python offline-testable analyzers, standardized issue fingerprints, numbered screenshot annotations, and ground-truth evals/anti-cheat verification.

### 9. Community Visual-QA & Design-Polish Skills (`pbakaus/impeccable`, `github/awesome-copilot/web-design-reviewer`)
- **Sources:** [pbakaus/impeccable](https://github.com/pbakaus/impeccable) and [github/awesome-copilot](https://github.com/github/awesome-copilot) (`skills/web-design-reviewer`)
- **Capabilities:** `impeccable` combines design-critique workflows (`/audit`, `/critique`, `/polish`) with deterministic AI-slop detectors and bounded visual verification; `web-design-reviewer` drives Playwright across `375/768/1280/1920px` viewports and maps findings directly back to project stacks (React, Next.js, Tailwind).
- **What `ui-visual-qa` learns & adds:** Inspired by these workflows, `ui-visual-qa` supports `standard` (`375/768/1280/1920`) viewport presets, stack-aware Tailwind recipes, and `control-no-label` checks, while keeping its core as a zero-baseline **DOM measurement instrument** with light/dark matrix deduplication, numbered overlays, open Shadow DOM + same-origin iframe traversal, and anti-cheat before/after `compare` verification.

---

## Verdict

- **What exists:** Mature accessibility engines (`axe-core`, Lighthouse, Pa11y) catch semantic/ARIA/WCAG DOM violations; Playwright gives low-level automation and baseline pixel-diffing; MCP servers expose live browser telemetry; existing skills focus either on *design generation* (`frontend-design`), *static code review* (`web-design-guidelines`), or *functional E2E scripting* (`webapp-testing`).
- **What `ui-visual-qa` adds:** A zero-baseline, deterministic **visual geometry and readability measuring instrument** decoupled into a read-only browser probe (`probe.js`) + pure-Python offline-testable analyzers (`analyzers.py`), paired with a multi-viewport × light/dark matrix, issue-linked annotated screenshots, exact before/after fingerprint diffs, mandatory-reason suppressions, and explicit anti-cheat rules/detectors.
- **Scope recommendation:** Proceed as specified—focus strictly on deterministic layout, readability, contrast, image/console breakage, and anti-cheat verification in Chromium, leaving aesthetic taste, copywriting, performance profiling, and full WCAG certification out of scope.
