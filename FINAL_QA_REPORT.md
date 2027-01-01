# Phase 15 Final QA Report

**Branch:** `phase-14-production-fixes`  
**Recommendation:** **NOT READY FOR DEPLOYMENT** *(see Section 5 — Remaining Gates)*

---

## 1. Previously Reported Bug Verification Matrix

| Scenario | Chromium | Firefox | WebKit | Evidence |
| --- | --- | --- | --- | --- |
| Wrong confirmation password → retry & register without refresh | PASS | PASS | BLOCKED | `disabled=False`, text stayed `'Create Free Account'`, retry succeeded → `/login` |
| Consecutive CSV, Excel & PDF downloads without refresh | PASS | PASS | BLOCKED | `csv:578B`, `xlsx:2464B`, `pdf:44935B`; button `disabled=False` after every download |
| Finvora Insights loading HTTP 200 with demo data | PASS | PASS | BLOCKED | `status=200`, forecast `'₹33,000.00'`, `[object Object]` fixed |
| Profile & Settings very long email address | PASS | PASS | BLOCKED | `0px` horizontal overflow at both `375px` & `1440px` |
| `1024px` tablet header overflow | PASS | PASS | BLOCKED | `scrollWidth: 1024, innerWidth: 1024, overflow: 0, headerOverflow: 0` |
| Large Indian currency values (`₹1,25,50,000.75`, `₹99,99,99,999.99`, `-₹5,500.00`) | PASS | PASS | BLOCKED | Verified in Python unit check + visual screenshots |
| Dark mode `Review Budget` button on overspent alert | PASS | — | BLOCKED | Verified visible & high-contrast red button in `chromium_dashboard_1440_dark_overspent.png` |
| Calendar ARIA grid structure | PASS | PASS | BLOCKED | `grids: 1, rows: 6, headers: 7, cells: 35` |
| Guest demo reset confirmation dialog | PASS | PASS | BLOCKED | Native confirm dialog triggered cleanly; dismiss preserved session |
| Guest upload restrictions disabled | PASS | PASS | BLOCKED | `/receipts` browse/camera buttons and `/statements` input/button disabled |
| Offline AI monthly income question | PASS | PASS | BLOCKED | Returned exact `₹50,000.00` branded `Finvora AI` |
| Offline & online reconnection | PASS | — | BLOCKED | Recovered cleanly back to dashboard with `₹1,25,000.00` |
| Legacy DB ownership migration (`manage_owner.py` pre-`0010`) | PASS (SQLite) | — | — | Verified in `phase8_migration_test` (53/53) & `phase14_test` (85/85); PostgreSQL staging still pending |

## 2. End-to-End Customer Journey (Chromium, Isolated Account)

| Step | Result | Details |
| --- | --- | --- |
| Register permanent account | PASS | Redirected to `/login` with success flash |
| Login permanent account | PASS | Landed on `/dashboard` |
| Add Income (`₹1,25,000.00`) | PASS | Displayed `1,25,000.00` |
| Add Expense (`₹12,500.50`) | PASS | Displayed `12,500.50` |
| Create Budget (`₹50,000.00`) | PASS | Remaining computed as exact `₹37,499.50` |
| Create Savings Goal (`₹2,00,000.00`) + `₹10,000.00` contribution | PASS | Both totals rendered accurately |
| Add Debt (`₹5,00,000.00` @ 9.5%, 60 months) | PASS | `SBI Home Loan` saved |
| Calculate EMI | PASS | App returned **`₹10,500.93`**, matching independent Decimal formula (`P*r*(1+r)^n/((1+r)^n-1)`) |
| Upload Synthetic Receipt (real Tesseract OCR) | PASS | Extracted exact **`615.50`** from `DejaVuSans` PNG receipt |
| Import Synthetic Bank Statement CSV | PASS (manual check of output) | Preview rendered all 3 rows (`450.00`, `120.00`, `15000.00`); automated check falsely failed because `<input>.value` isn't in `inner_text()` |
| View Analytics | PASS | Displayed `₹1,25,000.00` |
| Ask Finvora AI | PASS | Returned verified `₹1,25,000.00` income |
| Download CSV Report | PASS | Non-empty file downloaded |
| Logout & Login Again | PASS | All records (`1,25,000.00`, `12,500.50`, `50,000.00`, `37,499.50`, `5,00,000.00`) persisted |
| Offline → Online Reconnect | PASS | Dashboard reloaded cleanly with data intact |

## 3. Visual Inspection Highlights (`docs/qa/phase15/`)

- **Dashboard (`1440px` light & dark):** Currency values now display completely (`₹50,000.00`, `₹33,000.00`, `-₹5,500.00`, `₹35,000.00`, `₹5,000.00`, `₹99,000.00`); compact pill badges; high-contrast `Review Budget` button.
- **Finvora Insights (`1440px` light & dark):** Clean forecasts and charts; `[object Object]` and legacy `"Cloud Expense Tracker"` strings completely removed.
- **Reports (`1440px` dark):** Crisp Chart.js dark-mode rendering, `₹` axes, balanced `CSV, Excel & PDF` Report Center.
- **Mobile (`390px`, `375px`):** Long emails wrap cleanly; cards stack neatly; bottom nav respects spacing.
- **Finvora AI (`1440px` dark):** Clean offline notice, no duplicate status pill, `Finvora AI` message badge.

## 4. Minor Open Issues Found

1. **`2px` horizontal overflow at `320x640`** (`scrollWidth: 322, innerWidth: 320`) across Chromium & Firefox (0px overflow at all widths `>= 360px`).
2. **2 Firefox service-worker console errors on cold `/login` load:** `sw.js` line 81 intercepting `/static/icons/icon.svg` and `/static/icons/favicon.svg`.
3. **Remaining `axe-core` `serious` items:** 11 `color-contrast` nodes (`savings` dark, `calendar` light, `receipts` light) and `label-content-name-mismatch` on `#notificationBellBtn` / `#insightsAlertsBell`.
4. **Insights table headers (`TYPIC`, `INTERES`)** still scroll horizontally inside narrow half-width cards (now keyboard-focusable with `tabindex="0"`).

## 5. Remaining Gates Before Deployment

1. Install WebKit OS libraries (or run in CI) and verify WebKit CSV/XLSX/PDF downloads.
2. Build Docker image (`docker build -t finvora:release .`) and re-run `phase11_test.py` + `phase12_13_test.py` inside container.
3. Run `tests/phase6_postgres_test.py` and `flask db upgrade head` against an isolated Neon PostgreSQL staging branch.
4. Resolve the remaining `2px` `320px` overflow, 2 Firefox `sw.js` icon fetch warnings, and remaining `serious` `axe-core` items.
