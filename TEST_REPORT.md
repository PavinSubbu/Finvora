# Finvora 2.0 — Test Report (Updated Phase 21 Controlled Beta Release)

**Branch:** `feature/finvora-2-premium-redesign`  
**Base Checkpoint:** `3c1e822` (Phase 20.1) + Phase 21 working tree  
**Environment:** Ubuntu Linux, Python `3.14.4` (`.venv`), `pypdfium2==5.16.1` (no `pymupdf`), bundled Tesseract `5.5.0` (`eng`, `osd`, `tam`).

## Newly Executed in Phase 21 (Post-`pypdfium2` Migration)
- **Core Regression (`19 / 19` suites):** **`2,854 passed, 0 failed, 1 skipped`** (`tests/phase10a_test.py` live Ollama probe skipped in sandbox; `docs/phase21/_regression_p21_raw.json`).
- **PDF Parity & Security Matrix (`pypdfium2 5.16.1`):** **`12 / 12` PASS** (`docs/phase21/_pdf_migration_matrix.json`); `.venv/bin/pip check` → `No broken requirements found.`
- **First-Time Beta User Journey E2E (Playwright Chromium):** **`13 / 13` PASS**, `0` console errors, `0` page errors (`docs/phase21/_beta_journey_p21.json`).

## User-Provided Host Docker Results
- **`finvora:phase21-beta` (`2e8706aad21e`, `pypdfium2`):** **`14 passed, 0 failed`**, **`204.8 MiB`**, Python `3.12.16`, PG `18.7`, migration head `0010_guest_demo_mode`, startup `2s`, idle `106.22 MB`, peak **`340.55 MB` / `512 MB`**, `OOMKilled: false`, `8/8` concurrent `433.3 ms` *(vs `140.5 ms` in Phase 20.1 — noted, no regression claimed)*, EN OCR `95.2%`, TA engine PASS, PDF `96%`, `0` error logs, graceful shutdown `0.79 s` *(vs `0.65 s` in Phase 20.1)*. **`B21-01` RESOLVED.**
- **Rollback baseline `finvora:phase20_1-test` (`572b55b3faf5`, `pymupdf`):** `14 passed, 0 failed`, ~`303.6 MiB`, idle `123.08 MB`, peak `348.50 MB`.

## Previously Verified Baselines (Phases 20–20.1)
- **Live Ollama `qwen3:4b` (Phase 20.1 host):** `phase10a_test.py` **`163/0/0`**, `phase10b_ollama_test.py` **`26/0/0`**, `phase10e_ollama_test.py` **`60/0/0`**
- **PostgreSQL 18 (`rolsuper=False`, Phase 20):** `phase6_postgres_test.py` **`91/0/0`**, extended PG 18 **`23/0/0`** (`114/114`)
- **Official Lighthouse `13.9.1` (Phase 20.1):** **`Perf 98–100`**, **`A11y 97–100`**, **`BP 96`**, **`Public SEO 92`**
- **HarfBuzz OCR Matrix (Phase 20.1):** **`7/7`** exact amount/date/merchant (Mixed EN+TA `91.5%` / `₹325.50`)
- **Full breakdown:** [docs/phase21/REGRESSION_REPORT.md](docs/phase21/REGRESSION_REPORT.md)
