# Worked Examples

All outputs below were recorded verbatim from this repository's fixtures and `examples/` demo.

## 1. Self-Test From Any Installed Skill Folder

```bash
python skills/ui-visual-qa/scripts/uiqa.py selftest
```

```text
Browser: chromium (159.0.8154.6)
Broken page detected: cramped-padding, low-contrast, page-overflow-x, tap-target-small
Clean page errors/warnings: 0
STATUS: PASS
```

## 2. Full Before / After Loop (`examples/demo-before.html` -> `examples/demo-after.html`)

### Before Audit

```bash
python skills/ui-visual-qa/scripts/uiqa.py audit examples/demo-before.html --out uiqa-out/demo-before
```

```text
Target: examples/demo-before.html
Viewports: 320x640, 375x812, 768x1024, 1280x800, 1440x900 | Schemes: light, dark
Issues: 6 error(s), 5 warning(s), 0 info | Suppressed: 0
  #1 [error] low-contrast @ #kpi-muted (320x640,375x812,768x1024,1280x800,1440x900)
  #2 [error] content-clipped @ #clipped-label (320x640,375x812,768x1024,1280x800,1440x900)
  #3 [error] tap-target-small @ #btn-refresh (320x640,375x812,768x1024)
  #4 [error] tap-target-small @ #btn-export (320x640,375x812,768x1024)
  #5 [error] tap-target-small @ #btn-settings (320x640,375x812,768x1024)
  #6 [error] page-overflow-x @ #metrics-table (320x640,375x812)
  #7 [warning] image-distorted @ #brand-logo (320x640,375x812,768x1024,1280x800,1440x900)
  #8 [warning] cramped-padding @ #kpi-card (320x640,375x812,768x1024,1280x800,1440x900)
  #9 [warning] cramped-padding @ #clipped-card (320x640,375x812,768x1024,1280x800,1440x900)
  #10 [warning] heading-proximity @ #table-title (320x640,375x812,768x1024,1280x800,1440x900)
  ... (1 more; total 11)
STATUS: FAIL (6 errors, 5 warnings, 0 info)
Report: uiqa-out/demo-before/report.md
Screenshot: uiqa-out/demo-before/screenshots/320x640_light_fold.png
Screenshot: uiqa-out/demo-before/screenshots/1440x900_light_fold.png
Screenshot: uiqa-out/demo-before/screenshots/320x640_dark_fold.png
```

### After Root-Cause Fixes & Compare

```bash
python skills/ui-visual-qa/scripts/uiqa.py audit examples/demo-after.html --out uiqa-out/demo-after
python skills/ui-visual-qa/scripts/uiqa.py compare uiqa-out/demo-before/report.json uiqa-out/demo-after/report.json
```

```text
Target: examples/demo-after.html
Viewports: 320x640, 375x812, 768x1024, 1280x800, 1440x900 | Schemes: light, dark
Issues: 0 error(s), 0 warning(s), 0 info | Suppressed: 0
STATUS: PASS (0 errors, 0 warnings, 0 info)
```

```text
Before: 6 error(s), 5 warning(s), 0 info
After:  0 error(s), 0 warning(s), 0 info
Delta:  92 resolved, 0 new, 0 unchanged (0 selector changed)
Resolved (first items):
  - [error] low-contrast @ #kpi-muted (320x640/dark)
  - [error] low-contrast @ #kpi-muted (320x640/light)
  ... (92 total resolved)
STATUS: PASS (0 new errors, 0 remaining errors)
```

## 3. Dark-Mode-Only Regression (`dark_only_contrast.html`)

```bash
python skills/ui-visual-qa/scripts/uiqa.py audit tests/fixtures/pages/dark_only_contrast.html --viewports 375x812 --schemes light,dark --no-screenshots --out uiqa-out/ex-dark
```

```text
Target: tests/fixtures/pages/dark_only_contrast.html
Viewports: 375x812 | Schemes: light, dark
Issues: 1 error(s), 0 warning(s), 0 info | Suppressed: 0
  #1 [error] low-contrast @ #dark-broken (375x812)
STATUS: FAIL (1 errors, 0 warnings, 0 info)
Report: uiqa-out/ex-dark/report.md
```

## 4. Invalid Suppression Guard (`suppressed_no_reason.html`)

```bash
python skills/ui-visual-qa/scripts/uiqa.py audit tests/fixtures/pages/suppressed_no_reason.html --viewports 320x640 --schemes light --no-screenshots --out uiqa-out/ex-sup
```

```text
Target: tests/fixtures/pages/suppressed_no_reason.html
Viewports: 320x640 | Schemes: light
Issues: 2 error(s), 0 warning(s), 0 info | Suppressed: 0
  #1 [error] low-contrast @ #missing-reason (320x640)
  #2 [error] suppression-invalid @ #missing-reason (320x640)
STATUS: FAIL (2 errors, 0 warnings, 0 info)
Report: uiqa-out/ex-sup/report.md
```

## 5. Offline Snapshot Analysis & Color Fix Suggestion (No Browser)

```bash
python skills/ui-visual-qa/scripts/analyzers.py --snapshot tests/fixtures/snapshots/masked_overflow.json
```

```text
Target: tests/fixtures/snapshots/masked_overflow.json
Viewports: 320x640 | Schemes: light
Issues: 1 error(s), 0 warning(s), 0 info | Suppressed: 0
  #1 [error] masked-overflow-x @ #masked-banner (320x640)
STATUS: FAIL (1 errors, 0 warnings, 0 info)
```

```bash
python skills/ui-visual-qa/scripts/colorlib.py --fg "#888888" --bg "#ffffff" --target 4.5
```

```text
fg=#888888 bg=#ffffff ratio=3.54:1 target=4.50:1 large_text=False
Suggested foreground: #767676 (4.54:1)
STATUS: FAIL
```
