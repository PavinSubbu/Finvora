# Production Deployment Checklist — Phase 20

> **Do NOT deploy yet** until items in [RELEASE_BLOCKERS.md](RELEASE_BLOCKERS.md) are resolved.

## Verified Configuration Controls
- [x] `APP_ENV=production`, `FLASK_DEBUG=false`, `autoDeploy: false` in `render.yaml`.
- [x] Strong `SECRET_KEY` enforced in production (`config/settings.py`).
- [x] Production rejects SQLite (`postgres://`/`postgresql://` required).
- [x] Secure cookies (`HttpOnly`, `SameSite=Lax`, `Secure`, HTTPS scheme).
- [x] Non-root Docker user (`appuser`), `/healthz` + `/readyz` probes, clean `.dockerignore`.
- [x] Cloud AI disabled by default (`AI_ENABLED=false`, `AI_PROVIDER=rules`, `AI_CLOUD_ENABLED=false`).
- [x] Self-hosted Bootstrap/Icons/Chart.js (`718.9 KB`), enforced nonce CSP, SW `finvora-public-shell-v8`.
- [x] Server-side `/expenses` pagination (`25/50/100`), full-dataset CSV export (`yield_per(500)`).
- [x] `insights_cache.py` `ObjectDeletedError` fix verified on real PostgreSQL 18.
- [x] `app/utils/security.py` outbound User-Agent updated to `Finvora/1.0`.

## Remaining Pre-Launch Gates
- [ ] Build & run `Dockerfile` on a Docker-enabled host; verify `python:3.12-slim` cgroup RSS `< 512 MB` and in-container OCR matrix.
- [ ] Complete `pymupdf==2.3` (`AGPL-3.0` / Artifex commercial) legal decision ([LICENSE_REVIEW.md](LICENSE_REVIEW.md)).
- [ ] Back up target production Neon DB before running `flask --app wsgi:app db upgrade head`.
- [ ] Complete physical mobile device testing ([REAL_DEVICE_CHECKLIST.md](REAL_DEVICE_CHECKLIST.md)).
- [ ] Install official `lighthouse` CLI to capture 0–100 laboratory scores alongside Playwright Web Vitals.
