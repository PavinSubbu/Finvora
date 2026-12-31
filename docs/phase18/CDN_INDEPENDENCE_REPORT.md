# CDN Independence Report — Finvora 2.0 (Phase 18.5)

**Issue Resolved:** **`P17-06` (RESOLVED)**

## Self-Hosted Vendor Assets (`app/static/vendor/`, All MIT Licensed)
| Asset | Size | License |
| --- | ---: | --- |
| `bootstrap/bootstrap.min.css` (`5.3.3`) | `228 KB` | MIT |
| `bootstrap/bootstrap.bundle.min.js` (`5.3.3`) | `79 KB` | MIT |
| `bootstrap-icons/bootstrap-icons.min.css` (`1.11.3`) | `84 KB` | MIT |
| `bootstrap-icons/fonts/bootstrap-icons.woff2` (`1.11.3`) | `128 KB` | MIT |
| `chartjs/chart.umd.min.js` (`4.4.4`) | `201 KB` | MIT |
| `LICENSES.md` | — | Attribution record |
| **Total `app/static/vendor/`** | **`718.9 KB`** | Zero external JS/CSS CDNs |

- Updated `base.html`, `analytics.html`, `astra_insights.html`, `dashboard.html`, `emi_calculator.html`, and `reports.html`.
- Bumped `app/static/sw.js` to **`finvora-public-shell-v7`** and pre-cached all 5 vendor assets (all private route exclusions preserved).
- Verified `0` remaining `cdn.jsdelivr.net` references in `app/templates/` (`tests/phase18_test.py`).
- **Google Fonts:** Retained with graceful system font fallbacks (`Inter`, `Plus Jakarta Sans`, `Manrope` → system UI sans-serif); zero layout breakage when blocked.

## Live CDN-Blocked Browser Verification (All External Requests Aborted)
- **Chromium (`6/6` core screens):** `dashboard`, `expenses`, `analytics`, `astra_insights`, `calendar`, `emi_calculator` — **`status=200`, `chartOk=true`, `orbOk=true`, `bootCss=true`, `overflow=false`, `0` console/page errors, `6/6` `axe-core` = `0` violations**.
- **Firefox:** Cold `/login` + reload with external requests aborted — **`0` errors**.
- **Visual inspection:** `p18_cdn_blocked_dashboard_1440.png` and `p18_cdn_blocked_analytics_1440.png` render pixel-identically to online Aurora 2.0.
