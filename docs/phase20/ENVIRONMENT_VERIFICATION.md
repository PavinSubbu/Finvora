# Environment Verification — Phase 20

**Date:** 2027-01-01  
**Workspace:** `/home/pavin/AstraFinance-AI`  
**Branch:** `feature/finvora-2-premium-redesign`  
**Phase 19 Checkpoint Commit:** `bf32c9e` (local only — not pushed, merged, or deployed)  
**Legacy Repo (Untouched):** `/home/pavin/CloudExpenseTracker/app.py`

## Verified Hardware & Runtime
| Component | Observed Value | Status |
| --- | --- | --- |
| OS | Ubuntu Linux (CPU-only, Core 3 100U, 16 GB RAM) | VERIFIED |
| Python (`.venv`) | `3.14.4` | VERIFIED |
| Python 3.12 grammar check | `119` `.py` files parsed with `feature_version=(3, 12)` — `0` errors | VERIFIED |
| `pip check` | `No broken requirements found.` | VERIFIED |
| Node / npm / npx | `v26.15.0` (nvm) | VERIFIED |
| Gunicorn | Installed in `.venv/bin/gunicorn` (`27.0.1`) | VERIFIED |
| Bundled Tesseract OCR | `5.5.0` at `.local/tesseract/tesseract` (`eng`, `osd`, `tam`) | VERIFIED |
| PostgreSQL 18 binaries | `/usr/lib/postgresql/18/bin/{initdb,postgres,pg_ctl}` | VERIFIED (disposable local cluster) |
| System PostgreSQL socket | `/var/run/postgresql` inaccessible inside sandbox | N/A (disposable cluster used) |
| Docker CLI / daemon | Client `29.1.3`; `/var/run/docker.sock` inaccessible (and `pavin` not in `docker` group per Phase 19) | BLOCKED |
| Lighthouse CLI | Not installed | PARTIAL (Chromium lab metrics used) |
| Playwright Browsers | Chromium `161`, WebKit `27.2`; Firefox `162` blocked in sandbox (`ENOSYS` userns) | PARTIAL |
