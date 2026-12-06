# Fix Playbook

Concrete root-cause CSS/HTML fixes verified across the `tests/fixtures/` suite and `examples/demo-after.html`. Never hide broken layout with `html, body { overflow-x: hidden }`.

## `page-overflow-x` / `masked-overflow-x`

- **Wide tables:** Wrap the `<table>` in a horizontal scroll container instead of shrinking columns into unreadable slivers:
  ```css
  .table-wrap { overflow-x: auto; max-width: 100%; }
  ```
- **Flex and grid children refusing to shrink:** Grid and flex items default to `min-width: auto`, letting long unbroken words or preformatted text blow past the container:
  ```css
  .card, .flex-child { min-width: 0; overflow-wrap: anywhere; }
  ```
- **Images and media:** Constrain media to its container width while preserving natural proportions:
  ```css
  img, svg, video { max-width: 100%; height: auto; }
  ```
- **Never mask root overflow:** Remove `overflow-x: hidden` or `clip` from `html` and `body`, then fix the reported offender selectors directly.

## `content-clipped`

- Replace rigid pixel `height` + `overflow: hidden` on text containers with flexible height and wrapping:
  ```css
  .status-card { min-height: 36px; height: auto; overflow-wrap: anywhere; }
  .status-card p { white-space: normal; }
  ```

## `text-overlap` / `control-obscured`

- Remove negative margins or overlapping `position: absolute` coordinates so blocks stay in normal flow or stack cleanly in a flex/grid layout.
- If a promo banner or tooltip covers an interactive button, move it out of the button's hit box or add a dismiss action that closes it.

## `tap-target-small`

- Give buttons and standalone icon links a minimum `44x44px` hit area (and at least `8px` flex/grid gap between adjacent controls so 24px WCAG 2.5.8 circles never touch):
  ```css
  .toolbar { display: flex; flex-wrap: wrap; gap: 8px; }
  .icon-btn { min-width: 44px; min-height: 44px; padding: 8px 12px; }
  ```

## `low-contrast`

- Use the suggested compliant hex color printed in `report.md` (computed via `scripts/colorlib.py`'s `suggest_foreground`), or query any pair directly:
  ```bash
  python scripts/colorlib.py --fg "#888888" --bg "#ffffff" --target 4.5
  ```
- Always define dark-mode surface and foreground pairs together in `@media (prefers-color-scheme: dark)` (for example `#cbd5e1` muted text on `#1e293b` surface, `>= 9:1`).

## `font-too-small` / `line-too-long` / `line-height-tight`

- Keep body text at `16px` (never below `12px` for secondary labels), and use `clamp()` for headings:
  ```css
  body { font-size: 16px; line-height: 1.5; }
  h1 { font-size: clamp(1.375rem, 2.5vw, 2rem); line-height: 1.25; }
  ```
- Keep prose containers readable at wide desktop viewports with `max-width: 65ch;` (prevents `> 100` chars/line).

## `cramped-padding` / `heading-proximity` / `uneven-gaps`

- Give bordered or filled cards breathing room (`padding: 16px 20px;`) and use consistent `gap` tokens (`8px`, `12px`, `16px`, `24px`) on flex/grid containers.
- Give section headings noticeably more margin above than below (`margin: 24px 0 10px 0;`) so they visually belong to the content they introduce.

## `image-broken` / `image-distorted` / `image-missing-alt`

- Fix missing image URLs/paths so `naturalWidth > 0`.
- Avoid stretching fixed width + height with `object-fit: fill`: match the natural aspect ratio with `height: auto`, or set `object-fit: cover` / `contain`.
- Add descriptive `alt="..."` text for informative images, or `alt=""` for purely decorative icons.

## `fixed-covers-content` / `fixed-too-large`

- Add `padding-bottom` on `body` or `main` larger than a fixed bottom bar's height (for example `padding-bottom: 88px` for a `60px` footer bar) so scrolling to the bottom reveals all content above the bar.
- For sticky top headers, add `scroll-padding-top` matching the header height so anchor jumps do not land underneath it.

## `viewport-meta-missing`

- Add the standard responsive viewport tag inside `<head>`:
  ```html
  <meta name="viewport" content="width=device-width, initial-scale=1">
  ```

## `focus-not-visible`

- Never strip outlines globally with `*:focus { outline: none; }`. Provide a clear keyboard focus ring:
  ```css
  button:focus-visible, a:focus-visible {
    outline: 2px solid #2563eb;
    outline-offset: 2px;
  }
  ```
