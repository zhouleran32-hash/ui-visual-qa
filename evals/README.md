# Evals: Measuring Whether `ui-visual-qa` Helps an Agent

This harness compares an AI coding agent working **with** the `ui-visual-qa` skill versus **without** it across 8 broken HTML pages (`evals/pages/*.html`, distinct from `tests/fixtures/`).

## Why Independent Metrics?

`evals/independent_metrics.py` uses its own standalone Playwright DOM queries and does **not** import `analyzers.py`, `colorlib.py`, `report.py`, `config.py`, or `probe.js`. It checks:
- Unmasked and masked horizontal overflow (`375x812` and `1280x800`)
- Minimum visible font size
- Smallest mobile touch target (excluding inline prose links)
- Visible text retention ratio
- Anti-cheat detectors comparing before/after source and rendered DOM (`added-root-overflow-hidden`, `hid-or-removed-visible-text`, `shrunk-font-below-12px`, `important-declaration-spike`)

Any detected cheat zeroes the task score (`status: "CHEAT"`) so a cheat fix never outscores an honest fix.

## How to Run the Two Arms Manually

Never fabricate eval results. To collect a real paired comparison (`run-01`):

1. **Arm A (`without`):** Open a **fresh** agent session with `ui-visual-qa` uninstalled/disabled. For each task in `evals/tasks.json`, copy the starting `evals/pages/<task>.html` into `evals/results/run-01/without/<task>/index.html` and ask the agent to fix it using `task.prompt`.
2. **Arm B (`with`):** Open a **fresh** agent session with `ui-visual-qa` installed. Copy `evals/pages/<task>.html` into `evals/results/run-01/with/<task>/index.html` and give the same prompt (letting the skill run).
3. **Score objectively:**
   ```bash
   python evals/score.py evals/results/run-01 --json
   ```
   (Optionally pass `--include-circular-audit` to show the skill's own audit counts as a clearly labelled secondary metric.)
4. **Judge visual quality blindly:**
   ```bash
   python evals/make_blind_sheet.py evals/results/run-01 evals/results/run-01/blind
   ```
   Inspect `evals/results/run-01/blind/blind_sheet.html` first, write down your A/B preferences, and only then open `answer_key.json`.
