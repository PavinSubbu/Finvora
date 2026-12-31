# Content Security Policy Implementation Report — Finvora 2.0 (Phase 18.6)

**Issue Status:** **`P17-07` (RESOLVED — enforced with per-response cryptographic nonce)**

## Policy Enforced on HTML Responses (`app/routes/core.py`)
```http
Content-Security-Policy: default-src 'self'; script-src 'self' 'nonce-<128-bit-random>'; style-src 'self' 'unsafe-inline' https://fonts.googleapis.com; font-src 'self' https://fonts.gstatic.com data:; img-src 'self' data: blob:; connect-src 'self'; worker-src 'self'; manifest-src 'self'; object-src 'none'; base-uri 'self'; form-action 'self'; frame-ancestors 'self'
```

## Changes Applied
1. Generated unique `g.csp_nonce = secrets.token_urlsafe(16)` on every request in `allow_receipt_upload_size()`.
2. Exposed `csp_nonce` via `inject_app_context()`.
3. Added `nonce="{{ csp_nonce }}"` to all `3` executable inline `<script>` tags (`base.html` lines 14 & 509, `recurring.html` line 103). All `11` remaining inline `<script>` tags are inert `type="application/json"` data blocks.
4. Eliminated all `2` inline `onclick="window.print()"` handlers (`calendar.html:40`, `emi_calculator.html:16`) via `data-print-page` delegated listener in `app/static/js/app.js`.
5. Zero `'unsafe-inline'` in `script-src`, zero `'unsafe-eval'`, zero wildcard origins.

## Browser Verification Note
- All first-party scripts, self-hosted Bootstrap, Icons, Chart.js, Living Orb, Intro, and Service Worker `v7` executed cleanly with **`0` script CSP errors**, **`0` page errors**, and **`0` Firefox errors**.
- One expected message logged during **CDN-blocked** Chromium probe: `Connecting to 'https://fonts.googleapis.com/...' violates Content-Security-Policy` because `<link rel="preconnect">` / stylesheet fetch hit `connect-src 'self'` when aborted via `page.route` (zero functional impact; fonts degrade cleanly to system UI fonts).
- `style-src 'unsafe-inline'` remains documented intentionally because Bootstrap/Chart.js and Aurora utility attributes apply inline `style=""` properties.
