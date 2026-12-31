# Security & Privacy Audit — Finvora 2.0 (Phase 17.8)

**Status:** **`VERIFIED` (defensive static & runtime baseline)**

## Controls Verified
- **Secret Management (`config/settings.py`):** Production refuses startup if `SECRET_KEY` is missing, `<32` chars, or matches `WEAK_SECRET_KEYS`. Dev fallback uses `os.urandom(24)`.
- **Password Hashing:** Werkzeug `scrypt` (via Flask auth helpers); password complexity enforced (`>=8` chars, letter + number, `<=128` chars, control chars rejected).
- **Session & Cookie Security:** `SESSION_COOKIE_HTTPONLY=True`, `SESSION_COOKIE_SAMESITE="Lax"`, `REMEMBER_COOKIE_HTTPONLY=True`, `REMEMBER_COOKIE_SAMESITE="Lax"`, `PERMANENT_SESSION_LIFETIME` bounded `1–168h` (default `12h`). Production enforces `SESSION_COOKIE_SECURE=True`, `REMEMBER_COOKIE_SECURE=True`, `PREFERRED_URL_SCHEME="https"`, and `ProxyFix(x_for=1, x_proto=1, x_host=1)`.
- **Session Revocation:** `session_version` verified in both `load_user()` and `validate_active_session()` before_request hook.
- **CSRF Protection:** `Flask-WTF` `CSRFProtect` initialized globally with `WTF_CSRF_TIME_LIMIT=3600`.
- **Rate Limiting:** Login (`5` attempts / `15m` window, `15m` lock) and email (`5` / `60m` window) rate limits persisted in `rate_limits` table.
- **Guest Demo Isolation:** 30-minute expiration enforced on **every** request; expired guest rows deleted automatically; password/security endpoints blocked for guest accounts.
- **HTTP Security Headers (`app/routes/core.py:551`):** `X-Content-Type-Options: nosniff`, `X-Frame-Options: SAMEORIGIN`, `Referrer-Policy: strict-origin-when-cross-origin`, route-scoped `Permissions-Policy`, production `Strict-Transport-Security: max-age=31536000; includeSubDomains`, and `Cache-Control: no-store` on all `text/html` responses.
- **Upload Limits:** Global `MAX_CONTENT_LENGTH = 1 MB`; expanded strictly on `/receipts/api/scan` and `/statements/api/upload`. Magic-byte/image-decode validation rejects corrupt PNGs, `.exe`, and empty files.
- **Git & Docker Exclusions:** Zero suspicious tracked files (`.env`, `*.db`, `*.pem`, `*.key`, backups); zero hardcoded API key / private key patterns found in `git grep`. `.gitignore` and `.dockerignore` both exclude `.env`, `.local`, `*.db*`, `backups/`, `receipts_storage/`, `statements_storage/`, `uploads/`, and models.
- **AI & OCR Privacy:** `cloud_ocr: false`, `AI_CLOUD_ENABLED=false`, `AI_CLOUD_FALLBACK=false`, `AI_CLOUD_OPT_IN=false`. Sensitive text redaction enabled for AI prompts/outputs.
- **Service Worker Privacy:** `finvora-public-shell-v6` caches strictly public shell assets and explicitly excludes all private routes (`/api/`, `/dashboard`, `/expenses`, `/income`, `/budget`, `/savings`, `/debts`, `/reports`, `/astra`, `/receipts`, `/statements`, `/demo`, etc.).
- **SQL Injection Review:** All 3 flagged `text(f"...")` calls in `scripts/manage_owner.py` (lines 239, 251, 270) use static column allowlists (`wanted`/`user_cols`) and bound SQLAlchemy parameters — **safe**.

## Safe Fix Applied (Phase 17.21)
- **`app/static/js/analytics.js:137`:** Replaced `empty.innerHTML = ... + message + ...` with safe DOM `createElement` + `textContent` to eliminate the potential DOM XSS sink pattern.

## Residual Low/Medium Observations
- **P2 — No `Content-Security-Policy` header:** Omitted intentionally to keep Bootstrap CDN + inline Jinja scripts working without breakage. Consider adding a nonce-based CSP in Phase 18 after moving remaining inline scripts to static modules.
- **P3 — Inline `innerHTML` uses in `app.js` & `intro.js`:** Audited and confirmed static strings only (spinners and SVG defs — no user input interpolated).
- **P3 — `scripts/*.sh` default `ASTRA_STATE_DIR` to `/tmp/opencode`:** Shared `/tmp` paths should be renamed or restricted via `mktemp`/user-private dir in future cleanup.
- **Note:** No secret values were displayed or modified. `.env` was never read.
