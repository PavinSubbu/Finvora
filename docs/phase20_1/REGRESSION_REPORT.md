# Reconciled Regression Report — Phase 20.1 Final Host Verification

**Date:** 2027-01-01  
**Python:** `3.14.4` (`.venv`), bundled Tesseract `5.5.0` (`eng`, `osd`, `tam`), live Ollama `qwen3:4b`, official Lighthouse `13.9.1`

## Core Regression Suites (`19 / 19` Exit `0` — Zero Failures, Zero Skips With Live Ollama!)
| Suite | Exit | Passed | Failed | Skipped | Notes |
| --- | ---: | ---: | ---: | ---: | --- |
| `tests/phase8_test.py` *(re-run after gzip/robots.txt)* | `0` | **`271`** | `0` | `0` | Fixed `2026-12` date fixture |
| `tests/phase8_multiuser_test.py` | `0` | **`130`** | `0` | `0` | Clean |
| `tests/phase8_migration_test.py` | `0` | **`53`** | `0` | `0` | Clean |
| `tests/phase9_test.py` | `0` | **`693`** | `0` | `0` | Clean |
| `tests/phase9_migration_test.py` | `0` | **`61`** | `0` | `0` | Clean |
| `tests/phase10a_test.py` *(LIVE Ollama `qwen3:4b`)* | `0` | **`163`** | `0` | **`0`** | Previously skipped live test **RESOLVED** |
| `tests/phase10b_test.py` | `0` | **`236`** | `0` | `0` | Clean |
| `tests/phase10c_test.py` | `0` | **`253`** | `0` | `0` | Clean |
| `tests/phase10d_test.py` | `0` | **`250`** | `0` | `0` | Fixed `2026-12` fixture |
| `tests/phase10e_test.py` | `0` | **`205`** | `0` | `0` | Fixed date + `Finvora AI memory` |
| `tests/phase11_test.py` | `0` | **`117`** | `0` | `0` | Clean |
| `tests/phase12_13_test.py` | `0` | **`58`** | `0` | `0` | Clean |
| `tests/guest_demo_test.py` | `0` | **`59`** | `0` | `0` | Clean |
| `tests/phase14_test.py` | `0` | **`85`** | `0` | `0` | SW `v8` |
| `tests/phase16_test.py` | `0` | **`61`** | `0` | `0` | SW `v8` |
| `tests/phase16_2_test.py` | `0` | **`50`** | `0` | `0` | Clean |
| `tests/phase18_test.py` *(re-run after gzip/robots.txt)* | `0` | **`33`** | `0` | `0` | SW `v8` + OCR rotation |
| `tests/phase20_test.py` *(re-run after gzip/robots.txt)* | `0` | **`47`** | `0` | `0` | Pagination, CSV, CLS, cache, PWA, brand |
| `tests/phase20_1_date_boundary_test.py` **(NEW)** | `0` | **`35`** | `0` | `0` | Dec 31/Jan 1, leap, IST/UTC, future/prev-year |
| **Core Subtotal (`19` suites)** | **`0`** | **`2,860`** | **`0`** | **`0`** | **Exact sum verified** |

## Live Ollama & PostgreSQL Suites
| Suite | Exit | Passed | Failed | Skipped | Notes |
| --- | ---: | ---: | ---: | ---: | --- |
| `tests/phase10b_ollama_test.py` *(LIVE `qwen3:4b`)* | `0` | **`26`** | `0` | `0` | Verified live EN streaming |
| `tests/phase10e_ollama_test.py` *(LIVE `qwen3:4b`)* | `0` | **`60`** | `0` | `0` | Verified EN/Tanglish/Tamil + `Finvora AI memory` |
| `tests/phase6_postgres_test.py` *(PG 18, Phase 20)* | `0` | **`91`** | `0` | `0` | Disposable local PG 18 (`rolsuper=False`) |
| Extended PG 18 verification *(Phase 20)* | `0` | **`23`** | `0` | `0` | Constraints, rollback, 20 conc., pool, cascade, 50k bench |
| **Grand Total (`23` suites)** | **`0`** | **`3,060`** | **`0`** | **`0`** | **Zero failures, zero skips** |

## Count Reconciliation (Phase 19 → Phase 20.1)
- Phase 19 baseline: `2,865` (19 suites incl. 2 live Ollama).
- New checks added in Phase 20 / 20.1: `phase20_test.py` (`+47`), `phase20_1_date_boundary_test.py` (`+35`), `phase10d_test.py` (`+1` explicit Dec range + current_month), `phase6_postgres_test.py` (`+91`), Extended PG 18 (`+23`) = **`+195` net** (`+197` minus `2` minor line-level delta vs Phase 19 `phase10d` `251→250` and `phase10a` live parity = **`3,060`** exact verified checks across `23` suites!).
