# Neon Staging Verification Report — Finvora 2.0 (Phase 17.15)

**Status:** **`BLOCKED`** *(no explicit Neon staging branch credentials configured in this session; production database was NOT accessed).*

## Configuration & Readiness Review
- **SSL Enforcement:** `normalize_database_url()` automatically appends `?sslmode=require` when hostname contains `neon.tech` and `sslmode` is omitted ✅.
- **Scale-to-Zero Recovery:** `pool_pre_ping=True` + `pool_recycle=300` + `init_database()` retry loop (`max_attempts=3`, 1s backoff) handle Neon cold starts cleanly ✅.
- **Migration Safety:** Production boot never runs `db.create_all()`; schema changes run explicitly via `flask --app wsgi:app db upgrade head` (`0010_guest_demo_mode`) ✅.
- **Blueprint Readiness (`render.yaml`):** `autoDeploy: false`, `healthCheckPath: /readyz`, `APP_ENV=production`, `FLASK_DEBUG=false`, `SECRET_KEY` auto-generated, `DATABASE_URL` manual sync ✅.

## Repeatable Staging Verification Procedure
1. In the Neon Console, create an **isolated staging branch** (never test on `main`/production).
2. Copy the pooled connection string (`?sslmode=require`) into a local temporary shell env var `STAGING_DATABASE_URL` (do not commit to Git or overwrite `.env`).
3. Run:
   ```bash
   DATABASE_URL="$STAGING_DATABASE_URL" APP_ENV=development DB_AUTO_CREATE=false \
     .venv/bin/flask --app wsgi:app db upgrade head
   DATABASE_URL="$STAGING_DATABASE_URL" .venv/bin/python tests/phase6_postgres_test.py
   ```
4. Verify `/astra/insights` query latency over Neon RTT (see P1 finding in `DATABASE_AUDIT.md`).
5. Delete or reset the disposable staging branch after verification.
