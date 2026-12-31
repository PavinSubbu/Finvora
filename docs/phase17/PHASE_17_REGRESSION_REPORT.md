# Automated Regression Report — Finvora 2.0 (Phase 17.20)

**Date:** 2026-12-31  
**Post-Fix Verification:** Executed **after** applying all Phase 17.21 safe fixes (`icon-maskable.svg`, `analytics.js` DOM XSS hardening, `app/utils/database.py` unused import cleanup, `app/ai/voice.py` portable temp dir, `docs/architecture/OVERVIEW.md`).

## Python Regression Suites (`16` Runnable Suites)
| Suite | Exit | Passed | Failed | Skipped | Duration (s) |
| --- | ---: | ---: | ---: | ---: | ---: |
| `tests/phase8_test.py` *(re-run w/ default `DB_AUTO_CREATE=true`)* | 0 | **271** | 0 | 0 | 17.88 |
| `tests/phase8_multiuser_test.py` | 0 | **130** | 0 | 0 | 7.06 |
| `tests/phase8_migration_test.py` | 0 | **53** | 0 | 0 | 28.60 |
| `tests/phase9_test.py` | 0 | **693** | 0 | 0 | 9.18 |
| `tests/phase9_migration_test.py` | 0 | **61** | 0 | 0 | 23.19 |
| `tests/phase10a_test.py` *(exact printed count)* | 0 | **157** | 0 | 1 | 1.41 |
| `tests/phase10b_test.py` | 0 | **236** | 0 | 0 | 5.18 |
| `tests/phase10c_test.py` | 0 | **253** | 0 | 0 | 12.89 |
| `tests/phase10d_test.py` | 0 | **251** | 0 | 0 | 9.63 |
| `tests/phase10e_test.py` | 0 | **205** | 0 | 0 | 4.50 |
| `tests/phase11_test.py` | 0 | **117** | 0 | 0 | 22.08 |
| `tests/phase12_13_test.py` | 0 | **58** | 0 | 0 | 16.32 |
| `tests/guest_demo_test.py` | 0 | **59** | 0 | 0 | 4.90 |
| `tests/phase14_test.py` | 0 | **85** | 0 | 0 | 10.44 |
| `tests/phase16_test.py` | 0 | **61** | 0 | 0 | 2.87 |
| `tests/phase16_2_test.py` | 0 | **50** | 0 | 0 | 6.44 |
| **Total (16 Runnable Suites)** | **16/16 exit 0** | **2,740** | **0** | **1** | **~182.6 s** |

## Blocked / Skipped Suites
- `tests/phase6_postgres_test.py`: **`BLOCKED`** (no PostgreSQL server or Docker available)
- `tests/phase10b_ollama_test.py` & `tests/phase10e_ollama_test.py`: **`BLOCKED`** (no running Ollama server / no model pulled)
- `tests/phase10a_test.py` live Ollama assertion (`1` skipped): `ASTRA_SKIP_OLLAMA_TEST=1`

## Additional Phase 17 Verification Runs
- `python -m compileall -q app config scripts migrations wsgi.py`: **PASS (exit 0)**
- `node --check` on all `13` JS files + `sw.js`: **PASS (exit 0)**
- Direct Financial Accuracy Edge Checks (Phase 17.6): **`24/24` PASS**
- Disposable Alembic `0001` → `0010` → `0009` → `0010` + schema parity (`32/32` tables): **PASS**
- Synthetic OCR matrix (bundled Tesseract `5.5.0`): **`8/9` PASS** (`rotated_90_receipt` failed auto-orientation — P2)

*Note on initial runner invocation:* `phase8_test.py` exited `1` on first attempt strictly because the harness passed `DB_AUTO_CREATE=false` globally; re-running with default `DB_AUTO_CREATE=true` passed `271/271` with exit `0`.
