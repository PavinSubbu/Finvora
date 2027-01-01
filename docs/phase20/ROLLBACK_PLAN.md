# Production Rollback Plan — Phase 20

## Rollback Triggers
- `/healthz` or `/readyz` returns `503` for > 2 minutes.
- Authentication, CRUD writes, CSV exports, or financial totals mismatch.
- Elevated HTTP `5xx` rate, OOM restarts (`> 512 MB`), or CSP violations breaking first-party scripts.

## Application Rollback (Render / Docker)
1. Redeploy the previous verified container image / commit (`bf32c9e` or prior production tag). `autoDeploy: false` keeps promotion explicit.
2. Confirm `GET /healthz` → `200` and `GET /readyz` → `200` (`schema: "ready"`).
3. Smoke-test login, `/dashboard`, `/expenses` pagination, and `/reports/export`.

## Database Rollback (Alembic / Neon)
- **Preferred:** Restore Neon Point-in-Time snapshot captured immediately before deployment.
- **Schema revision:** Phase 20 introduces **zero schema migrations** (head remains `0010_guest_demo_mode`; previous `0009_phase12_final`). No DB downgrade is required to roll back Phase 20 application code.

## Service Worker / Client Asset Rollback
- `/sw.js` is served with `Cache-Control: no-store`. If an asset issue occurs, bump `SHELL_CACHE` (from `finvora-public-shell-v8` → `v9`) to evict cached assets on next navigation.
