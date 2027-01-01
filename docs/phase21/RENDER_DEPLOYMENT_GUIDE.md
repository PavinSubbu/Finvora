# Render Deployment Guide — Phase 21.7

> **Do NOT deploy automatically.** Follow these steps manually for the controlled friends-and-family beta.

## Architecture Review
- **Runtime:** Docker (`./Dockerfile`, `python:3.12-slim`, non-root `appuser`)
- **Start command:** `gunicorn -c config/gunicorn.conf.py wsgi:app` (`0.0.0.0:${PORT:-5000}`, `1` worker × `4` `gthread`)
- **Health check path:** `/readyz` (checks DB, schema head, local OCR)
- **Plan:** Render Free (`512 MB` RAM, ephemeral disk, sleeps after inactivity → `~15–45s` cold start)
- **Database:** Neon PostgreSQL free tier (`?sslmode=require`, pooled connection string)
- **AI:** `AI_ENABLED=false`, `AI_PROVIDER=rules` (zero localhost/Ollama dependency)
- **Background jobs:** None (on-demand only)
- **Temp filesystem:** `RECEIPT_PERSIST_FILES=false`, `RECEIPT_STORAGE_DIR=/tmp/finvora-receipts`

## 11-Step Beta Deployment Checklist
1. **Backup:** Create a Neon branch / Point-in-Time snapshot of the target database.
2. **Git release:** Push approved PR branch & merge to `main` (confirm `autoDeploy: false` in Render Dashboard).
3. **Env vars:** Verify every variable in [ENVIRONMENT_CHECKLIST.md](ENVIRONMENT_CHECKLIST.md) (no secret values committed).
4. **Rebuild Docker locally (post-`pypdfium2`):** Run `sudo docker build -t finvora:phase21-beta . && IMAGE=finvora:phase21-beta ./scripts/finvora_docker_final_test.sh`.
5. **Migration:** Run `flask --app wsgi:app db upgrade head` against target Neon DB (confirm head `0010_guest_demo_mode`).
6. **Deploy:** Trigger manual deploy on Render.
7. **Health check:** Verify `GET /healthz` → `200` (`"PostgreSQL (Neon)"`) and `GET /readyz` → `200` (`"schema": "ready"`).
8. **Guest Demo smoke test:** Open `/demo`, verify banner countdown stays stable, add/edit/delete one sample expense.
9. **Auth smoke test:** Register a test account, confirm empty isolated workspace, logout, verify `/expenses` redirects to `/login`.
10. **OCR smoke test:** Upload one synthetic English receipt image/PDF, confirm extracted total awaits manual review before saving.
11. **Mobile check & Rollback ready:** Smoke-test on Vivo V30 / Android Chrome / iPhone Safari; keep prior Render deploy + Neon snapshot ready for instant rollback ([ROLLBACK_PLAN.md](ROLLBACK_PLAN.md)).
