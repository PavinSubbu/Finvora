# FINVORA 2.0 — PHASE 21 MASTER PLAN
## Controlled Beta Release

**Authorized Directory:** `/home/pavin/AstraFinance-AI`
**Branch:** `feature/finvora-2-premium-redesign`
**Previous Checkpoint:** `14b8af0` (Phase 20) → Phase 20.1 checkpoint
**Legacy Repo (DO NOT MODIFY):** `/home/pavin/CloudExpenseTracker/app.py`
**Mode:** Local preparation, migration, verification & documentation (**no push, merge, deploy, or production DB writes**)

## Subphases
| Phase | Focus | Target |
| --- | --- | --- |
| 21.1 | Final Checkpoint | Record host Docker results, resolve `B20.1-01`, fix `/healthz` DB label, commit Phase 20.1 checkpoint. |
| 21.2 | PDF Library Migration | Migrate `app/receipts/preprocessing.py` & `app/statements/parser.py` from `pymupdf` (`AGPL-3.0`) → **`pypdfium2`** (`BSD-3-Clause/Apache-2.0`), verify full parity across valid/corrupt/encrypted/empty/large/multi-page/EN+TA/scanned PDFs, remove `pymupdf`. |
| 21.3 | Production Config Audit | Audit `Dockerfile`, `render.yaml`, Gunicorn, SSL, pooling, `DB_AUTO_CREATE=false`, `SEED_DEMO_DATA=false`, logging, OCR, AI fallback. |
| 21.4 | Beta User Experience | Verify full 13-step first-time user journey (login → Guest Demo → CRUD → analytics → receipts → AI → register → login → logout → PWA). |
| 21.5 | Final Regression | Re-run full suite after PDF migration (`0` unexpected failures). |
| 21.6 | GitHub Release Prep | Inspect remote/branch, autoDeploy check, exact release commit/PR/commands (do NOT push/merge). |
| 21.7 | Render Deployment Prep | Full deployment checklist, env vars (no secrets), migration/backup/cold-start/rollback review. |
| 21.8 | Physical Device Checklist | Vivo V30, Android Chrome, iPhone Safari, installed PWA, slow/offline network (marked PENDING). |
| 21.9 | Beta Feedback Prep | Simple English & Tanglish tester guide + 10-question feedback questionnaire (synthetic data only). |
| 21.10 | Release Documentation | `PHASE_21_FINAL_REPORT.md` + all `15` `docs/phase21/*.md` reports + comparison table + 5 verdicts. |
