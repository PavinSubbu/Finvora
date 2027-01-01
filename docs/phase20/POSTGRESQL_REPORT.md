# PostgreSQL Full Verification Report — Phase 20.2

**Status:** **VERIFIED** *(isolated, disposable local PostgreSQL 18 cluster — zero production/Neon writes)*

## Environment & Least-Privilege Identity
- **Binary:** `/usr/lib/postgresql/18/bin/{initdb,postgres,pg_ctl}` (ephemeral cluster at `/tmp/finvora_pg_p20`, port `55432`, stopped cleanly after tests)
- **Database:** `finvora_phase20_test`
- **Role:** `finvora_test` (`LOGIN NOSUPERUSER NOCREATEROLE NOREPLICATION`, `rolsuper = false`)
- **Timezone:** `Asia/Kolkata`
- **Raw Evidence:** `docs/phase20/_pg_full_verify.json`

## Real Production Bug Discovered & Fixed
During the `ON DELETE CASCADE` user-deletion test on PostgreSQL 18, **`app/ai/insights_cache.py:85` (`_capture_users`) crashed with `sqlalchemy.orm.exc.ObjectDeletedError`**:
- On `before_commit`, deleting a `User` caused `getattr(obj, "id", None)` to attempt an expired-attribute reload on the deleted instance.
- **Fix:** Switched `_capture_users()` to inspect `sqlalchemy.inspect(obj).dict` and `.identity` directly without triggering DB reloads. Verified with dedicated regression test in `tests/phase20_test.py`.

## Suite 1 — `tests/phase6_postgres_test.py` (Unmodified)
- **Result:** **`91/91 PASS`** (exit `0`, `24s` total including Alembic head migration!)
- Covered: fresh schema migration to `0010_guest_demo_mode`, NOT NULL owner backfill/enforcement, auth, CRUD, search/escaping (`%`), category/date filtering, cross-user isolation, analytics, budgets, CSV export, password reset invalidation, `503` health check failure safety, legacy migration upgrade, and full rollback to `base`.

## Suite 2 — Extended Phase 20 PostgreSQL Verification (`23/23 PASS`)
| Check | Result |
| --- | --- |
| DB identity & non-superuser role (`rolsuper=False`) | **PASS** |
| `NOT NULL` constraint (`expenses.user_id`) | **PASS** |
| `UNIQUE` constraint (`budgets(user_id, year, month, category)`) | **PASS** |
| `CHECK` constraint (`budgets.month` 1..12) | **PASS** |
| `FOREIGN KEY` constraint (`expenses.user_id -> users.id`) | **PASS** |
| Transaction rollback (zero partial writes) | **PASS** |
| `Decimal` precision (`0.10 + 0.20 == 0.30`, `9999999.99`) | **PASS** |
| Leap day (`2024-02-29`) & server timezone (`Asia/Kolkata`) | **PASS** |
| Duplicate transaction entries (distinct PKs) | **PASS** |
| `20` concurrent multi-threaded writes | **PASS** (`20/20`) |
| Multi-user isolation (`Alice` sees `0` of `Bob`'s rows) | **PASS** |
| Pool exhaustion (`TimeoutError`) & immediate recovery | **PASS** |
| Connection lifecycle (`SELECT 1`, `pool_pre_ping`) | **PASS** |
| `ON DELETE CASCADE` (zero orphan expenses/budgets) | **PASS** *(after `insights_cache.py` fix)* |
| Real PG 18 `/expenses` pagination (`10k`: `23.07 ms`, `50k`: `42.57 ms`) | **PASS** |
| Real PG 18 CSV export (`50k` total, `category=Food` → `10,001` lines incl. header) | **PASS** |

*Note:* `Expense.amount` and `Budget.amount` column types remain `Float` in existing schema to avoid risky schema churn; Python calculations convert with `to_decimal()`. Migrating monetary columns to `NUMERIC(14, 2)` is documented as a future hardening recommendation.
