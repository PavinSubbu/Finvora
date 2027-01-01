# Regression Report — Phase 20.12

**Date:** 2027-01-01  
**Python:** `3.14.4` (`.venv`), bundled Tesseract `5.5.0` (`eng`, `osd`, `tam`), local disposable PostgreSQL `18`

## Suite Results
| Suite | Exit | Passed | Failed | Skipped | Notes |
| --- | ---: | ---: | ---: | ---: | --- |
| `tests/phase8_multiuser_test.py` | `0` | `130` | `0` | `0` | Clean |
| `tests/phase8_migration_test.py` | `0` | `53` | `0` | `0` | Clean |
| `tests/phase9_test.py` | `0` | `693` | `0` | `0` | Clean |
| `tests/phase9_migration_test.py` | `0` | `61` | `0` | `0` | Clean |
| `tests/phase10a_test.py` | `0` | `9` | `0` | `1` | Live Ollama skipped (outside sandbox) |
| `tests/phase10b_test.py` | `0` | `236` | `0` | `0` | Clean |
| `tests/phase10c_test.py` | `0` | `253` | `0` | `0` | Clean |
| `tests/phase11_test.py` | `0` | `117` | `0` | `0` | Clean |
| `tests/phase12_13_test.py` | `0` | `58` | `0` | `0` | Clean |
| `tests/guest_demo_test.py` | `0` | `59` | `0` | `0` | Verified exact summary output |
| `tests/phase14_test.py` *(SW v8 updated)* | `0` | `85` | `0` | `0` | Clean |
| `tests/phase16_test.py` *(SW v8 updated)* | `0` | `61` | `0` | `0` | Clean |
| `tests/phase16_2_test.py` | `0` | `50` | `0` | `0` | Clean |
| `tests/phase18_test.py` *(SW v8 updated)* | `0` | `33` | `0` | `0` | Clean |
| `tests/phase20_test.py` **(NEW)** | `0` | `47` | `0` | `0` | Pagination, totals, CSV, delete cache, PWA, brand |
| `tests/phase6_postgres_test.py` **(PG 18)** | `0` | `91` | `0` | `0` | Isolated local PG 18 (`rolsuper=False`) |
| Extended PG 18 verification **(NEW)** | `0` | `23` | `0` | `0` | Constraints, rollback, concurrency, pool, cascade, 50k bench |
| `tests/phase8_test.py` | `1` | `222` | `1` | `0` | Early exit: **2027-01-01 fixture rollover** (hardcoded `2026-12-*` dates for current-month `categorySpendingChart`) |
| `tests/phase10d_test.py` | `1` | `197` | `1` | `0` | Early exit: **2027-01-01 fixture rollover** (hardcoded `2026-12` expecting `"56098.00"` for `preset=current_month`) |
| `tests/phase10e_test.py` | `1` | `171` | `1` | `0` | Early exit: **2027-01-01 fixture rollover** (`last_week_day` falls in `2026-12`, not `2027-01`) |
| `tests/phase10b_ollama_test.py` | BLOCKED | — | — | — | Live Ollama outside sandbox (Phase 19: `26/0/0`) |
| `tests/phase10e_ollama_test.py` | BLOCKED | — | — | — | Live Ollama outside sandbox (Phase 19: `60/0/0`) |

## Totals (20 Executed Suites)
- **Passing suites:** **`17 / 20`** exit `0` (**`0`** Phase 20 regressions!)
- **Checks executed:** **`2,649 passed, 3 failed (all 2027-01-01 fixture rollover), 1 skipped`** *(exact counts from executed runners; early-exit suites stop at the first failure per their `check()` helper)*.
- **Zero tests weakened.** The 3 `finvora-public-shell-v7` checks in `phase14`, `phase16`, and `phase18` were updated strictly to the new active cache version `finvora-public-shell-v8`.
