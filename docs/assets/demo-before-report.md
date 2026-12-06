# UI Visual QA Report

- **Target:** `examples/demo-before.html`
- **Date:** 2026-12-06T13:16:18Z
- **Browser:** chromium (159.0.8154.6)
- **Viewports:** 320x640, 375x812, 768x1024, 1280x800, 1440x900
- **Schemes:** light, dark
- **Summary:** 6 error(s), 5 warning(s), 0 info, 0 suppressed

## Severity by Viewport

| Viewport | Error | Warning | Info |
| --- | ---: | ---: | ---: |
| 320x640 | 12 | 10 | 0 |
| 375x812 | 12 | 10 | 0 |
| 768x1024 | 10 | 10 | 0 |
| 1280x800 | 4 | 10 | 0 |
| 1440x900 | 4 | 10 | 0 |

## Issues

### #1 [ERROR] `low-contrast` (high confidence) [WCAG 1.4.3]
- **Selector:** `#kpi-muted` (320x640, 375x812, 768x1024, 1280x800, 1440x900; dark/light)
- **Text:** "142 builds completed (+14% vs last week)"
- **Measured vs threshold:** `1.41:1 (#334155 on #1e293b)` (threshold: `>= 4.5:1 (normal text)`)
- **Issue:** Text contrast 1.41:1 is below the 4.5:1 WCAG AA threshold.
- **Fix hint:** Measured contrast is 1.41:1. Change foreground from #334155 to #88909c (4.54:1) on #1e293b.
- **Screenshot:** `screenshots/320x640_dark_fold.png`

### #2 [ERROR] `content-clipped` (high confidence)
- **Selector:** `#clipped-label` (320x640, 375x812, 768x1024, 1280x800, 1440x900; dark/light)
- **Text:** "Release gate status: staging verification pending manual sig"
- **Measured vs threshold:** `55.9% clipped` (threshold: `<= 15.0%`)
- **Issue:** Text extends past its overflow-clipped container (55.9% clipped).
- **Fix hint:** Replace fixed height/overflow: hidden with min-height, allow text wrapping, or add overflow-wrap: anywhere.
- **Screenshot:** `screenshots/320x640_dark_fold.png`

### #3 [ERROR] `tap-target-small` (high confidence) [WCAG 2.5.8]
- **Selector:** `#btn-refresh` (320x640, 375x812, 768x1024; dark/light)
- **Text:** "R"
- **Measured vs threshold:** `20.0x20.0px` (threshold: `>= 24x24px (recommended 44x44px)`)
- **Issue:** Touch target is 20.0x20.0px (< 24x24px minimum without 24px spacing clearance).
- **Fix hint:** Increase padding or min-width/min-height to at least 44x44px (minimum 24x24px with spacing).
- **Screenshot:** `screenshots/320x640_dark_fold.png`

### #4 [ERROR] `tap-target-small` (high confidence) [WCAG 2.5.8]
- **Selector:** `#btn-export` (320x640, 375x812, 768x1024; dark/light)
- **Text:** "E"
- **Measured vs threshold:** `20.0x20.0px` (threshold: `>= 24x24px (recommended 44x44px)`)
- **Issue:** Touch target is 20.0x20.0px (< 24x24px minimum without 24px spacing clearance).
- **Fix hint:** Increase padding or min-width/min-height to at least 44x44px (minimum 24x24px with spacing).
- **Screenshot:** `screenshots/320x640_dark_fold.png`

### #5 [ERROR] `tap-target-small` (high confidence) [WCAG 2.5.8]
- **Selector:** `#btn-settings` (320x640, 375x812, 768x1024; dark/light)
- **Text:** "S"
- **Measured vs threshold:** `20.0x20.0px` (threshold: `>= 24x24px (recommended 44x44px)`)
- **Issue:** Touch target is 20.0x20.0px (< 24x24px minimum without 24px spacing clearance).
- **Fix hint:** Increase padding or min-width/min-height to at least 44x44px (minimum 24x24px with spacing).
- **Screenshot:** `screenshots/320x640_dark_fold.png`

