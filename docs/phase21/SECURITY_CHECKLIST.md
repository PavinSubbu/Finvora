# Security Checklist — Phase 21

- [x] `APP_ENV=production`, `FLASK_DEBUG=false`, strong `SECRET_KEY` enforcement.
- [x] Session cookies: `HttpOnly`, `SameSite=Lax`, `Secure`, `session_protection="strong"`.
- [x] CSRF tokens enforced via Flask-WTF on forms, logout, delete, and demo reset.
- [x] Password hashing: `scrypt`.
- [x] Multi-user & Guest Demo isolation verified on SQLite & PostgreSQL 18 (`114/114`).
- [x] Nonce-based Content Security Policy; `0` first-party/script CSP violations.
- [x] Security headers: `X-Content-Type-Options: nosniff`, `X-Frame-Options: SAMEORIGIN`, `Referrer-Policy`, `Permissions-Policy`, `HSTS` (production).
- [x] Static-only gzip (HTML/CSRF/APIs never compressed — zero BREACH risk).
- [x] `/robots.txt` blocks search crawlers from private authenticated paths.
- [x] File uploads: extension allowlist, magic bytes, `10 MB`/`15 MB` caps, `max_pdf_pages=5`, clean rejection of corrupted/password-protected/empty PDFs.
- [x] CSV export formula-injection neutralization (`_csv_safe()`).
- [x] Service worker `finvora-public-shell-v8` caches public shell only (`0` private routes).
- [x] `/healthz` returns accurate DB type without hostnames, credentials, or stack traces.
- [x] Cloud AI & cloud OCR strictly disabled by default.
- [x] Legacy AGPL `pymupdf` removed; replaced with permissive `pypdfium2` (`BSD-3-Clause/Apache-2.0`).
- [x] Zero `.env` files or secrets embedded in Docker image layers.
