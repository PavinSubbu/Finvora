# Phase 14 Changelog — Production Readiness & Bug Fixes

**Branch:** `phase-14-production-fixes`  
**Base commit:** `49b701b` (`main`)  
**Status:** Implemented locally (not pushed or deployed)

---

## Phase 14A — Critical Backend & Frontend Bug Fixes

- **`app/ai/anomaly_engine.py`**: Fixed `TypeError` in `_large_expense_candidate` caused by `_quartiles()` converting `Decimal` values to `float`. Preserved exact `Decimal` arithmetic (`ROUND_HALF_UP` via `q2`) across empty, single-item, zero-variance, positive-IQR, and large-value datasets.
- **`app/static/js/app.js`**:
  - Fixed stuck submit buttons on validation failure (e.g., mismatched registration passwords) by checking `event.defaultPrevented`, native `form.checkValidity()`, and explicit opt-out attributes before activating loading bars or disabling buttons.
  - Added resilient `initDownloadForms()` handler using `fetch` + typed `Blob` download with delayed `URL.revokeObjectURL()` (1500 ms) for WebKit/Safari CSV compatibility, client-side date-range checks, redirect/HTML-error detection, and guaranteed button restoration in `finally {}` for consecutive downloads.
  - Consolidated `initConfirmActionModal()`, `initDemoResetConfirm()`, and `initDemoCountdown()` into `app.js`.
- **`app/routes/phase9.py`**: Encoded CSV downloads cleanly as UTF-8 bytes and added `X-Content-Type-Options: nosniff` header to `report_download()`.
- **`scripts/manage_owner.py`**: Removed ORM queries/inserts that referenced columns added in later migrations (notably `users.is_guest`, `demo_expires_at`, `onboarding_completed`). Added schema-introspected parameterized SQL helpers so legacy owner backfill works cleanly at revision `0001_multiuser_foundation` and upgrades to head without losing data.
- **Test suites updated** (no assertions weakened):
  - `tests/phase8_migration_test.py` — derives expected Alembic head dynamically; inserts revision-0001 public user using 0001-era columns.
  - `tests/phase9_migration_test.py` — derives expected Alembic head dynamically; inserts revision-0002 fixture user using 0002-era columns.
  - `tests/phase10c_test.py` — derives expected Alembic head dynamically.
  - `tests/phase12_13_test.py` — tests `0008 -> 0009 -> 0008 -> 0009 -> head`.
  - `tests/phase8_multiuser_test.py` — updated `Logout All` text check to `Sign Out of All Devices`.
  - `tests/phase9_test.py` — updated INR assertions to Indian digit grouping (`₹1,20,000.00`, `₹1,06,618.53`).

## Phase 14B — Responsive UI Fixes

- **`app/static/css/style.css`**:
  - Added `min-width: 0` across `.saas-card`, `.kpi-card`, `.main-content`, `.main-wrapper`, and Bootstrap grid columns.
  - Wrapped long email addresses safely in Profile (`.profile-email-display`), Settings (`.settings-email`, responsive `.settings-row`), and topbar dropdown (`.profile-dropdown-menu`).
  - Contained tablet topbar width (`768px–1199px`) with responsive `.topbar-search` clamping and hiding `.profile-meta` below `992px`.
  - Fixed currency wrapping using `tabular-nums` and responsive `clamp()` sizing on `.kpi-value` / `.kpi-currency`.
  - Added `max-width: 100%; overflow: hidden;` on `.chart-container` and `max-width: 100% !important` on canvases.
  - Enforced minimum `44px` height on mobile bottom navigation links/buttons and safe-area-inset bottom padding.
  - Added `scroll-padding-bottom: 6rem` and input `scroll-margin` for mobile virtual keyboards.
  - Fixed duplicate `font-size: 0.08rem` typo on `.mobile-more-link`.
- **`app/static/css/astra_insights.css`**: Added `min-width: 0` and canvas overflow containment for small screens (`320px–480px`).

## Phase 14C & 14D — UI/UX, Branding & Content Corrections

