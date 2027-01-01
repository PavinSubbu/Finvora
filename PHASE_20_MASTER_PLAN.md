# FINVORA 2.0 — PHASE 20 MASTER PLAN
## Production Hardening, Performance Optimization & Premium Mobile Experience

**Authorized Directory:** `/home/pavin/AstraFinance-AI`
**Branch:** `feature/finvora-2-premium-redesign`
**Previous Checkpoints:** `e08c9ac` (Phase 18) → `bf32c9e` (Phase 19 checkpoint)
**Legacy Repo (DO NOT MODIFY):** `/home/pavin/CloudExpenseTracker/app.py`
**Target Hardware:** Intel Core 3 100U, 16 GB RAM, CPU-only, Ubuntu Linux
**Mode:** Autonomous local implementation & verification (**no push, merge, deploy, or production DB writes**)

## Subphases & Targets
| ID | Focus | Target / Gate |
| --- | --- | --- |
| 20.0 | Preflight & Safe Checkpoint | Read Phase 18/19 docs, commit Phase 19 checkpoint (`bf32c9e`), initialize Phase 20 tracker. |
| 20.1 | Docker & Production Runtime | Verify Docker/rootless availability, Dockerfile multi-stage & Python 3.12-slim compatibility, Gunicorn config, memory benchmark (`<512 MB`, target `<400 MB`), or document exact blocker. |
| 20.2 | PostgreSQL Full Verification | Isolated disposable local PostgreSQL 18 cluster (least-privilege role, no superuser), run `tests/phase6_postgres_test.py` + full constraint/rollback/concurrency/isolation/decimal/pool/tz checks. |
| 20.3 | Expenses Performance Optimization | Investigate `/expenses` (`4.48s` at `10k` rows), add server-side pagination (`25/50/100`), deterministic order, DB-level filtering/search/sort, bounded response size, full-dataset CSV export. Targets: `10k < 1s`, `50k < 1.5s`. |
| 20.4 | Guest Demo Experience | Eliminate `.demo-banner` CLS (`~0.395` → `<0.05` target, `<0.1` required), reserve layout space before paint, preserve isolation/expiry/registration CTA. |
| 20.5 | Premium Mobile Experience | Audit all mobile flows across all 8 themes; `>=44px` touch targets, readable INR formatting, numeric keyboards, safe-area support, no overflow/clipping, duplicate submit prevention, accessible confirmation, `prefers-reduced-motion`. |
| 20.6 | PWA & Installable App | Generate PNG icons (`180/192/512`, maskable, favicons) from existing Finvora logo, verify manifest, SW updates, offline fallback, strict private-data exclusion. |
| 20.7 | OCR & PDF Reliability + License | Test EN/TA/mixed, rotated, low-res, invalid/oversized/corrupted PDFs, confidence handling, temp cleanup, memory; review `pymupdf` licensing & evaluate permissive alternatives. |
| 20.8 | Cross-Browser & Responsive Fixes | Fix WebKit `/astra/insights` Debt Repayment Intelligence table clipping; test 16 viewports (`320px–1920px`), Chromium/Firefox/WebKit, 8 themes, `axe-core` (0 violations). |
| 20.9 | AI Reliability & Brand Consistency | Verify Ollama `qwen3:4b` EN/TA/Tanglish, health caching, fallback, privacy; audit legacy `CloudExpenseTracker`/`ASTRA`/`AstraFinance` user-facing brand strings (`app/utils/security.py`). |
| 20.10 | Production Security & Data Integrity | Defensive review of auth, CSRF, cookies, CSP, rate limiting, uploads, isolation, logging, env config, `Decimal` rounding/totals consistency. |
| 20.11 | Lighthouse & Web Vitals | Official Lighthouse CLI (if available/installable safely) + Chromium Lab Web Vitals (cold/warm, repeat runs). |
| 20.12 | Complete Regression Testing | Re-run all 19+ suites + new Phase 20 tests (pagination, CLS, PWA, OCR, brand, security, PG). |
| 20.13 | Real Device Testing Prep | Comprehensive physical-device checklist (Android Chrome, Vivo V30, iPhone Safari, installed PWA, slow/offline network, themes). |
| 20.14 | Documentation & Release Verdict | Root reports + 20 `docs/phase20/` reports + honest Phase 19 vs 20 comparison + 5 separate readiness verdicts. |
