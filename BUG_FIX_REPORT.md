# Phase 14 Bug Fix Report

## 1. Finvora Insights HTTP 500 (`TypeError: float + Decimal`)
- **Severity:** Critical
- **Affected File:** `app/ai/anomaly_engine.py` (`_quartiles`, `_large_expense_candidate`)
- **Reproduced Error:** `TypeError: unsupported operand type(s) for +: 'float' and 'decimal.Decimal'`
- **Root Cause:** `_quartiles()` converted `Decimal` expense amounts into Python `float`s (`sorted(float(v) for v in values)`), then `_large_expense_candidate()` computed `q2(q3 + Decimal("1.5") * iqr)` whenever `mad == 0` and `iqr > 0`.
- **Fix:** Kept `_quartiles()` strictly in `Decimal` precision quantized with `q2()`, added explicit single-element handling, and guarded `q3 is not None and iqr > 0`.
- **Verification:** Covered in `tests/phase14_test.py` (empty, single, zero-variance, positive-IQR, and large-value `ROUND_HALF_UP` cases) plus HTTP 200 checks on `/astra/insights` and `/astra/insights/api/overview`.

## 2. Registration Submit Button Stuck on `"Creating account..."`
- **Severity:** High
- **Affected File:** `app/static/js/app.js` (`initPageLoadingIndicator`, `initFormSubmitSpinners`)
- **Root Cause:** Global document-level `submit` listeners unconditionally disabled the submit button and activated the loading bar even when `auth.js` called `event.preventDefault()` on password mismatch or when native HTML5 validation failed.
- **Fix:** Added guards for `event.defaultPrevented`, `data-download-form`, `data-no-loading`/`data-no-spinner`, and `!form.noValidate && !form.checkValidity()`. Added `restoreSubmitButton()` helper called on `pageshow`.
- **Verification:** Static and syntax checks pass (`node --check`, `tests/phase14_test.py`). Interactive browser verification remains pending Playwright setup.

## 3. Report Center Download Button Stuck on `"Preparing..."`
- **Severity:** High
- **Affected Files:** `app/templates/reports.html`, `app/static/js/app.js`, `app/routes/phase9.py`
- **Root Cause:** GET download form `<form action="/reports/download">` triggered the global submit-spinner lock without navigating away from the page, leaving the button permanently disabled and the loading bar stuck.
- **Fix:** Marked the form with `data-download-form="true"` and implemented `initDownloadForms()` using `fetch` + typed `Blob` download (`text/csv;charset=utf-8` for CSV, PDF, XLSX), client-side date validation, HTML/redirect detection, delayed `URL.revokeObjectURL(..., 1500)` for WebKit compatibility, user-facing error/success feedback, and guaranteed `restoreSubmitButton()` in `finally {}`. Added `X-Content-Type-Options: nosniff` and explicit UTF-8 bytes encoding on CSV responses.
- **Verification:** All 21 report downloads (7 report types × CSV/XLSX/PDF) return HTTP 200 with safe headers in `tests/phase14_test.py`.

## 4. Legacy Database Owner Backfill Failing on Missing `users.is_guest`
- **Severity:** Critical (upgrades from pre-`0010` databases)
- **Affected File:** `scripts/manage_owner.py`
- **Reproduced Error:** `SELECT ... users.is_guest, users.demo_expires_at, users.onboarding_completed FROM users WHERE users.email = ?` failed with missing-column error when running between revisions `0001_multiuser_foundation` and `0002_enforce_expense_owner`.
- **Root Cause:** `manage_owner.py` used `User.query.filter_by(...)`, `User(...)`, and `User.query.count()`, which reflect the latest ORM model instead of the columns present at the active Alembic revision.
- **Fix:** Added `_table_columns()`, `_find_user_by_email()`, `_insert_legacy_safe_user()`, and `_update_legacy_safe_user()` using parameterized SQL filtered strictly to existing columns. Replaced `User.query.count()` in `show_status()`.
- **Verification:** Full legacy DB lifecycle verified in `tests/phase8_migration_test.py` (53/53) and `tests/phase14_test.py`.

## 5. Outdated Automated Test Expectations
- **Severity:** Medium
- **Affected Files:** `tests/phase8_migration_test.py`, `tests/phase9_migration_test.py`, `tests/phase10c_test.py`, `tests/phase12_13_test.py`, `tests/phase8_multiuser_test.py`, `tests/phase9_test.py`
- **Root Cause:** Migration tests hardcoded `0009_phase12_final` after `0010_guest_demo_mode` became head, and inserted ORM `User` rows at intermediate revisions `0001`/`0002`. Content assertions still expected `Logout All` and international INR grouping (`₹120,000.00`).
- **Fix:** Derived expected Alembic head dynamically via `ScriptDirectory.get_current_head()`, inserted intermediate fixture users with revision-compatible SQL, and updated text/format assertions to match Phase 14D requirements without weakening test rigor.

## 6. Duplicate Scripts & Branding/Currency Bugs
- **Severity:** Medium
- **Affected Files:** `app/templates/base.html`, `app/services/finance.py`, `app/static/js/reports.js`, `app/ai/rules_provider.py`, `app/static/css/style.css`
- **Findings:**
  - `base.html` rendered **3 identical inline demo countdown `<script>` blocks** (removed all 3 and consolidated into `initDemoCountdown()` in `app.js`).
  - `format_money()` rendered `₹-5,500.00` instead of `-₹5,500.00` and used international grouping (`₹100,000.00`) instead of Indian grouping (`₹1,00,000.00`).
  - `reports.js` displayed hardcoded `$` instead of the user's dynamic currency symbol (`₹`) and used light-only chart colors.
  - `rules_provider.py` still used `ASTRA` in Tamil replies.
  - `.mobile-more-link` contained a duplicate typo `font-size: 0.08rem;`.
- **Fix:** All fixed cleanly and verified via `tests/phase14_test.py`.
