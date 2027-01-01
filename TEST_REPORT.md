# Finvora 2.0 — Test Report (Updated Phase 20)

**Branch:** `feature/finvora-2-premium-redesign`  
**Phase 19 Checkpoint:** `bf32c9e` + Phase 20 hardening  
**Environment:** Ubuntu Linux, Python `3.14.4` (`.venv`), bundled Tesseract `5.5.0` (`eng`, `osd`, `tam`), local disposable PostgreSQL `18`, Playwright Chromium `161` & WebKit `27.2`, local pinned `axe-core@4.10.2`

## Summary (`20` Executed Automated Suites)
- **Passing suites (`exit 0`):** **`17 / 20`** (`0` Phase 20 regressions!)
- **Checks recorded:** **`2,649 passed, 3 failed (all 2027-01-01 fixture rollover), 1 skipped`**
- **Full breakdown:** [docs/phase20/REGRESSION_REPORT.md](docs/phase20/REGRESSION_REPORT.md)

## Highlight Results
- **`tests/phase6_postgres_test.py` (PG 18, `rolsuper=False`):** **`91/91 PASS`**
- **Extended PG 18 verification (new):** **`23/23 PASS`** (constraints, rollback, 20 concurrent writes, pool recovery, `ON DELETE CASCADE`, `10k`/`50k` PG bench, full CSV export)
- **`tests/phase20_test.py` (new):** **`47/47 PASS`**
- **`tests/guest_demo_test.py`:** **`59/59 PASS`**
- **`tests/phase14_test.py` / `phase16_test.py` / `phase18_test.py` (SW `v8`):** **`85` / `61` / `33` passed, `0` failed**
- **Cross-browser + `axe-core`:** Chromium `161` & WebKit `27.2`: **`0` violations**, **`0` overflows (`16` viewports × `8` themes)**, **`0` clipped Insights tables**
- **OCR / PDF matrix:** **`17/18`** PASS (EN `0–270°`, low-res, missing date, blank, multi-page PDF, Tamil `91.4%`, `7/7` rejection tests; synthetic EN+TA font artifact flagged cleanly)
- **Pre-existing date-rollover failures (not weakened):** `tests/phase8_test.py` (`categorySpendingChart`), `tests/phase10d_test.py` (`overview API returns insights data`), `tests/phase10e_test.py` (`current-month summary excludes next-month expense`).
- **Blocked external checks:** Docker container build/OCR (`docker.sock` unavailable), official Lighthouse CLI (not installed), live Ollama suites (outside sandbox; Phase 19 verified `26/0/0` & `60/0/0`), Firefox sandbox `ENOSYS`, physical mobile devices.
