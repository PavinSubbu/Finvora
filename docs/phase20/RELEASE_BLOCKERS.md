# Release Blockers & Status — Phase 20.14

## Resolved Phase 19 Blockers
| ID | Prior Status | Phase 20 Status | Resolution |
| --- | --- | --- | --- |
| `B19-02` | **BLOCKED** | **RESOLVED** | Ran full `tests/phase6_postgres_test.py` (**`91/91 PASS`**) + extended **`23/23 PASS`** on isolated disposable local PostgreSQL 18 (`rolsuper=False`). Also caught & fixed `insights_cache.py` `ObjectDeletedError` bug! |
| `O19-01` | OPEN (`/expenses` `4.48s`) | **RESOLVED** | Server-side pagination (`25/50/100`), DB `GROUP BY` summary, streaming CSV export (`10k`: **`23.07 ms` PG / `13.70 ms` SQLite**, `50k`: **`42.57 ms`**, HTML **`-99.64%`**). |
| `O19-02` | OPEN (SVG-only icons) | **RESOLVED** | Generated crisp PNG `180/192/512` (any + maskable) + `16/32` + `favicon.ico`, bumped SW to `finvora-public-shell-v8` (`31` public items, `0` private). |
| `O19-03` | OPEN (Guest CLS `0.395`) | **RESOLVED** | Server-rendered countdown + CSS `min-height` reservation (`0.3942 → 0.0003` desktop, `0.0000` mobile!). |
| `O19-04` | OPEN (WebKit table clip) | **RESOLVED** | `.insights-compact-table` override fixed all 3 half-width `/astra/insights` tables (`clipped: false` on Chromium & WebKit). |

## Remaining Release Blockers
| ID | Severity | Status | Description & Minimum Required Action |
| --- | --- | --- | --- |
| `B20-01` | **P1** | **BLOCKED** | **Docker container build, `python:3.12-slim` runtime & cgroup RSS benchmark.** Docker socket unavailable / `pavin` not in `docker` group. Host Gunicorn RSS passed (`217.04 MB` peak), and `119/119` files parse cleanly under Python 3.12 grammar, but an actual container build + `docker stats` + in-container OCR test must run on a Docker-enabled host. |
| `B20-02` | **P1** | **REQUIRES LEGAL REVIEW** | **`pymupdf==2.3` (`AGPL-3.0` / Artifex commercial dual license).** Confirm commercial license purchase or migrate to permissive `pypdf` + `pypdfium2` prior to commercial/closed-source distribution ([LICENSE_REVIEW.md](LICENSE_REVIEW.md)). |
| `B20-03` | **P2** | **REQUIRES MANUAL TESTING** | **Physical mobile device & Safari verification** (Android Chrome, Vivo V30, iPhone Safari, installed PWA, slow/offline network) per [REAL_DEVICE_CHECKLIST.md](REAL_DEVICE_CHECKLIST.md). |

## Non-Blocking Follow-Up Items
| ID | Severity | Area | Note |
| --- | --- | --- | --- |
| `F20-01` | P3 | Date-sensitive legacy tests | Update hardcoded `2026-12` / `last_week_day` assumptions in `tests/phase8_test.py`, `tests/phase10d_test.py`, and `tests/phase10e_test.py` so suites pass cleanly on the 1st of any month (e.g., `2027-01-01`). |
| `F20-02` | P3 | Official Lighthouse CLI | Install `lighthouse` CLI to capture formal 0–100 laboratory category scores (Chromium `PerformanceObserver` lab LCP/CLS already pass). |
| `F20-03` | P3 | SQL monetary column types | Migrate `Expense.amount` / `Budget.amount` from `Float` to `NUMERIC(14, 2)` in a dedicated future Alembic migration. |
| `F20-04` | P3 | Mixed EN+TA OCR sample | Validate mixed Tamil+English OCR against a real dual-script receipt photo (synthetic test used a Tamil-only TTF font for Latin text). |
