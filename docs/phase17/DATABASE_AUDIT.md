# Database Audit — Finvora 2.0 (Phase 17.7)

**Status:** **`VERIFIED` (SQLite schema parity & Alembic)** / **`BLOCKED` (PostgreSQL runtime)**

## Schema & Model Parity
- **Alembic head:** Single clean head `0010_guest_demo_mode` (`10` linear revisions from `<base>`).
- **Disposable SQLite Parity Check (`alembic upgrade head` vs `db.create_all()`):**
  - Application tables: **`32 / 32` match exactly** (`alembic_version` excluded).
  - Column name diffs: **`0`**
  - Column nullability diffs: **`0`**
  - Index diffs: **`0`**
  - Foreign key count diffs: **`0`**
- **Existing local DB files:** No `.db` / `.sqlite` files tracked in Git or present in repository root.

## Per-Route SQL Query Profile (Flask Test Client, Demo Dataset)
| Route | Status | Time (ms) | SQL Queries | HTML Bytes | Assessment |
| --- | ---: | ---: | ---: | ---: | --- |
| `/dashboard` | 200 | 12.5 | **12** | 59,520 | Healthy (within `<=12` target) |
| `/expenses` | 200 | 33.2 | **1** | 187,238 | Healthy queries; large DOM payload |
| `/income` | 200 | 34.1 | **4** | 56,783 | Healthy |
| `/budget` | 200 | 36.6 | **14** | 51,406 | Healthy |
| `/savings` | 200 | 31.8 | **2** | 49,349 | Healthy |
| `/debts` | 200 | 30.3 | **2** | 40,592 | Healthy |
| `/emi-calculator` | 200 | 13.8 | **0** | 37,117 | Healthy |
| `/repayment-planner` | 200 | 22.6 | **2** | 47,659 | Healthy |
| `/calendar` | 200 | 39.7 | **9** | 54,249 | Healthy |
| `/recurring` | 200 | 15.9 | **2** | 47,639 | Healthy |
| `/analytics` | 200 | 31.0 | **6** | 48,861 | Healthy |
| `/reports` | 200 | 29.7 | **7** | 53,655 | Healthy |
| `/astra` | 200 | 25.9 | **6** | 68,023 | Healthy |
| **`/astra/insights`** | **200** | **162.8** | **228 (cold) / 217 (warm)** | **114,184** | **P1 N+1 / Repeated-Query Hotspot** |
| `/receipts` | 200 | 119.2 | **4** | 56,425 | Healthy (includes OCR status probe) |
| `/statements` | 200 | 11.2 | **1** | 37,789 | Healthy |
| `/profile` | 200 | 13.5 | **0** | 40,839 | Healthy |
| `/settings` | 200 | 8.1 | **0** | 41,587 | Healthy |

## P1 Finding — `/astra/insights` Repeated Queries
Even on a **second warm request**, `/astra/insights` executes **`217` SQL queries**:
- `45×` `SELECT expenses.amount, expenses.category FROM expenses`
- `28×` `SELECT reminders.* FROM reminders`
- `21×` `SELECT coalesce(sum(incomes.amount))`
- `21×` `SELECT coalesce(sum(debt_payments.amount))`
- `20×` `SELECT savings_transactions.amount`
- `13×` `SELECT debts.*`
- `11×` `SELECT budgets.*`
- **Root cause:** Multiple independent intelligence engines (`forecast_service`, `alerts_engine`, `anomaly_engine`, `pattern_engine`, `monthly_summary`, `financial_health`) each re-query historical months independently without a shared request-scoped snapshot cache.
- **Impact:** Negligible on local SQLite (163 ms), **severe on remote Neon PostgreSQL** (~5–7 seconds at 25–30 ms RTT per query). Recommend refactoring into a single request-scoped financial snapshot loader in Phase 18 before production launch.
