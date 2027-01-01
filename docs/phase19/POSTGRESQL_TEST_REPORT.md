# PostgreSQL Integration Report — Phase 19.5

**Overall Status:** **PARTIALLY VERIFIED**

## Local PostgreSQL (`18.7`) — **BLOCKED**
- Server: `PostgreSQL 18.7 (Ubuntu 18.7-0ubuntu0.26.04.1)` — `systemctl is-active postgresql` → **`active`**.
- Client: `psql (PostgreSQL) 18.7` — `/var/run/postgresql:5432 - accepting connections`, listening on `127.0.0.1:5432`.
- Blocker: `psql -l` failed with `FATAL: role "pavin" does not exist`.
- Exact minimum host command: `sudo -u postgres createuser -s pavin` (or create a dedicated non-superuser `CREATEDB` test role).

## Isolated Temporary Schema Tests on Neon Staging PostgreSQL (`18.7`)
- **Full `tests/phase6_postgres_test.py`:** **TIMED OUT (`300s`)** over remote Neon WAN (`597.7 ms` single-query ping RTT; hundreds of sequential roundtrips + 3 subprocess migrations). **Cleanup verified:** Both orphaned `phase8_*` schemas were explicitly dropped; `public.expenses = 0`, `public.users = 0`. Re-run `tests/phase6_postgres_test.py` against local PostgreSQL `18.7` once role `pavin` is provisioned (typically `< 15s` locally).
- **Focused PostgreSQL Verification (`p19_bench_*` temp schema on `STAGING_DATABASE_URL`, dropped in `finally`):**
  - Fresh schema creation (`db.create_all()` — 33 tables): **PASS**
  - `ck_debts_interest_method` CHECK constraint enforcement (rejected invalid `'reducing'`, accepted `'reducing_balance'`): **PASS**
  - `unique_email` constraint enforcement: **PASS**
  - `transaction_rollback` leaves row count unchanged: **PASS**
  - `user_isolation` (Alice sees `0` of Bob's rows): **PASS**
  - Concurrent inserts (`4` threads × `5` inserts = `20` rows, `₹205.00`, `0` errors): **PASS**
  - 10,000-row Decimal/aggregation parity (`pg_report_count = 10,000 == pg_sql_count = 10,000`, `pg_report_total = ₹2,507,000.00 == pg_sql_total = ₹2,507,000.00`): **PASS**
  - Existing `public` schema untouched (`alembic_version = ['0010_guest_demo_mode']`, `0` users, `0` expenses): **PASS**
