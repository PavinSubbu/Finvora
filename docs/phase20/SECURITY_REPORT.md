# Production Security & Data Integrity Report — Phase 20.10

## Defensive Security Controls Verified
| Control | Status | Evidence |
| --- | :---: | --- |
| Auth & session expiry | **VERIFIED** | Flask-Login + password reset invalidates old sessions (`phase6_postgres_test.py` `91/91`) |
| Secure cookies | **VERIFIED** | `HttpOnly`, `SameSite=Lax`, `Secure`, `PREFERRED_URL_SCHEME=https` in production |
| CSRF protection | **VERIFIED** | `Flask-WTF` tokens enforced on forms, logout, delete, demo reset |
| Password hashing | **VERIFIED** | `scrypt` verified on PostgreSQL owner setup & user registration |
| Rate limiting | **VERIFIED** | Persistent `RateLimit` table + AI action 429 responses |
| Content Security Policy | **VERIFIED** | Per-response nonce CSP; `0` first-party/script CSP errors in Chromium & WebKit |
| Self-hosted assets | **VERIFIED** | Bootstrap `5.3.3`, Icons `1.11.3`, Chart.js `4.4.4` served locally |
| File upload restrictions | **VERIFIED** | Extension allowlist, magic-byte sniffing, `10 MB` image / `15 MB` PDF caps (`7/7` rejection tests PASS) |
| Multi-user & guest isolation | **VERIFIED** | Verified on both SQLite (`phase8_multiuser_test.py`, `guest_demo_test.py`) and PG 18 (`91/91` + `23/23`) |
| CSV formula injection | **VERIFIED** | `_csv_safe()` prefixes `=`, `+`, `-`, `@`, `\t`, `\r` (`phase8_test.py`) |
| Sensitive logging / healthz | **VERIFIED** | Unhealthy DB `/healthz` returns `503` without leaking credentials/tracebacks |
| Production debug / secrets | **VERIFIED** | `FLASK_DEBUG=false`, `SECRET_KEY` length/placeholder check, SQLite rejected in production |
| PWA privacy boundary | **VERIFIED** | SW `finvora-public-shell-v8`: `31` public items, **`0` private routes cached** |

## Financial Calculation & Data Integrity
- **Real bug fixed (`app/ai/insights_cache.py:67-96`):** Deleted `User` instances no longer raise `ObjectDeletedError` during `before_commit` cache invalidation.
- **`Decimal` arithmetic:** `to_decimal()` used for Python-side aggregations, budget status (`Decimal("100.00") - Decimal("33.33") == Decimal("66.67")`), and PG 18 precision check (`0.10 + 0.20 == 0.30`).
- **Known future hardening note:** `Expense.amount` and `Budget.amount` columns use SQL `Float` in existing migrations; migrating to `NUMERIC(14, 2)` is recommended for a future schema-migration phase.
- **CSV export consistency:** `/reports/export` now accepts `q` search filter and streams **ALL matching rows** via `.yield_per(500)` — verified on PG 18 (`10,001` lines for `Food` out of `50,000` rows).
