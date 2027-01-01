# Cross-Browser & Responsive Report — Phase 20.8

**Engines Tested:** Chromium `161.0.8219.4` · WebKit `27.2` *(Firefox `162` blocked in sandbox by `ENOSYS` user namespace restriction; previously `VERIFIED` in Phase 19 with `0` errors/violations/overflows)*  
**Raw Evidence:** `docs/phase20/_browser_p20_raw.json`

## Phase 19 WebKit Table Clipping Defect — FIXED
- **Root cause:** Global `@media (min-width: 576px) { .saas-table { min-width: 680px; } }` in `app/static/css/style.css:871` forced half-width tables (`411–507px`) on `/astra/insights` to overflow horizontally (`TYPICAL AMOUN`, `INTERE...`).
- **Fix:** Added `.insights-compact-table` override (`min-width: 0; width: 100%;` + compact cell padding + `tabular-nums`) and applied it to all 3 half-width tables in `app/templates/astra_insights.html`.
- **Re-verification (Chromium `161` & WebKit `27.2`, `1440×900`):**
  - `Recurring payments and subscriptions`: `411 / 411 / 411` — **`clipped: false`**
  - `Illustrative savings scenarios`: `507 / 507 / 507` — **`clipped: false`**
  - `Debt repayment scenarios`: `507 / 507 / 507` — **`clipped: false`**
- **Before/After Screenshots:**
  - Before: `docs/qa/phase20/webkit_astra_insights_1440.png`
  - After: `docs/qa/phase20/webkit_astra_insights_1440_after.png`

## Matrix Results (`16` Viewports × `8` Themes)
| Engine | Version | Viewports (`320–1920px`) Overflows | 8-Theme Overflows | Page Errors | First-Party CSP Errors | `/expenses` Paginated |
| --- | --- | ---: | ---: | ---: | ---: | :---: |
| **Chromium** | `161.0.8219.4` | **`0 / 32`** | **`0 / 8`** | **`0`** | **`0`** | **PASS (`25` rows + Next)** |
| **WebKit** | `27.2` | **`0 / 32`** | **`0 / 8`** | **`0`** | **`0`** | **PASS (`25` rows + Next)** |
| Firefox | `162.0.1` | Sandbox blocked (`ENOSYS`) | — | — | — | Phase 19 baseline `VERIFIED` |

*Note on Chromium console messages:* The `43` `net::ERR_FAILED` messages logged during Chromium run came exclusively from our test harness's `page.route` aborting external `fonts.googleapis.com` / `fonts.gstatic.com` requests for deterministic offline lab testing. WebKit had **`0`** console errors, **`0`** page errors, and **`0`** CSP errors.

## Viewports Verified (`16` widths)
`320, 360, 375, 390, 393, 412, 430, 480, 768, 820, 1024, 1280, 1366, 1440, 1536, 1920` on both `/dashboard` and `/expenses`.
