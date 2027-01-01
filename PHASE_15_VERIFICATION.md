# Phase 15 — Independent Runtime Verification Summary

**Branch:** `phase-14-production-fixes`  
**Status:** Verification executed locally; **not pushed, merged, or deployed**.  
**Final Recommendation:** **NOT READY FOR DEPLOYMENT** *(pending WebKit OS deps, Docker build, staging PostgreSQL execution, and final 2px 320px / minor axe-core cleanup)*

---

## 1. Environment Setup Executed

| Component | Status | Notes |
| --- | --- | --- |
| Existing virtualenv (`.venv`) | PASS | Python 3.14.4 |
| `requirements-ocr.txt` | PASS | Installed `pytesseract 0.3.13`, `pillow 13.0.0`, `opencv-python-headless 5.1.0.95`, `pymupdf 2.3`, `numpy 2.6.0` |
| Local Tesseract 5 + languages | PASS | `.local/tesseract/tesseract` verified with `eng`, `tam`, `osd` |
| Playwright (`.venv`) | PASS | Installed `playwright 1.66.1` + Chromium, Firefox, WebKit binaries |
| `axe-core` | PASS | Installed into `/tmp/phase15-axe` (not committed to repo) |
| Docker | BLOCKED | `docker` binary not installed on host |
| PostgreSQL | BLOCKED | `psql` / `postgres` / `initdb` not installed on host |

## 2. Exact Executed Test Counts

### Python Regression Suites (14 executed, 1 blocked)

| Suite | Passed | Failed | Skipped | Status |
| --- | ---: | ---: | ---: | --- |
| `tests/phase8_test.py` | 271 | 0 | 0 | PASS |
| `tests/phase8_multiuser_test.py` | 130 | 0 | 0 | PASS |
| `tests/phase8_migration_test.py` | 53 | 0 | 0 | PASS |
| `tests/phase9_test.py` | 693 | 0 | 0 | PASS |
| `tests/phase9_migration_test.py` | 61 | 0 | 0 | PASS |
| `tests/phase10a_test.py` (`ASTRA_SKIP_OLLAMA_TEST=1`) | 157 | 0 | 1 | PASS |
| `tests/phase10b_test.py` | 236 | 0 | 0 | PASS |
| `tests/phase10c_test.py` | 253 | 0 | 0 | PASS |
| `tests/phase10d_test.py` | 251 | 0 | 0 | PASS |
| `tests/phase10e_test.py` | 205 | 0 | 0 | PASS |
| `tests/phase11_test.py` (real Tesseract eng+tam OCR) | 117 | 0 | 0 | PASS |
| `tests/phase12_13_test.py` (uploads, CSV/PDF, XLSX, PWA) | 58 | 0 | 0 | PASS |
| `tests/guest_demo_test.py` | 59 | 0 | 0 | PASS |
| `tests/phase14_test.py` | 85 | 0 | 0 | PASS |
| **Total Python suites (14)** | **2,629** | **0** | **1** | **PASS** |
| `tests/phase6_postgres_test.py` | — | — | — | BLOCKED (no local PostgreSQL) |

### Playwright Browser QA (Chromium, Firefox, WebKit)

| Group | Passed | Failed | Blocked | Notes |
| --- | ---: | ---: | ---: | --- |
| Chromium bug/feature checks | 15 | 0 | 0 | All 15 passed |
| Firefox bug/feature checks | 14 | 0 | 0 | All 14 passed |
| Chromium E2E customer journey | 14 | 1 | 0 | Statement CSV **did** parse all 3 rows (`450.00`, `120.00`, `15000.00`); test checked `inner_text()` instead of `<input>.value` |
| WebKit | 0 | 0 | 1 | Missing OS libs (`libevent-2.1-7t64`, `libavif16`, `libmanette-0.2-0`, `gstreamer1.0-libav`) |
| **Total Playwright assertions** | **43** | **1** | **1** | WebKit launch error counted as 1 fail in script summary (`passed=43 failed=2`) |

## 3. Real Defects Discovered & Fixed in Phase 15

1. **`[object Object]` in Finvora Insights** (`app/static/js/astra_insights.js`): `item.date_range` object converted directly with `String()`. Fixed to format `"YYYY-MM-DD to YYYY-MM-DD"`.
2. **Legacy `"Cloud Expense Tracker"` disclaimer** (`app/ai/financial_health.py`): Replaced with `"Finvora"`.
3. **Legacy `"ASTRA"` message labels** (`app/static/js/astra.js`, `app/routes/astra.py`): Replaced with `"Finvora AI"`.
4. **Truncated KPI currency (`₹50,000....`) on `1440px`** (`app/templates/dashboard.html`): Switched primary KPI grid from `col-xxl-2` to `col-12 col-sm-6 col-lg-4`.
5. **Remaining Budget pill badge wrapping into large oval** (`app/templates/dashboard.html`): Separated plain muted budget label from crisp `nowrap` percentage pill.
6. **Sticky sidebar Sign Out / Exit Demo pushed below laptop viewport** (`app/static/css/style.css`): Added `overflow-y: auto` to `.sidebar`.
7. **Duplicate `Demo Mode (Offline Rules)` pill** (`app/templates/astra.html`): Hidden redundant `#astraPhaseStatus` when matching `#astraProviderStatus`.
8. **Grammar `"1 days before"`** (`app/templates/calendar.html`): Fixed to `"7, 3, and 1 day before"`.
9. **Accessibility violations fixed** (`app/templates/base.html`, `app/templates/astra_insights.html`, `app/static/js/astra.js`, `app/static/css/style.css`): Added `tabindex="0" role="region"` to Insights scrollable tables (eliminated all 6 `scrollable-region-focusable` violations), tightened contrast tokens (reduced `color-contrast` violations from 65 → 11 nodes), adjusted bell/conversation labels.

## 4. Screenshots Captured

28 screenshots saved under [`docs/qa/phase15/`](file:///home/pavin/AstraFinance-AI/docs/qa/phase15/) covering `dashboard`, `insights`, `reports`, `budget`, `savings`, `debts`, `calendar`, `receipts`, `statements`, `astra`, `profile`, `settings`, `analytics`, `planner`, `emi`, `login`, `register`, and `offline` in light/dark themes across `320px`, `375px`, `390px`, `768px`, `844x390` landscape, `1024px`, and `1440px`, plus Firefox comparison screenshot.
