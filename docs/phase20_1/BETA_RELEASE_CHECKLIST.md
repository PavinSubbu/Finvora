# Controlled Beta Release Checklist — Phase 20.1

> **Do NOT deploy automatically.** This checklist prepares a future human-approved friends-and-family beta on Render + Neon PostgreSQL.

## 1. Render Blueprint Review (`render.yaml`)
- [x] `runtime: docker`, `plan: free`, `dockerfilePath: ./Dockerfile`
- [x] `healthCheckPath: /readyz`, `autoDeploy: false`
- [x] `APP_ENV=production`, `FLASK_DEBUG=false`
- [x] `AI_ENABLED=false`, `AI_PROVIDER=rules`, `AI_CLOUD_ENABLED=false`, `AI_CLOUD_FALLBACK=false`, `AI_CLOUD_OPT_IN=false`
- [x] `RECEIPT_OCR_ENABLED=true`, `RECEIPT_PERSIST_FILES=false` (ephemeral free-tier disk)

## 2. Environment Variable Checklist (NO Secret Values)
- `SECRET_KEY` (auto-generated or >= 32 random chars)
- `DATABASE_URL` (Neon pooled PostgreSQL URI with `?sslmode=require`)
- `APP_BASE_URL` (canonical `https://` origin)
- `ALLOW_PUBLIC_REGISTRATION` (`true` for invited signup, or `false` if Guest Demo / admin-created only)
- `MAIL_BACKEND` (`none` for beta without email reset, or `resend`/`smtp` with `MAIL_FROM` + credentials)
- `SESSION_LIFETIME_HOURS` (`12`)

## 3. Database Migration & Backup Procedure
1. Create a **Neon branch/Point-in-Time backup** before migrating.
2. Run `flask --app wsgi:app db upgrade head` (target head: `0010_guest_demo_mode`).
3. Confirm `GET /healthz` → `200` and `GET /readyz` → `200` (`schema: "ready"`).

## 4. Pre-Beta Verification Gates
- [ ] Run `./scripts/verify_docker_p20_1.sh` with a disposable PostgreSQL URL on a Docker-enabled host.
- [ ] Smoke-test Guest Demo (`/demo`), banner countdown stability, reset, and conversion to account.
- [ ] Verify rules-based Finvora AI replies work cleanly with `AI_PROVIDER=rules` (no Ollama required).
- [ ] Confirm error logs hide credentials, session tokens, and tracebacks (`503` safe payload).
- [ ] Complete physical mobile device tests ([REAL_DEVICE_CHECKLIST.md](../phase20/REAL_DEVICE_CHECKLIST.md)).

## 5. Privacy-Conscious Feedback Collection
- Ask beta testers to **start with Guest Demo synthetic data** — do **not** enter real bank passwords, card numbers, or sensitive documents.
- Collect feedback via a simple form or GitHub issue template asking only: device model, OS/browser, viewport/theme, steps to reproduce, and non-sensitive screenshot (crop personal amounts).
- Never enable third-party session-replay or analytics trackers without explicit consent.
