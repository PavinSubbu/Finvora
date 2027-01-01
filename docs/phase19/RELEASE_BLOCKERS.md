# Release Blockers & Optional Improvements — Phase 19.14

## Mandatory Production Blockers (Must Clear Before Release)
| ID | Severity | Status | Description & Required Action |
| --- | --- | --- | --- |
| `B19-01` | **P1** | **BLOCKED** | **Docker build, runtime & in-container OCR not executed.** `pavin` is not in group `docker`. Run `sudo usermod -aG docker "$USER"`, build `finvora:phase19-test`, verify Python `3.12-slim` parity, Gunicorn RSS vs `512 MB` Render free-tier limit, and in-container OCR matrix. |
| `B19-02` | **P1** | **BLOCKED** | **Full `tests/phase6_postgres_test.py` not yet green.** Local PG `18.7` lacks role `pavin`; remote Neon run timed out at `300s` (`597.7 ms` RTT). Run `sudo -u postgres createuser -s pavin` (or dedicated test role) and pass `tests/phase6_postgres_test.py` locally. |
| `B19-03` | **P1** | **REQUIRES MANUAL REVIEW** | **`pymupdf==2.3` (`AGPL-3.0` / Artifex commercial dual license).** Confirm licensing strategy with legal counsel (open-source AGPL compliance, commercial license, or swap to `pypdf`/`pdfium`) before commercial distribution. |
| `B19-04` | **P2** | **REQUIRES MANUAL REVIEW** | **Physical mobile device & Safari verification** (Android Chrome PWA install, iPhone Safari Home Screen, safe areas, keyboard, screen readers, `200%` zoom) per [PWA_VERIFICATION.md](PWA_VERIFICATION.md). |

## Optional / Non-Blocking Improvements (Post-RC Polish)
| ID | Severity | Area | Finding |
| --- | --- | --- | --- |
| `O19-01` | P2 | `/expenses` scaling | At `10,000` synthetic rows on Neon staging, `/expenses` runs only `3` queries yet takes `4.48s` HTTP due to unpaginated rendering. Add server-side pagination. |
| `O19-02` | P2 | PWA icons | `manifest.webmanifest` and `apple-touch-icon` use SVG only; add PNG `180×180`, `192×192`, `512×512` (any + maskable) for best iOS/Android installability. |
| `O19-03` | P3 | Guest Demo CLS | `.demo-banner` shifts `main` by `+37.89px` (`CLS ~0.395`) ONLY in Guest Demo mode (regular user CLS is `0.0002–0.0137`). Reserve `min-height`. |
| `O19-04` | P3 | `/astra/insights` table | Half-width Debt Repayment Intelligence table scrolls horizontally on `1440px` WebKit (`SCENARIO | MONTHS | INTERE...`). Slightly tighten padding or widen card. |
| `O19-05` | P3 | Official Lighthouse CLI | Install `lighthouse` CLI to record formal 0–100 category scores alongside the verified Chromium `PerformanceObserver` lab audit. |
| `O19-06` | P3 | `/astra/insights` PG queries | Warm query count is `O(1)` (`24q` on PG vs `12q` on SQLite). Optional pass to trim extra PG-only auth/context queries for lower remote WAN latency. |
| `O19-07` | P3 | Monolith & cleanup debt | Unused `psutil` in local venv, unused imports/templates/dead helper documented in `docs/phase18/CLEANUP_RECOMMENDATIONS.md`, and empty dashboard Chart.js Y-axis (`₹0–₹1`). |
