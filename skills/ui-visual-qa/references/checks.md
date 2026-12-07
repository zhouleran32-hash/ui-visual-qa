# Visual QA Checks Reference

Every check lives in `scripts/analyzers.py` with thresholds, severities, and confidences configured as data in `scripts/config.py`.

## Check Catalog

| Type | Default Severity | Confidence | What Is Measured & Threshold | Reference |
|---|---|---|---|---|
| `page-overflow-x` | `error` | `high` | `document.scrollWidth > clientWidth + 1` (root not masking X); lists up to 5 widest non-fixed, non-`sr-only`, non-scroll-wrapped offenders (right or left edge). | WCAG 1.4.10 |
| `masked-overflow-x` | `error` | `high` | `html` or `body` has `overflow-x: hidden|clip` while visible content exceeds `clientWidth + 1`, or visible content extends past the unreachable left edge (`x < -1`). | WCAG 1.4.10 |
| `content-clipped` | `error` | `high` | Text line rect protrudes outside ancestor/self `hidden`/`clip` bounds by `> 15%` of its area (without `ellipsis`). | WCAG 1.4.10 |
| `text-truncated` | `info` | `high` | Same clip condition when `text-overflow: ellipsis` + `white-space: nowrap` is active. | - |
| `text-overlap` | `error` / `warning` | `high` | Spatial-bucketed intersection of visible text line rects from different elements (`>= 30%` of smaller rect = `error`, `< 30%` = `warning`). Ignores normal-flow text behind opaque `fixed`/`sticky` bars. | - |
| `control-obscured` | `error` | `high` | `elementFromPoint` (piercing open `shadowRoot`) at center of visible enabled interactive element (up to 250) hits an unrelated element (not self, descendant, ancestor, slotted host, or `<label>`). | - |
| `control-no-label` | `warning` | `high` | Visible, enabled `<button>`, `<a href>`, `role="button\|link"`, or button-type `<input>` has empty accessible name (no visible/slotted text, `aria-label`, `aria-labelledby`, `title`, `<img alt>`, or `<svg title/aria-label>`). | WCAG 4.1.2 |
| `tap-target-small` | `error` / `warning` | `high` | On touch viewports (`width <= 1024`), interactive controls `< 24x24px` failing WCAG 2.5.8 24px-diameter circle spacing = `error`; `< 44x44px` (or `< 24px` passing spacing) = `warning`. Exempts inline prose links. | WCAG 2.5.8 |
| `low-contrast` | `error` / `warning` | `high` | Alpha-composited sRGB foreground over composited background layers; requires `>= 4.5:1` (`>= 3.0:1` for large text `>= 24px` or `>= 18.66px` at weight `>= 700`). Ratio `< 3.0` = `error`, below target = `warning`. Skips disabled/invisible text. | WCAG 1.4.3 |
| `contrast-indeterminate` | `info` | `low` | Text has ancestor/self `background-image` (including gradients), `mix-blend-mode`, `filter`, `background-clip: text`, or overlaps sibling `<img>`/`<canvas>`/`<video>` media; never guesses a ratio. | WCAG 1.4.3 |
| `font-too-small` | `error` / `warning` | `high` | Visible text `font-size < 9px` = `error`, `< 12px` = `warning`. | - |
| `line-too-long` | `warning` | `medium` | Leaf text blocks with `>= 200` chars averaging `> 100` chars/line. | - |
| `line-too-short` | `info` | `low` | Multi-line (`>= 3` lines, `>= 30` chars) non-heading/non-table prose averaging `< 20` chars/line. | - |
| `line-height-tight` | `warning` | `medium` | Multi-line body text (`>= 2` lines, `>= 40` chars) with `line-height < 1.2 * font-size`. | - |
| `cramped-padding` | `warning` | `medium` | Element with visible border or distinct surface background whose clipped text sits closer than `max(4px, 0.35em)` horizontally or `max(2px, 0.2em)` vertically. | - |
| `heading-proximity` | `warning` | `medium` | In-flow `h1..h6` where `gap_below - gap_above > 4px` (closer to preceding block than introduced block). | - |
| `uneven-gaps` | `info` | `low` | `>= 3` similar in-flow siblings along a single vertical or horizontal axis whose adjacent gaps differ by `>= 8px`. | - |
| `image-broken` | `error` | `high` | Visible `<img>` with `!complete` or `naturalWidth === 0`. | - |
| `image-distorted` | `warning` | `high` | Visible `<img>` with `object-fit: fill` whose rendered aspect ratio differs from natural aspect ratio by `> 5%`. | - |
| `image-missing-alt` | `info` | `high` | Visible `<img>` missing the `alt` attribute completely (`alt=""` is valid for decorative images). | - |
| `fixed-covers-content` | `error` | `high` | After scrolling to page bottom, any of the last 10 text/control boxes still hits a `fixed`/`sticky` element at its center. | - |
| `fixed-too-large` | `warning` | `medium` | Visible `fixed`/`sticky` element taller than `30%` of viewport height. | - |
| `console-error` | `error` | `high` | Browser `console.error` events, deduplicated with counts. | - |
| `page-error` | `error` | `high` | Uncaught runtime JS exceptions (`pageerror`), deduplicated with counts. | - |
| `request-failed` | `error` | `high` | Network request failures (`ERR_ABORTED` ignored), deduplicated with counts. | - |
| `http-error` | `error` | `high` | HTTP responses with status `>= 400`, deduplicated with counts. | - |
| `page-blank` | `error` | `high` | `< 20` visible text chars and zero visible loaded images, SVGs, canvases, videos, or controls. | - |
| `large-empty-region` | `info` | `low` | Full-width empty vertical band `>= 800px` inside page content (ignores trailing short-page remainder). | - |
| `viewport-meta-missing` | `warning` | `high` | Mobile viewport (`<= 480px`) lacking `width=device-width` viewport meta where `innerWidth > viewport.width + 10px`. | WCAG 1.4.10 |
| `focus-not-visible` | `warning` | `medium` | With `--check-focus`, Tab-focused element shows no computed `outline` or `box-shadow` change from unfocused baseline. | WCAG 2.4.7 |
| `suppression-invalid` | `error` | `high` | `data-uiqa-ignore` missing `:` or reason `< 15` chars, or unknown issue type; suppresses nothing. | - |

