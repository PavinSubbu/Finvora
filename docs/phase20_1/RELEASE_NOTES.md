# Finvora 2.0 — Beta Release Notes (Phase 20.1)

**Release Candidate:** Phase 20.1 (`feature/finvora-2-premium-redesign`, local only)  
**Target:** Controlled Friends & Family Beta *(not yet deployed)*

## Highlights
- **Blazing-Fast Expenses (`97×` faster at 10k rows):** Server-side pagination (`25 / 50 / 100`), deterministic sorting, full-dataset DB summary strip, and streaming CSV export (`10k` PG rows: `23.07 ms`, `50k`: `42.57 ms`, HTML `-99.64%`).
- **Zero-Jump Guest Demo:** Server-rendered countdown timer and reserved banner height drop mobile CLS to **`0.0000`** (`0.0002–0.0108` desktop).
- **Installable PWA Polish:** Crisp PNG `180/192/512` (standard + maskable) icons, `favicon.ico`, `viewport-fit=cover` safe-area support, and privacy-first Service Worker **`finvora-public-shell-v8`** (caches public shell only — zero private financial data).
- **Cross-Browser & Accessibility:** Fixed WebKit `/astra/insights` table clipping across all 3 half-width tables; `0` overflows across `16` viewports (`320–1920px`), mobile landscape, and `8` themes; `0` `axe-core` violations.
- **Reliability & Bug Fixes:** Fixed `insights_cache.py` `ObjectDeletedError` on user deletion (caught on PostgreSQL 18), resolved all 3 calendar-boundary test-fixture failures (`2027-01-01`), added 35 new date-boundary/timezone tests, and completed mixed Tamil+English OCR verification (`91.5%` conf, exact amount/date/merchant).
- **Unified Finvora AI Branding:** Removed legacy `CloudExpenseTracker/1.0` User-Agent and remaining user-facing `ASTRA` messages (EN/TA/Tanglish).

## Known Limitations
- Docker container cgroup verification (`scripts/verify_docker_p20_1.sh`) must be run on a Docker-enabled host prior to launch.
- `pymupdf==2.3` (`AGPL-3.0` / Artifex commercial) requires legal decision before commercial release.
- Official Lighthouse CLI 0–100 audit and physical mobile device testing remain pending.
