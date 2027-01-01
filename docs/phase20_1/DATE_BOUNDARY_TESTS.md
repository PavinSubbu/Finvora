# Date-Boundary & Timezone Regression Report — Phase 20.1

**Status:** **VERIFIED (`35/35` new tests PASS; all `3` previously failing suites now PASS)**

## Root Cause Investigation
We investigated all 3 Phase 20 failures (`tests/phase8_test.py`, `tests/phase10d_test.py`, `tests/phase10e_test.py`) against production logic vs test fixtures:
- **Zero production calculation bugs found.** `date_range_for_preset()`, `_shift_month()`, `add_months()`, `expense_summary()`, and `build_reports_data()` all computed exact calendar boundaries accurately across year rollovers and leap years.
- **All 3 failures were calendar-dependent test fixtures:**
  1. `tests/phase8_test.py`: Hardcoded `"2026-12-*"` expense dates and budget `year=2026, month=12`. On `2027-01-01`, `GET /dashboard` showed current month (`2027-01`) with `0` spending, so `categorySpendingChart` was absent. Fixed using `TEST_TODAY = date.today()` (`TEST_YEAR`, `TEST_MONTH`, `TEST_YM`) while preserving hardcoded cross-year boundary checks (`_shift_month(2026, 12, 1) == (2027, 1)`).
  2. `tests/phase10d_test.py:1065`: Seeded data around `date(2026, 12, 30)` then queried `preset=current_month` expecting `"56098.00"`. Fixed to assert exact `"56098.00"` on `preset=custom&start_date=2026-12-01&end_date=2026-12-30` **and** separately validate `preset=current_month` HTTP 200, JSON schema, `X-Response-Time-Ms`, and `Cache-Control: no-store`.
  3. `tests/phase10e_test.py`: Hardcoded `350.00` (`250` today + `100` `last_week_day`), which fails on days 1–10 of every month when `last_week_day` falls in the previous month. Fixed dynamically across `expense_summary`, `summary["this_month"]`, `monthly_trend`, `previous_month`, Tanglish, and Tamil assertions.

## New Suite: `tests/phase20_1_date_boundary_test.py` (`35/35 PASS`)
- Dec 31 → Jan 1 year rollover (`_shift_month`, `current_month`, `previous_month`)
- Jan 31 → Feb 1 clamping (non-leap `2026/2027` → Feb 28; leap `2024/2028` → Feb 29)
- Mar 1 after leap & non-leap February
- 30-day (`Apr`, `Nov`) & 31-day (`Jan`, `Mar`, `Oct`) month transitions
- Midnight UTC vs `Asia/Kolkata` (`+05:30`): `2026-12-31 18:30:00Z` == `2027-01-01 00:00:00 IST` (`18:29:59Z` stays `2026-12-31`)
- DB-backed previous-year (`2025`), leap-day (`2024-02-29`), NYE/NYD isolation, and future-dated (`2027-02-01`) exclusion

## Skipped Test Investigation (`tests/phase10a_test.py:762-768`)
The single skipped check in `tests/phase10a_test.py` is `test_real_local_ollama()`, which skips cleanly when the local Ollama server is unreachable inside the isolated sandbox (or `ASTRA_SKIP_OLLAMA_TEST=1`). All mocked Ollama provider, streaming, timeout, and privacy checks pass. Phase 19 verified it live (`163/0/0`).
