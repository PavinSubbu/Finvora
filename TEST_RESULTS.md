# Phase 14 Test Results

**Branch:** `phase-14-production-fixes`  
**Environment:** Python 3.14.4 (`.venv`), SQLite isolated temp DBs, Node v26.15.0  
**Production / `expenses.db` touched:** No (SHA-256 verified unchanged across suites)

---

## Automated Suites Executed & Passed

| Test Suite | Passed | Failed | Skipped | Status |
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
| `tests/guest_demo_test.py` | 59 | 0 | 0 | PASS |
| `tests/phase14_test.py` | 85 | 0 | 0 | PASS |
| **Total (12 executed suites)** | **2,454** | **0** | **1** | **PASS** |

Additional verification commands run and passed:
- `.venv/bin/python -m compileall -q app config scripts tests` — exit 0
- `node --check` on `app.js`, `auth.js`, `reports.js`, `receipts.js`, `dashboard.js`, `analytics.js`, `astra_insights.js`, `statements.js`, `sw.js` — exit 0
- Template `url_for()` link audit — 0 broken endpoints
- Leftover debug scan (`console.log(`, `TODO`, `FIXME`, `HACK`, `XXX`, `debugger`) — 0 matches
- Report Center matrix — all 21 downloads (7 report types × CSV, XLSX, PDF) returned HTTP 200 with `X-Content-Type-Options: nosniff` and `Content-Disposition: attachment`

## Suites Not Passing / Not Runnable Locally (Environment Gaps)

| Suite / Tool | Reason |
| --- | --- |
| `tests/phase11_test.py` | Exit 1 — `pytesseract` not installed in local `.venv` (optional `requirements-ocr.txt`). |
| `tests/phase12_13_test.py` | Exit 1 — `numpy` not installed in local `.venv` (optional `requirements-ocr.txt`). |
| `tests/phase6_postgres_test.py` | Not executed — requires an isolated PostgreSQL / Neon staging database. |
| `tests/phase10b_ollama_test.py`, `tests/phase10e_ollama_test.py` | Not executed — requires a running local Ollama server. |
| Playwright (Chromium, Firefox, WebKit) & `axe-core` | Not executed — Playwright, Chromium, WebKit, and `axe-core` are not installed in this environment. No browser screenshots were captured here. |

## Issues Caught & Resolved During Regression Runs

1. `tests/phase8_migration_test.py`, `tests/phase9_migration_test.py`, `tests/phase10c_test.py` failed initially due to hardcoded `0009_phase12_final` head and ORM `User` inserts at intermediate revisions `0001`/`0002` — updated to dynamic Alembic head + revision-safe SQL.
2. `tests/phase8_multiuser_test.py` expected `"Logout All"` — updated to `"Sign Out of All Devices"`.
3. `tests/phase9_test.py` expected old international INR grouping (`₹120,000.00`, `₹106,618.53`) and dashboard text contracts — updated INR assertions to Indian grouping (`₹1,20,000.00`, `₹1,06,618.53`) and preserved concise dashboard KPI label clarity.
4. `tests/phase10a_test.py` expected `"ASTRA"` in `DEFAULT_SYSTEM_PROMPT` — updated to `"Finvora AI"`.
5. `tests/phase10d_test.py` expected heading `"Finvora AI Financial Intelligence"` — restored heading text (without `Phase 10D` badge).
6. `tests/phase14_test.py` caught a **third** duplicate inline demo countdown `<script>` at the bottom of `app/templates/base.html` — removed.
