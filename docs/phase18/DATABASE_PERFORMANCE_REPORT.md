# Database Performance Report — Finvora 2.0 (Phase 18.2)

**Issue Resolved:** **`P17-01` (RESOLVED)**

## Before vs After — `/astra/insights`
| Metric | Phase 17 (Before) | Phase 18 (After) | Improvement |
| --- | ---: | ---: | --- |
| Cold load SQL queries | `228` | **`46` (1st ever w/ inserts) / `23` (cache-cold)** | **~80–90% reduction** |
| Warm HTTP load SQL queries | **`217`** | **`12`** *(target: `<= 15`)* | **`94.5%` reduction** |
| Response time (local SQLite) | `162.8 ms` | **`12.5 ms`–`17.1 ms`** | **`9.5×`–`13.0×` faster** |
| Health score / alert parity | `81.5` / `10` | **`81.5` / `10`** | **100% exact match** |
| Scale invariance (`0` vs `200` txns, uncached full refresh+persist) | Linear/repeated | **`19` vs `18` (`O(1)`)** | **Constant query count** |
| `1,000` txns steady-state uncached (`force=True`) | — | **`10` queries (`82.4 ms`, `total_exp=12400.00`)** | **Exact Decimal parity** |

## Architecture Implemented
Created [app/ai/request_snapshot.py](../../app/ai/request_snapshot.py) (`UserFinancialSnapshot`):
- Strictly **request-scoped (`flask.g`)** and **per-user** (`user_id` key — zero cross-user caching).
- Uses `_detach_row()` (`SimpleNamespace` copies of `__table__.columns`) so mid-request commits (e.g. `refresh_alerts()`) **never expire cached ORM attributes** or trigger lazy per-row SQL refreshes.
- Batches `expenses`, `incomes`, `debt_payments`, `savings_goals`, `savings_transactions`, `debts`, `budgets`, `reminders`, `alert_preference`, and `anomaly_decisions` — each loaded **at most once per request**.
- Exposes `invalidate_request_snapshot(user_id)` and `snapshot_scope(user_id)`.
- Verified zero cross-user leak and full compatibility via `tests/phase10d_test.py` (`251/251`) and `tests/phase18_test.py`.
