# Declarative Steps Format (`--steps`)

Use `--steps steps.json` to audit interactive UI states (open menus, switched tabs, opened modals) without embedding executable code.

## Rules

- The file must be a JSON array of **at most 50** action objects.
- No JavaScript evaluation or arbitrary code execution is permitted.
- External `goto` URLs are blocked unless `--allow-external` is passed.
- `wait_ms` is capped at `5000` milliseconds per step.
- Include `"audit": true` (and an optional `"name": "..."`) on any step where you want `uiqa.py` to capture a snapshot and fold screenshot after the action completes.

## Supported Actions

| Action | Required Fields | Optional Fields | Purpose |
|---|---|---|---|
| `goto` | `url` | `name`, `audit` | Navigate to a local URL |
| `click` | `selector` | `name`, `audit` | Click the first matching element |
| `fill` | `selector`, `value` | `name`, `audit` | Fill an input or textarea (never pass real secrets) |
| `press` | `key` | `selector`, `name`, `audit` | Press a key (e.g. `Escape`, `Enter`, `Tab`) |
| `hover` | `selector` | `name`, `audit` | Hover over an element (e.g. dropdown trigger) |
| `scroll` | — | `x`, `y`, `name`, `audit` | Scroll window to pixel coordinates |
| `wait_for` | `selector` | `name`, `audit` | Wait for selector to appear |
| `wait_ms` | `ms` (`0..5000`) | `name`, `audit` | Pause briefly for transitions |
| `set_scheme` | `scheme` (`"light"`/`"dark"`) | `name`, `audit` | Switch emulated color scheme mid-flow |

## Example `steps.json`

```json
[
  { "action": "click", "selector": "#open-settings", "name": "settings-modal", "audit": true },
  { "action": "click", "selector": "#tab-billing", "name": "billing-tab", "audit": true },
  { "action": "press", "key": "Escape", "name": "modal-closed", "audit": true }
]
```
