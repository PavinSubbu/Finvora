# Production Deployment Checklist — Phase 19.13

> **Do NOT deploy yet** until items in [RELEASE_BLOCKERS.md](RELEASE_BLOCKERS.md) are resolved.

## Configuration Audit Verified (`render.yaml`, `Dockerfile`, `.dockerignore`, `wsgi.py`, `config/`)
- [x] Production debug mode disabled (`FLASK_DEBUG=false`, `APP_ENV=production`, `wsgi.py` gates debug behind `not IS_PRODUCTION`).
- [x] Strong `SECRET_KEY` enforced in production (`config/settings.py`: fails fast if empty, `< 32` chars, or placeholder).
- [x] Production rejects SQLite (`app/utils/database.py`: requires `postgres://`/`postgresql://`).
- [x] Secure session cookies enforced in production (`HttpOnly`, `SameSite=Lax`, `Secure`, `PREFERRED_URL_SCHEME=https`).
- [x] Non-root Docker user (`appuser`), `HEALTHCHECK` (`/healthz`), Render probe (`/readyz`).
- [x] `.dockerignore` excludes `.env`, `*.db`/`*.sqlite`, `.venv`, `.local`, `receipts_storage`, `docs`, `tests`.
- [x] Cloud AI disabled by default (`AI_CLOUD_ENABLED=false`, `AI_CLOUD_FALLBACK=false`, `AI_CLOUD_OPT_IN=false`).
- [x] Self-hosted Bootstrap/Icons/Chart.js (`718.9 KB`), enforced nonce CSP, SW `finvora-public-shell-v7`.
- [x] `autoDeploy: false` in `render.yaml` (manual controlled promotion).

## Required Pre-Deploy Environment Variables
- `APP_ENV=production`, `FLASK_DEBUG=false`
- `SECRET_KEY` (generated, ≥ 32 chars)
- `DATABASE_URL` (Neon pooled PostgreSQL URI with `?sslmode=require`)
- `APP_BASE_URL` (canonical HTTPS origin)
- `ALLOW_PUBLIC_REGISTRATION` (`true`/`false` per launch policy)
- `RECEIPT_OCR_ENABLED=true`, `RECEIPT_PERSIST_FILES=false` (ephemeral free-tier disk)
- `MAIL_BACKEND` + `MAIL_FROM` + (`RESEND_API_KEY` or `SMTP_*`) if password reset emails are enabled
- `AI_ENABLED=false`, `AI_PROVIDER=rules` (do **not** expose local Ollama publicly)

## Pre-Launch Gate Steps
- [ ] Run `docker build -t finvora:phase19-test .`, verify `python:3.12-slim` runtime, RSS `< 512 MB`, and OCR matrix inside container.
- [ ] Run `tests/phase6_postgres_test.py` against local disposable PostgreSQL `18.7`.
- [ ] Review **`pymupdf==2.3` (`AGPL-3.0` / commercial dual license)** with legal counsel before commercial/closed-source SaaS distribution (no legal compliance claimed here).
- [ ] Back up target production Neon DB before running `flask --app wsgi:app db upgrade head`.
- [ ] Run `GET /healthz` and `GET /readyz` post-deploy, verify `schema: "ready"` and `200 OK`.
- [ ] Complete real-device mobile PWA smoke tests ([PWA_VERIFICATION.md](PWA_VERIFICATION.md)).
