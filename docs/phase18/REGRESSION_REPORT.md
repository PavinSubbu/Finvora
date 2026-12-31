# Regression Report — Finvora 2.0 (Phase 18.12)

**Date:** 2026-12-31 | **Total Suites:** **`17` runnable (`17/17` exit `0`)**
**Totals:** **`2,773 passed, 0 failed, 1 skipped`** *(up from `2,740` in Phase 17; `+33` new Phase 18 regression tests).*

| Suite | Exit | Passed | Failed | Skipped | Duration (s) |
| --- | ---: | ---: | ---: | ---: | ---: |
| `tests/phase8_test.py` | 0 | 271 | 0 | 0 | 8.06 |
| `tests/phase8_multiuser_test.py` | 0 | 130 | 0 | 0 | 3.03 |
| `tests/phase8_migration_test.py` | 0 | 53 | 0 | 0 | 11.56 |
| `tests/phase9_test.py` | 0 | 693 | 0 | 0 | 3.67 |
| `tests/phase9_migration_test.py` | 0 | 61 | 0 | 0 | 7.89 |
| `tests/phase10a_test.py` | 0 | 157 | 0 | 1 | 0.81 |
| `tests/phase10b_test.py` | 0 | 236 | 0 | 0 | 2.21 |
| `tests/phase10c_test.py` | 0 | 253 | 0 | 0 | 5.28 |
| `tests/phase10d_test.py` *(re-run after Chart.js self-host update)* | 0 | 251 | 0 | 0 | ~2.1 |
| `tests/phase10e_test.py` | 0 | 205 | 0 | 0 | 2.17 |
| `tests/phase11_test.py` *(re-run after `PYTESSERACT_AVAILABLE` cache key fix)* | 0 | 117 | 0 | 0 | ~9.9 |
| `tests/phase12_13_test.py` | 0 | 58 | 0 | 0 | 7.71 |
| `tests/guest_demo_test.py` *(exact printed summary)* | 0 | 59 | 0 | 0 | 2.10 |
| `tests/phase14_test.py` *(updated SW `v7` assertion)* | 0 | 85 | 0 | 0 | 4.58 |
| `tests/phase16_test.py` *(updated SW `v7` assertion)* | 0 | 61 | 0 | 0 | 1.18 |
| `tests/phase16_2_test.py` | 0 | 50 | 0 | 0 | 2.50 |
| **`tests/phase18_test.py` (NEW)** | 0 | **33** | 0 | 0 | 5.16 |
| **Total** | **17/17** | **2,773** | **0** | **1** | **~80 s** |

## Real Defects Caught & Fixed During Phase 18 Verification
1. **`app/ai/request_snapshot.py`:** `_detach_row()` replaced manual field list after missing `Reminder.is_recurring`.
2. **`app/ai/alerts_engine.py`:** Kept `get_or_create_preferences()` returning real ORM object for `update_preferences()` persistence.
3. **`app/ai/insights_service.py`:** Keyed `existing_forecasts` with `str(horizon)` (preventing `UNIQUE` constraint autoflush error) and preserved `committed: True` contract.
4. **`app/receipts/ocr_engine.py`:** Added `PYTESSERACT_AVAILABLE` to `get_ocr_status()` TTL cache key (caught by `phase11_test.py` graceful degradation check).
5. **Browser CDN-blocked + CSP QA:** `6/6` screens (`dashboard`, `expenses`, `analytics`, `astra_insights`, `calendar`, `emi_calculator`) = `0` overflows, `0` console/page errors, `0` script CSP errors, `6/6` `axe-core` = `0` violations, SW `finvora-public-shell-v7` active (`0` private cached), Firefox cold-load `0` errors.
