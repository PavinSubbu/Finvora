# Browser Compatibility Report — Finvora 2.0 (Phase 17.12)

| Browser Engine | Version / State | Status | Evidence |
| --- | --- | --- | --- |
| **Chromium** | Playwright `chromium-1260` | **`VERIFIED`** | `20/20` routes HTTP `200`, `46/46` `axe-core` scans = `0` violations, `96/96` responsive checks = `0` overflows, SW `finvora-public-shell-v6` active (`0` private cached), **`0` console errors**, **`0` page errors**. |
| **Firefox** | Playwright `firefox-1589` | **`VERIFIED` (core)** | `7/7` routes (`login`, `offline`, `dashboard`, `expenses`, `analytics`, `debts`, `settings`) HTTP `200`, **`0` JS/page/SW errors**. Note: during rapid multi-page navigation, Firefox logged `10` transient `NS_BINDING_ABORTED` (`status=2152398850`) font-download cancellations on `/login` (not app errors; cold-load verification recorded separately). |
| **WebKit** | Playwright `webkit-2413` cached | **`BLOCKED`** | Missing OS libraries (`libevent-2.1-7t64`, `libavif16`, `libmanette-0.2-0`, `gstreamer1.0-libav`). Requires `sudo .venv/bin/playwright install-deps webkit`. |
| **Real Safari / iPhone** | Not tested | **`NOT TESTED`** | Cannot be claimed from Playwright WebKit emulation. |

## Visual Screenshot Inspection (Phase 17 Live Captures)
- `p17_dashboard_1440.png` — Crisp Aurora hero, amber Living Orb (`Approaching Budget Limit`), exact `-₹5,500.00` cash flow, `91.67%` alert strip, 3-column KPIs.
- `p17_expenses_1440.png` — Crisp hero, 4-tile summary strip, glass filter bar, quick category chips, avatar table, sort controls.
- `p17_analytics_1440.png` — Zero INR truncation, balanced 4-tile comparison strip & 3×2 KPI grid.
- `p17_dashboard_390.png` — Native-feel mobile topbar, demo banner, centered Living Orb, 5-tab glass bottom nav.
- `p17_offline_390.png` — Dead-center Aurora offline card with geometric `F` monogram, zero CDN dependencies.