### #6 [ERROR] `page-overflow-x` (high confidence) [WCAG 1.4.10]
- **Selector:** `#metrics-table` (320x640, 375x812; dark/light)
- **Text:** "RegionRequests/minP50P95Error RateOwner us-west-218,42019ms4"
- **Measured vs threshold:** `{"scroll_width": 696.0, "client_width": 320.0, "offenders": ["#metrics-table (696.0px)", "div.toolbar:nth-of-type(2) (333.1px)"]}` (threshold: `321.0`)
- **Issue:** Page scrolls horizontally: scrollWidth 696px > clientWidth 320px. Offenders: #metrics-table (696.0px), div.toolbar:nth-of-type(2) (333.1px).
- **Fix hint:** Make wide elements fit the viewport (max-width: 100%, min-width: 0 on flex/grid children, or wrap wide tables in an overflow-x: auto container).
- **Screenshot:** `screenshots/320x640_dark_fold.png`

### #7 [WARNING] `image-distorted` (high confidence)
- **Selector:** `#brand-logo` (320x640, 375x812, 768x1024, 1280x800, 1440x900; dark/light)
- **Text:** "Pulseboard mark"
- **Measured vs threshold:** `rendered 140x36 (AR 3.89) vs natural 100x100 (AR 1.00, 288.9% diff)` (threshold: `<= 5.0% AR diff`)
- **Issue:** Image aspect ratio is distorted by 288.9% with object-fit: fill.
- **Fix hint:** Set height: auto (or width: auto) or apply object-fit: cover / contain instead of stretching.
- **Screenshot:** `screenshots/320x640_dark_fold.png`

### #8 [WARNING] `cramped-padding` (medium confidence)
- **Selector:** `#kpi-card` (320x640, 375x812, 768x1024, 1280x800, 1440x900; dark/light)
- **Text:** "Throughput 142 builds completed (+14% vs last week)"
- **Measured vs threshold:** `min clearance h=2.0px, v=4.0px` (threshold: `h >= 5.6px, v >= 3.2px`)
- **Issue:** Text sits very close to container edges (horizontal 2.0px, vertical 4.0px).
- **Fix hint:** Increase padding so text has at least 5.6px horizontal and 3.2px vertical breathing room.
- **Screenshot:** `screenshots/320x640_dark_fold.png`

### #9 [WARNING] `cramped-padding` (medium confidence)
- **Selector:** `#clipped-card` (320x640, 375x812, 768x1024, 1280x800, 1440x900; dark/light)
- **Text:** "Release gate status: staging verification pending manual sig"
- **Measured vs threshold:** `min clearance h=0.0px, v=1.0px` (threshold: `h >= 5.6px, v >= 3.2px`)
- **Issue:** Text sits very close to container edges (horizontal 0.0px, vertical 1.0px).
- **Fix hint:** Increase padding so text has at least 5.6px horizontal and 3.2px vertical breathing room.
- **Screenshot:** `screenshots/320x640_dark_fold.png`

### #10 [WARNING] `heading-proximity` (medium confidence)
- **Selector:** `#table-title` (320x640, 375x812, 768x1024, 1280x800, 1440x900; dark/light)
- **Text:** "Regional Latency Breakdown"
- **Measured vs threshold:** `gap_above=2.0px, gap_below=24.0px` (threshold: `gap_below - gap_above <= 4.0px`)
- **Issue:** Heading sits 22.0px closer to the preceding block than to the content it introduces.
- **Fix hint:** Increase top margin above the heading and reduce bottom margin so it visually groups with its following block.
- **Screenshot:** `screenshots/320x640_dark_fold.png`

### #11 [WARNING] `font-too-small` (high confidence)
- **Selector:** `#bottom-note` (320x640, 375x812, 768x1024, 1280x800, 1440x900; dark/light)
- **Text:** "Updated automatically every 5 minutes from regional collecto"
- **Measured vs threshold:** `11.0px` (threshold: `>= 12px (error < 9px)`)
- **Issue:** Font size 11.0px is hard to read.
- **Fix hint:** Increase font-size to at least 12px (16px recommended for body text).
- **Screenshot:** `screenshots/320x640_dark_fold.png`

## Scope & Coverage

- **Checked:** Horizontal overflow, masked overflow, text clipping/truncation, text overlap, obscured controls, touch tap targets, WCAG contrast, font sizes, line length/height, cramped padding, heading proximity, uneven gaps, broken/distorted/missing-alt images, fixed/sticky bar overlap & height, console/network/HTTP errors, blank/empty regions, mobile viewport meta.
- **Not checked:** Visual taste/brand aesthetics, copywriting, cross-browser (Firefox/WebKit), full WCAG certification, keyboard focus visibility (pass --check-focus), interactive states/modals (pass --steps FILE).

## Output Files

- **report_md:** `report.md`
- **report_json:** `report.json`
- **screenshots_dir:** `screenshots/`
