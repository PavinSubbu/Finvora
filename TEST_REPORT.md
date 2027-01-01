# Finvora 2.0 — Test Report (Updated Phase 20.1 Final Host Verification)

**Branch:** `feature/finvora-2-premium-redesign`  
**Phase 20 Checkpoint:** `14b8af0` + Phase 20.1 final host verification  
**Environment:** Ubuntu Linux, Python `3.14.4` (`.venv`), bundled Tesseract `5.5.0` (`eng`, `osd`, `tam`), live Ollama `qwen3:4b`, official Lighthouse `13.9.1`, local PG `18` (`rolsuper=False`)

## Verified Totals (`23 / 23` Suites — `3,060 passed, 0 failed, 0 skipped`)
- **Core (`19` suites):** **`2,860 passed, 0 failed, 0 skipped`** (`phase10a_test.py` live Ollama: **`163/0/0`**!)
- **Live Ollama (`2` suites):** `phase10b_ollama_test.py` **`26/0/0`**, `phase10e_ollama_test.py` **`60/0/0`**
- **PostgreSQL 18 (`2` suites, Phase 20 verified):** `phase6_postgres_test.py` **`91/0/0`**, extended PG 18 **`23/0/0`**
- **Official Lighthouse `13.9.1`:** **`Perf 98–100`**, **`A11y 97–100`**, **`BP 96`**, **`Public SEO 92`** ([LIGHTHOUSE_REPORT.md](docs/phase20_1/LIGHTHOUSE_REPORT.md))
- **OCR HarfBuzz Matrix:** **`7/7`** exact amount/date/merchant (Mixed EN+TA **`91.5%` / `₹325.50`**)
- **PDF Prototype (`pypdfium2` vs `pymupdf`):** `-14.7%` latency, `-45.4%` RSS (`84.89 MB` vs `155.57 MB`)
- **Full breakdown:** [docs/phase20_1/REGRESSION_REPORT.md](docs/phase20_1/REGRESSION_REPORT.md)