## Verified WCAG Criteria Cited

- **WCAG 1.4.3 Contrast (Minimum) (Level AA):** Normal text `>= 4.5:1`; large text (`>= 18pt` / `24px`, or `>= 14pt` / `18.66px` bold `>= 700`) `>= 3.0:1`, using sRGB relative luminance with the W3C `0.04045` threshold.
- **WCAG 1.4.10 Reflow (Level AA):** Content reflows at `320 CSS px` width without requiring two-dimensional scrolling.
- **WCAG 2.5.8 Target Size (Minimum) (Level AA):** Pointer targets at least `24x24 CSS px` unless a `24px`-diameter circle centered on the undersized target's bounding box intersects neither another target nor another undersized target's `24px` circle (Spacing exception), or the target is inline in a sentence/text block (Inline exception).
- **WCAG 2.4.7 Focus Visible (Level AA):** Keyboard-focusable controls show a visible focus indicator when tabbed to.
- **WCAG 4.1.2 Name, Role, Value (Level A):** Interactive buttons and links expose an accessible name via visible text, `aria-label`, `aria-labelledby`, or `title`.

## Known False Positives & Proper Suppression

- **Decorative overlap or intentional clip:** Suppress on the specific element with a concrete reason (`>= 15` chars):
  ```html
  <span data-uiqa-ignore="text-overlap: Decorative badge intentionally overlaps avatar corner">PRO</span>
  ```
- **Config-level suppressions (`uiqa.config.json`):**
  ```json
  {
    "ignore": [
      {
        "type": "uneven-gaps",
        "selector": ".timeline",
        "reason": "Timeline spacing mirrors irregular milestone dates"
      }
    ]
  }
  ```
- Every suppressed item stays visible in `report.md` and `report.json` with its reason and total count. Run `--no-suppress` to audit with all suppressions disabled.
