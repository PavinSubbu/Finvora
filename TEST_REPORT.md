# Finvora 2.0 — Test Report (Updated Phase 17)

**Branch:** `feature/finvora-2-premium-redesign`  
**Phase 16.3 Checkpoint:** `173c46d` (+ Phase 17 safe fixes)  
**Environment:** Ubuntu `26.04.1 LTS`, Python `3.14.4` (`.venv`), bundled Tesseract `5.5.0` (`eng`, `osd`, `tam`), Playwright `1.66.1`, local pinned `axe-core@4.10.2`

## 1. Automated Python Regression Suites (`16` Runnable Suites)
| Suite | Passed | Failed | Skipped | Exit | Duration (s) |
| --- | ---: | ---: | ---: | ---: | ---: |
| `tests/phase8_test.py` | 271 | 0 | 0 | 0 | 17.88 |
| `tests/phase8_multiuser_test.py` | 130 | 0 | 0 | 0 | 7.06 |
| `tests/phase8_migration_test.py` | 53 | 0 | 0 | 0 | 28.60 |
| `tests/phase9_test.py` | 693 | 0 | 0 | 0 | 9.18 |
| `tests/phase9_migration_test.py` | 61 | 0 | 0 | 0 | 23.19 |
| `tests/phase10a_test.py` | 157 | 0 | 1 | 0 | 1.41 |
| `tests/phase10b_test.py` | 236 | 0 | 0 | 0 | 5.18 |
| `tests/phase10c_test.py` | 253 | 0 | 0 | 0 | 12.89 |
| `tests/phase10d_test.py` | 251 | 0 | 0 | 0 | 9.63 |
| `tests/phase10e_test.py` | 205 | 0 | 0 | 0 | 4.50 |
| `tests/phase11_test.py` | 117 | 0 | 0 | 0 | 22.08 |
| `tests/phase12_13_test.py` | 58 | 0 | 0 | 0 | 16.32 |
| `tests/guest_demo_test.py` | 59 | 0 | 0 | 0 | 4.90 |
| `tests/phase14_test.py` | 85 | 0 | 0 | 0 | 10.44 |
| `tests/phase16_test.py` | 61 | 0 | 0 | 0 | 2.87 |
| `tests/phase16_2_test.py` | 50 | 0 | 0 | 0 | 6.44 |
| **Total** | **2,740** | **0** | **1** | **0** | **~182.6 s** |

## 2. Phase 17 Browser, Accessibility, Responsive, PWA, OCR & E2E Verification
- **Offline `axe-core@4.10.2` WCAG 2.2 AA:** **`46/46` scans (`20` screens × light/dark + `6` themes), `0` violations**
- **Responsive Overflow Matrix (`14` viewports + `2` landscape × `6` routes):** **`96/96` passed (`0` overflows)**
- **7-Journey E2E Suite:** **`16/16` passed**
- **Firefox (`7` routes + cold `/login` reload):** **`7/7` HTTP `200`, `0` cold-load errors, `0` page errors**
- **PWA SW `finvora-public-shell-v6` & `icon-maskable.svg`:** **`200 OK`, `0` private routes cached**
- **Financial Edge Checks:** **`24/24` passed**
- **Alembic SQLite Lifecycle & Parity:** **`32/32` tables match, `0001`→`0010`→`0009`→`0010` passed**
- **Synthetic OCR Matrix (bundled Tesseract `5.5.0`):** **`8/9` passed** (`rotated_90_receipt` P2 gap)

## 3. Blocked / Not Tested
- WebKit OS deps (`sudo .venv/bin/playwright install-deps webkit`)
- Docker build & in-container OCR
- Local PostgreSQL (`tests/phase6_postgres_test.py`) & Neon staging branch
- Live Ollama integration tests (daemon stopped, no model pulled)
- Physical mobile device PWA installability (see `docs/phase17/REAL_DEVICE_TEST_CHECKLIST.md`)
