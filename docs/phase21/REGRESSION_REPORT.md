# Final Regression Report — Phase 21

**Post-Migration Full Suite Execution:** `docs/phase21/_regression_p21_raw.json`  
**Environment:** Local `.venv` Python `3.14.4`, SQLite isolated temp DBs, sandboxed (Ollama `localhost:11434` unreachable in sandbox → 1 expected skip).

## Newly Executed in Phase 21 (Post-`pypdfium2` Migration)

### 1. Core Regression Suites (`19 / 19` Exit `0`)
| Suite | Passed | Failed | Skipped | Time (s) |
| --- | ---: | ---: | ---: | ---: |
| `tests/phase8_test.py` | 271 | 0 | 0 | 8.16 |
| `tests/phase8_multiuser_test.py` | 130 | 0 | 0 | 2.82 |
| `tests/phase8_migration_test.py` | 53 | 0 | 0 | 10.38 |
| `tests/phase9_test.py` | 693 | 0 | 0 | 3.44 |
| `tests/phase9_migration_test.py` | 61 | 0 | 0 | 7.94 |
| `tests/phase10a_test.py` | 157 | 0 | 1 | 0.72 |
| `tests/phase10b_test.py` | 236 | 0 | 0 | 1.96 |
| `tests/phase10c_test.py` | 253 | 0 | 0 | 4.96 |
| `tests/phase10d_test.py` | 250 | 0 | 0 | 3.86 |
| `tests/phase10e_test.py` | 205 | 0 | 0 | 2.09 |
| `tests/phase11_test.py` *(updated for `pypdfium2`)* | 117 | 0 | 0 | 9.76 |
| `tests/phase12_13_test.py` | 58 | 0 | 0 | 6.31 |
| `tests/guest_demo_test.py` | 59 | 0 | 0 | 2.24 |
| `tests/phase14_test.py` | 85 | 0 | 0 | 4.33 |
| `tests/phase16_test.py` | 61 | 0 | 0 | 1.09 |
| `tests/phase16_2_test.py` | 50 | 0 | 0 | 2.20 |
| `tests/phase18_test.py` | 33 | 0 | 0 | 7.40 |
| `tests/phase20_test.py` | 47 | 0 | 0 | 1.58 |
| `tests/phase20_1_date_boundary_test.py` | 35 | 0 | 0 | 1.11 |
| **TOTAL (19 / 19 suites)** | **2,854** | **0** | **1** | **82.35** |

- **Only skip:** `1` live Ollama probe inside `tests/phase10a_test.py` (sandbox blocks `localhost:11434`). Previously executed live on host in Phase 20.1 (`163/0/0`).
- **Note on Phase 20.1 count delta:** `docs/phase20_1/_regression_p20_1_raw.json` recorded `phase10a_test.py` as `9` passed (`2,706` total) due to stdout summary parser capture; Phase 21 parsed all `157` assertions accurately (`2,854` total — no tests were weakened or added to inflate counts).

### 2. PDF Migration Parity & Security Matrix (`docs/phase21/_pdf_migration_matrix.json`)
- **Result:** **`12 / 12` PASS** (`pypdfium2 5.16.1`, `pymupdf_available: false`, digital & scanned PDF receipts, multi-page `hdfc.pdf` statement, corrupt/password/empty/oversized/unsupported rejections, 6-page cap at 5).
- **Dependency check:** `.venv/bin/pip check` → `No broken requirements found.` (`pymupdf`, `pymupdf4llm`, `pymupdf-layout` uninstalled).

### 3. Beta User Journey E2E (`docs/phase21/_beta_journey_p21.json`)
- **Result:** **`13 / 13` PASS**, `0` console errors, `0` page errors (Playwright Chromium, mobile `390×844` + desktop `1280×800` for table actions).
- Covered: root redirect → `/login`, Guest Demo CTA discovery, Guest Demo launch with server-rendered timer, INR sample data & zero legacy brand, add expense, edit expense, delete expense (verified via filtered query `/expenses?q=Beta+Tea+Updated` returning `0` edit links), analytics (`11` canvases), Guest Demo receipt upload block, Finvora AI rules fallback, isolated fresh registration (`/register` → `/login` → sign-in → `/dashboard` without `"LIVE DEMO"` or `"Beta Tea"`), logout → `/login`, re-login, PWA manifest & `/offline` HTTP `200`.

## Previously Verified Baselines (Not Re-Run in Phase 21)
| Suite / Check | Phase Verified | Result | Source |
| --- | :---: | --- | --- |
| Live Ollama `phase10a_test.py` | 20.1 | `163 passed, 0 failed, 0 skipped` | Host run w/ `qwen3:4b` |
| Live Ollama `phase10b_ollama_test.py` | 20.1 | `26 passed, 0 failed, 0 skipped` | Host run w/ `qwen3:4b` |
| Live Ollama `phase10e_ollama_test.py` | 20.1 | `60 passed, 0 failed, 0 skipped` | Host run (EN `7.94s`, Tanglish `12.29s`, TA `27.16s`) |
| Local PostgreSQL 18 (`rolsuper=False`) | 20 | `91/91` (`phase6_postgres_test.py`) + `23/23` extended = **`114 / 114`** | `docs/phase20/_pg_full_verify.json` |
| Host Docker (`finvora:phase21-beta`, `pypdfium2`) | 21 (user host) | **`14 passed, 0 failed`** (`204.8 MiB`, peak `340.55 MB`, `8/8` `433.3 ms`, EN `95.2%`, PDF `96%`, shutdown `0.79s`) | `docs/phase21/DOCKER_FINAL_REPORT.md` |
| Host Docker (`finvora:phase20_1-test`, `pymupdf`) | 20.1 (user host) | `14 passed, 0 failed` (`303.6 MiB`, peak `348.50 MB`, `8/8` `140.5 ms`, EN `95.6%`, PDF `95.8%`, shutdown `0.65s`) | `docs/phase21/DOCKER_FINAL_REPORT.md` |
| Official Lighthouse `13.9.1` | 20.1 | `P=98–100, A=97–100, BP=96, Public SEO=92` | `docs/phase20_1/_lighthouse_13_9_1_raw.json` |
| HarfBuzz OCR Matrix | 20.1 | `7/7` exact amount/date/merchant (Mixed EN+TA `91.5% / ₹325.50`) | `docs/phase20_1/_ocr_p20_1_raw.json` |

## Pending / Blocked
- **Physical device tests:** `Vivo V30`, Android Chrome, iPhone Safari remain **PENDING** (`docs/phase21/MOBILE_TEST_CHECKLIST.md`).
- **Firefox Playwright launch:** Blocked inside sandbox (`ENOSYS` userns); previously verified on host in Phase 19/20.
- **Note on Docker latency:** Single-run `finvora:phase21-beta` host run showed higher `8/8` concurrent (`433.3 ms` vs `140.5 ms`) and graceful shutdown (`0.79 s` vs `0.65 s`) timings than Phase 20.1; recorded without claiming an established regression.
