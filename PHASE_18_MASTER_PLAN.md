# FINVORA 2.0 — PHASE 18 MASTER PLAN
## Performance, Security, Code Quality & Release Hardening

**Authorized Directory:** `/home/pavin/AstraFinance-AI`
**Branch:** `feature/finvora-2-premium-redesign`
**Base Checkpoint:** `173c46d` → Phase 17 checkpoint commit
**Legacy Repo (DO NOT MODIFY):** `/home/pavin/CloudExpenseTracker/app.py`
**Mode:** Autonomous local implementation & verification (**no push, merge, deploy, or production changes**)

## Subphases & Targets
| ID | Focus | Target / Deliverable |
| --- | --- | --- |
| 18.1 | Safe Local Checkpoint | Commit Phase 17 fixes/docs locally (exclude secrets, DBs, `docs/qa/phase16_1..3/`). |
| 18.2 | Critical DB Performance (`P17-01`) | Reduce `/astra/insights` from `228/217` SQL queries → **`<= 15` queries** via request-scoped snapshot loader (constant across `0/100/1k/10k` txns). |
| 18.3 | App-Wide Optimization | Profile & optimize `/dashboard`, `/expenses`, `/income`, `/analytics`, `/reports`, `/savings`, `/debts`, `/calendar`, `/receipts`, `/statements`, notifications; add pagination where appropriate. |
| 18.4 | OCR Accuracy (`P17-05`) | Orientation recovery (`0°/90°/180°/270°`) using EXIF + Tesseract OSD + bounded confidence fallback; re-run 9-case + orientation matrix. |
| 18.5 | CDN Independence (`P17-06`) | Self-host version-pinned Bootstrap CSS/JS, Bootstrap Icons, Chart.js (+ licenses) under `app/static/vendor/`; update templates & `sw.js` (`v7`); verify blocked-CDN rendering. |
| 18.6 | Content Security Policy (`P17-07`) | Per-response nonce CSP with self-hosted assets, strict allowlists, report-only verification before enforcing safely across all features. |
| 18.7 | Dependency & License Review (`P17-08`) | Verify actual installed PyMuPDF/transitive licenses & metadata, evaluate `pypdf`/`pdfplumber` alternatives, inspect `psutil`. |
| 18.8 | Code Refactoring (`P17-09`) | Characterization tests + safe incremental decomposition of priority hotspots while preserving every URL, endpoint, decorator, CSRF, and contract. |
| 18.9 | Clean Code & Safe Cleanup | Remove confirmed unused imports/duplicates safely, convert inappropriate silent `except: pass` handlers to safe debug logging, document deletion list (no auto-delete). |
| 18.10 | File Size & Deployment Footprint | Verify workspace vs runtime vs deploy vs Git sizes; optimize packaging without deleting venv or rewriting history. |
| 18.11 | Infrastructure Completion | Re-verify available local checks; document exact consolidated Ubuntu commands for remaining `sudo`/external gates. |
| 18.12 | Regression & Benchmarks | Full Python suites + query-count regression + OCR rotation + CDN-blocked + CSP + Chromium/Firefox + `axe-core` + responsive + E2E. |
| 18.13 | Final Audit & Docs | `PHASE_18_FINAL_REPORT.md`, `docs/phase18/*`, updated `FINAL_RELEASE_AUDIT.md`, `TEST_REPORT.md`, `docs/phase17/ISSUE_TRACKER.md`. |
