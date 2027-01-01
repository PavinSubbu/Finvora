# FINVORA 2.0 — PHASE 19 MASTER PLAN
## Infrastructure, Staging & Final Release Verification

**Authorized Directory:** `/home/pavin/AstraFinance-AI`
**Branch:** `feature/finvora-2-premium-redesign`
**Previous Checkpoint:** `00a8da5` (Phase 17) → **`e08c9ac` (Phase 18 checkpoint)**
**Legacy Repo (DO NOT MODIFY):** `/home/pavin/CloudExpenseTracker/app.py`
**Mode:** Autonomous verification & bugfix (**no push, merge, deploy, or production DB writes**)

## Subphases
| ID | Focus | Target / Gate |
| --- | --- | --- |
| 19.1 | Repository Checkpoint | Verify git state, commit Phase 18 locally (`e08c9ac`). |
| 19.2 | System Dependencies | Verify OS, venv, Docker, PostgreSQL, Playwright, WebKit, Tesseract, Ollama, Node/npm, RAM, disk. |
| 19.3 | WebKit Testing | Run full WebKit (`27.2`) functional workflows, mobile/desktop viewports, screenshots. |
| 19.4 | Docker Build & Runtime | Build `finvora:phase19-test`, test WSGI/health/OCR matrix inside container (or report exact blocker). |
| 19.5 | Local PostgreSQL Integration | Run `tests/phase6_postgres_test.py` on isolated disposable DB (or report exact blocker). |
| 19.6 | Real DB Performance | Measure `0 / 100 / 1,000 / 10,000` synthetic rows on PostgreSQL (Neon staging isolated schema). |
| 19.7 | Neon Staging Verification | Verify SSL, pooling, Alembic head (`0010_guest_demo_mode`), isolation, rollback, parity on `STAGING_DATABASE_URL`. |
| 19.8 | Live Ollama & Finvora AI | Run `phase10a`, `phase10b_ollama_test.py`, `phase10e_ollama_test.py` against local `qwen3:4b`. |
| 19.9 | Complete App Regression | Re-run all 17 suites + live Ollama suites after any bugfix. |
| 19.10 | Cross-Browser & Accessibility | Chromium, Firefox, WebKit + 8 themes + local pinned `axe-core@4.10.2` + `320px–1920px`. |
| 19.11 | Lighthouse / Web Vitals | Measure FCP, LCP, CLS, TBT, transfer size (report `lighthouse` CLI gap honestly). |
| 19.12 | PWA & Mobile Readiness | Verify manifest, icons, SW `v7`, private route exclusions, offline page, manual device guide. |
| 19.13 | Deployment Config Review | Audit `render.yaml`, `Dockerfile`, `.dockerignore`, `wsgi.py`, `config/`, `requirements*.txt`, PyMuPDF license. |
| 19.14 | Final RC Audit & Reports | Create all 15 `docs/phase19/*` reports, update root audit/test/tracker docs, give honest verdict. |
