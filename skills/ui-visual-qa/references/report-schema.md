# Snapshot and Report Schema

All schemas are versioned (`schema_version: 1`) and encoded in UTF-8 JSON.

## 1. Browser Probe Snapshot (`probe.js`)

Produced per `(viewport, scheme)` run inside Chromium:

- `schema_version`: `1`
- `url`, `title`, `scheme` (`"light"` or `"dark"`)
- `viewport`: `{ name, width, height, inner_width, inner_height, visual_width, visual_height, device_pixel_ratio }`
- `document`: `{ client_width, client_height, scroll_width, doc_el_scroll_width, body_scroll_width, scroll_height, html_overflow_x, body_overflow_x, root_color_scheme, viewport_meta_present, viewport_meta_content }`
- `truncated`: `bool` (`true` when DOM element count exceeded `--max-elements`, default `6000`)
- `total_elements_seen`: `int`
- `elements[]`: up to `--max-elements` DOM records:
  - Tree links & identity: `index`, `parent_index`, `prev_sibling_index`, `next_sibling_index`, `tag`, `id_attr`, `role`, `type_attr`, `disabled`, `selector` (open Shadow DOM nodes use `host ::shadow child` notation)
  - Content & geometry: `text_snippet`, `direct_text_snippet`, `rect` (`{x, y, width, height}` in document coords), `visible`, `sr_only`, `effective_opacity`
  - `style`: `{ display, position, visibility, overflow_x, overflow_y, text_overflow, white_space, font_size, font_weight, line_height_raw, line_height_px, opacity, object_fit, z_index, margin_*, padding_*, row_gap, column_gap, border_*, has_visible_border, has_visible_background, has_scrollable_x_ancestor }`
  - Text lines & blocks: `text_line_rects[]` (max 20 per element), `line_count`, `char_count`, `is_leaf_text_block`, `block_char_count`, `block_line_count`, `block_line_rects[]`
  - Interaction & clipping: `interactive`, `inline_in_text`, `has_accessible_name` (`bool | null`), `scroll_width`, `scroll_height`, `client_width`, `client_height`, `clip_rect`, `scroll_clip_rect`
  - Color & media: `fg_color`, `bg_layers[]` (top-to-bottom normalized sRGB `rgba(...)`), `contrast_indeterminate`, `indeterminate_reason`, `image` (`src, alt_present, alt, complete, naturalWidth, naturalHeight, renderedWidth, renderedHeight` or `null`), `data_uiqa_ignore`
- `hit_tests[]`: up to 250 interactive center hit tests (`element_index`, `selector`, `topmost_index`, `topmost_selector`, `is_self_or_related`, `center`)
- `fixed_elements[]`: visible `fixed`/`sticky` elements (`element_index`, `selector`, `position`, `rect`, `height_ratio`)
- `bottom_scroll_state`: `{ scroll_y, fixed_rects[], last10_checks[] }`
- `coverage_grid`: `{ band_px, total_height, empty_bands[] }`
- `events` (attached by `browser.py`): `{ console_errors[], page_errors[], request_failed[], http_errors[] }`
- `focus_checks[]` (when `--check-focus`): `{ selector, text_snippet, rect, has_visible_focus, focused_outline, focused_box_shadow }`
- `frames[]`: recursively probed visible `<iframe>` entries (`frame_selector`, `frame_element_index`, `accessible`, `reason`, `frame_rect`, `content_rect`, `scroll_x`, `scroll_y`, `snapshot` or `null` when cross-origin/blocked)

## 2. Report (`report.json`)

- `schema_version`: `1`
- `generated_at`: UTC ISO-8601 timestamp
- `target`: relative path or URL
- `browser`: `{ name, version, playwright_version }`
- `viewports[]`, `schemes[]`, `dark_mode_no_difference`, `no_suppress`, `browser_launches`
- `summary`: `{ total_issues, counts_by_severity: {error, warning, info}, counts_by_viewport, suppressed_count }`
- `issues[]`: merged & ranked (`error` -> `warning` -> `info`, then viewports affected desc, then document order):
  - `id` (`#1`, `#2`, ...), `fingerprint` (16-char SHA-256 hex), `type`, `severity`, `confidence`, `selector` (same-origin iframe findings use `frame >> child` notation), `text_snippet`, `viewport`, `scheme`, `viewports[]`, `schemes[]`, `viewport_count`, `rect`, `measured`, `threshold`, `message`, `fix_hint`, `reference`, `screenshot`, `occurrences[]` (each holding per-(viewport, scheme) exact `fingerprint = sha256(type, selector, viewport, scheme)`)
- `suppressed[]`: `{ type, severity, selector, viewport, scheme, reason, source }`
- `runs[]`, `screenshots[]`, `files`, `coverage` (`{ focus_checked, steps_executed }`)

## 3. Diff (`compare`)

`compare BEFORE AFTER` matches per-occurrence fingerprints first, then `(type, viewport, scheme, text_snippet)` (marked `"selector changed"`), and returns `before_counts`, `after_counts`, `resolved[]`, `new[]`, `unchanged[]`, `new_error_count`, `remaining_error_count`, `passed`, and `status` (`"PASS"` or `"FAIL"`).
