# Production Rollback Plan — Phase 19.13

## Triggers for Rollback
- `/healthz` or `/readyz` returns `503` for > 2 minutes after promotion.
- Authentication/login, expense/income writes, or financial aggregation mismatch.
- Elevated HTTP `5xx` rate, OOM restarts (`> 512 MB` on Render free tier), or CSP breaking core UI scripts.

## Application Rollback (Render / Docker)
1. In Render Dashboard (or container orchestrator), immediately redeploy the **previous verified image / commit** (`autoDeploy: false` keeps promotion explicit).
2. Verify `/healthz` returns `200` and `connection: "healthy"`.
3. Verify login, dashboard, and one read-only report page render with `0` console/5xx errors.

## Database Rollback (Alembic / Neon)
1. **Preferred for data-safe recovery:** Restore Neon **Point-in-Time / branch snapshot** taken immediately before migration.
2. **Schema downgrade (only if no incompatible data written):**
   ```bash
   flask --app wsgi:app db current
   flask --app wsgi:app db downgrade <previous_revision>
   ```
   *(Current head: `0010_guest_demo_mode`; previous revision: `0009_phase12_final`. Note: `0010_guest_demo_mode` downgrade verified in `tests/guest_demo_test.py`.)*
3. **Never** run destructive schema downgrades on production without a verified backup snapshot first.

## Service Worker / Client Cache Rollback
- `/sw.js` is served with `Cache-Control: no-store`. If a static asset defect ships, bump `SHELL_CACHE` (e.g. `finvora-public-shell-v8`) so clients immediately evict the previous cache on next navigation.
