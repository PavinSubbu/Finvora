# PostgreSQL Integration Test Report — Finvora 2.0 (Phase 17.14)

**Status:** **`BLOCKED`** *(neither local PostgreSQL server/`psql` nor Docker is installed in this environment).*

## Static Readiness Review
- **Driver:** `psycopg[binary]==3.3.10` installed in `.venv` ✅.
- **URL Normalization (`app/utils/database.py`):** Converts legacy `postgres://` to `postgresql://` for SQLAlchemy 2.x; enforces `sslmode=require` for `neon.tech` hosts ✅.
- **Connection Pooling:** `pool_pre_ping=True`, `pool_recycle=300`, `pool_timeout=30`, `connect_args={"connect_timeout": 10}` ✅.
- **Production Guard:** Refuses startup when `APP_ENV=production` or `RENDER=true` if `DATABASE_URL` is missing or non-PostgreSQL ✅.
- **Minor naming note:** `get_database_backend_label()` returns `"PostgreSQL (Neon)"` for any PostgreSQL URL (intentionally asserted by `tests/phase8_test.py:149` and `tests/phase6_postgres_test.py:209`).
- **Existing test suite:** `tests/phase6_postgres_test.py` present and ready to run once Postgres is available.
- **Performance risk flagged for PostgreSQL:** `/astra/insights` triggers **217–230 sequential SQL queries** per page load (see `DATABASE_AUDIT.md`). Acceptable on local SQLite (163 ms), **likely slow (~5–7s)** over remote Neon PostgreSQL RTT!

## Commands to Execute Against Disposable Local PostgreSQL
```bash
sudo apt-get update && sudo apt-get install -y postgresql postgresql-client
sudo systemctl start postgresql
sudo -u postgres psql -c "CREATE USER finvora_qa WITH PASSWORD 'qa_local_only';"
sudo -u postgres psql -c "CREATE DATABASE finvora_qa_db OWNER finvora_qa;"
DATABASE_URL="postgresql://finvora_qa:qa_local_only@127.0.0.1:5432/finvora_qa_db" \
  .venv/bin/python tests/phase6_postgres_test.py
```