- **`app/services/finance.py`**: Updated `format_money()` to use Indian 3-2-2 digit grouping for INR (`₹1,000.00`, `₹10,000.00`, `₹1,00,000.00`, `₹10,00,000.00`) and place minus signs before currency symbols (`-₹5,500.00`, `-$5,500.00`).
- **`app/static/js/reports.js`**: Replaced hardcoded `$` symbols with dynamic `<meta name="currency-symbol">`, `en-IN` formatting, `-₹` sign placement, and dark-mode-aware Chart.js colors.
- **`app/templates/dashboard.html`**: Consolidated redundant KPI cards (removed duplicate monthly expense and remaining budget cards), replaced `"Jump into Phase 9 planning tools"` with `"Planning Tools"`, and replaced `btn-outline-dark` with theme-aware buttons on budget alerts.
- **`app/templates/astra_insights.html`**: Removed internal `Phase 10D` badge.
- **`app/templates/reports.html`**: Updated Report Center text/badge to `CSV, Excel & PDF`, added `data-download-form="true"`, balanced responsive column widths, and added `aria-label="Download report"`.
- **`app/templates/profile.html` & `app/templates/settings.html`**: Standardized `"Sign Out of All Devices"`, updated `"Reports & Exports"`, removed technical database engine labels from customer-facing UI (preserved on `/healthz` & `/readyz`).
- **`app/templates/auth/login.html` & `app/templates/auth/register.html`**: Removed duplicate top `auth-choice-group` action bar while preserving single clear **Sign In**, **Create Free Account**, and **Try Live Demo** actions.
- **`app/templates/receipts.html`**: Replaced `"100% locally"` / `"Local Only"` copy with accurate explanation of server-side Tesseract OCR (no third-party cloud OCR) and optional receipt image retention.
- **`app/templates/base.html`**: Removed **3 duplicate inline demo countdown `<script>` blocks**; replaced technical DB badge in sidebar footer with `"Private Workspace"`.
- **`app/templates/budget.html`**: Replaced hardcoded `bi-currency-rupee` icon with dynamic `current_user.display_currency_symbol`.

## Phase 14E — Dark Mode & Accessibility (WCAG 2.2 AA Targets)

- Darkened light-mode `--text-secondary` to `#475569` (~7.0:1 on white) and brightened dark-mode `--text-secondary` to `#cbd5e1` (~11:1 on `#111827`); fixed `.nav-section-label`, `.topbar-search .search-icon`, placeholders, subtle badges, outline buttons, alerts, disabled inputs, and demo banner contrast.
- Added accessible `aria-label` attributes to progress bars in `dashboard.html`, `budget.html`, and `reports.html`, and to the Report Center download button.
- Added `<div class="calendar-row" role="row">` wrappers (with `display: contents`) in `calendar.html` for valid ARIA grid structure.
- Added `for="profileEmail"` / `id="profileEmail"` association in `profile.html`.
- Removed nested `role="button" tabindex="0"` from `#receiptDropzone` in `receipts.html` and updated `app/static/js/receipts.js` click handling.
- Added `tabindex="0" role="region" aria-label="Monthly repayment breakdown schedule"` to `.planner-schedule-wrap` in `repayment_planner.html`.

## Phase 14F — Finvora AI & Guest Demo Improvements

- **`app/ai/rules_provider.py`**:
  - Added deterministic offline answers for **available cash flow**, **category-wise spending breakdown**, **upcoming payments** (distinct from EMI total when detailed data exists), and **total savings** queries.
  - Updated English, Tanglish, and Tamil greetings to clearly state when external AI is unavailable.
  - Updated Tamil offline branding from `ASTRA` to `Finvora AI`.
- **`app/templates/base.html` & `app/static/js/app.js`**: Added confirmation dialog (`data-confirm-message`) before resetting guest demo data and clarified session expiration (`"Expires in MM:SS"`).
- **`app/templates/receipts.html` & `app/templates/statements.html`**: Clearly disabled file upload and camera controls during Guest Demo Mode with an explanation banner and conversion link.

## Phase 14H — Performance & Code Quality

- **`app/static/sw.js`**: Bumped `SHELL_CACHE` from `finvora-public-shell-v2` to `finvora-public-shell-v3` so clients receive updated CSS/JS immediately while keeping all private routes uncached.
- Verified 0 broken `url_for()` links across all Jinja templates and 0 leftover debug `console.log`/`TODO`/`FIXME` entries.
- Added `tests/phase14_test.py` regression suite covering all Phase 14 fixes.
