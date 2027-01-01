# Rollback Plan — Phase 20.1 Beta

## Triggers
- `/healthz` or `/readyz` returns `503` > 2 minutes.
- Auth failure, calculation mismatch, CSV export regression, or elevated `5xx` / OOM restarts (`> 512 MB`).

## Application Rollback
1. On Render, redeploy the previous verified commit/image (`14b8af0` for Phase 20, or `bf32c9e` for Phase 19). `autoDeploy: false` prevents accidental rollouts.
2. Verify `GET /healthz` → `200`, `GET /readyz` → `200`, login, `/dashboard`, `/expenses` pagination, and `/reports/export`.

## Database Rollback
- Phase 20.1 introduces **zero schema migrations** (head remains `0010_guest_demo_mode`).
- If ever needed, restore the pre-deploy Neon Point-in-Time snapshot before running any Alembic downgrade.

## Client / Service Worker Rollback
- Bump `SHELL_CACHE` in `app/static/sw.js` (e.g., `finvora-public-shell-v9`) to evict cached public assets immediately (`/sw.js` is served `no-store`).
