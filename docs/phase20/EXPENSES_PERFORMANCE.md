# `/expenses` Performance Optimization Report — Phase 20.3

**Status:** **VERIFIED** *(Targets crushed on both SQLite and real PostgreSQL 18)*

## Root Cause Analysis
Before optimization, `GET /expenses` ran only **`3` SQL queries** (`0.25 ms` SQL time on SQLite), yet took **`1,333.44 ms` locally** and **`4,480 ms` over Neon WAN** at `10,000` records because:
1. It loaded **all 10,000 full ORM rows** with no pagination.
2. `app/templates/expenses.html` rendered **both** a desktop `<table>` row AND a mobile timeline card for every expense (**20,000 DOM rows**), producing **`38,237.8 KB` (`37.3 MB`) of HTML** and spiking process RSS by **`+175.8 MB`**.
3. The template looped through all rows in Jinja2 to compute average spend and top category.

## Optimizations Implemented
- **`app/routes/core.py` (`expenses_page`):**
  - Server-side pagination: default **`25`**, selectable **`25 / 50 / 100`**, invalid values clamped safely.
  - Deterministic SQL ordering with `id` tie-breaker: `date-desc`, `date-asc`, `amount-desc`, `amount-asc`.
  - Single `GROUP BY Expense.category` query computes accurate `total_count`, `filtered_total`, `avg_spend`, `top_category`, and `top_category_total` across **ALL matching rows** (not just current page).
  - `load_only(...)` limits fetched columns to `id, title, description, category, date, amount`.
  - Existing composite indexes `ix_expenses_user_date` and `ix_expenses_user_category` retained.
- **`app/services/analytics.py`:**
  - Added optional `q` (search query, LIKE-escaped) support to `parse_report_filters` / `build_filter_conditions`.
  - Switched `generate_expenses_csv()` to `.yield_per(500)` column-tuple streaming so CSV export always downloads **ALL matching records**, never just the active page.
- **`app/templates/expenses.html`:**
  - Uses server-computed summary metrics (zero Jinja aggregation loop).
  - Server-side sort links preserving `q`, `category`, `date`, `per_page` (resets `page=1`).
  - Direct **Export CSV** button passing active filters (`q`, `category`, `start_date`, `end_date`).
  - Accessible windowed pagination bar + `25 / 50 / 100` row selector (`>=44px` mobile touch targets).

## Before vs After — SQLite (Local)
| Dataset | Queries | Before HTML | After HTML | Before Median | After Median | After p95 | Before RSS Delta | After RSS Delta |
| ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 0 rows | `3 → 3` | `36.20 KB` | `36.67 KB` | `4.34 ms` | `5.61 ms` | `7.91 ms` | `0.0 MB` | `0.0 MB` |
| 100 rows | `3 → 4` | `454.75 KB` | `146.71 KB` | `18.29 ms` | `11.70 ms` | `15.65 ms` | `0.0 MB` | `0.0 MB` |
| 1,000 rows | `3 → 4` | `3,974.59 KB` | `140.88 KB` | `129.09 ms` | `14.56 ms` | `39.63 ms` | `0.0 MB` | `0.0 MB` |
| **10,000 rows** | `3 → 4` | **`38,237.80 KB`** | **`137.64 KB` (-99.64%)** | **`1,333.44 ms`** | **`13.70 ms` (-99.0%)** | **`39.59 ms`** | **`+175.8 MB`** | **`0.0 MB`** |
| **50,000 rows** | `→ 4` | *(~190 MB est.)* | **`138.02 KB`** | *(OOM risk)* | **`42.71 ms`** | **`69.52 ms`** | *(OOM risk)* | **`0.0 MB`** |

## After — Real Local PostgreSQL 18 (`finvora_phase20_test`)
| Dataset | Queries | SQL Median | HTTP Median | HTTP p95 | HTML Size | Target |
| ---: | ---: | ---: | ---: | ---: | ---: | --- |
| 0 rows | `3` | `2.30 ms` | `10.00 ms` | `11.53 ms` | `37.21 KB` | — |
| 100 rows | `4` | `3.77 ms` | `19.74 ms` | `30.73 ms` | `144.60 KB` | — |
| 1,000 rows | `4` | `4.26 ms` | `18.88 ms` | `20.88 ms` | `138.78 KB` | — |
| **10,000 rows** | **`4`** | `11.77 ms` | **`23.07 ms`** | `37.19 ms` | **`135.50 KB`** | **`< 1,000 ms` PASS (43× faster)** |
| **50,000 rows** | **`4`** | `29.09 ms` | **`42.57 ms`** | `44.38 ms` | **`135.86 KB`** | **`< 1,500 ms` PASS (35× faster)** |

- **CSV export integrity on PG 18 (`50k` rows):** `GET /reports/export?category=Food` returned **all `10,000` matching Food rows + header (`10,001` lines)**.
- **Raw Evidence:** `docs/phase20/_expenses_bench_before.json`, `_expenses_bench_after.json`, `_pg_full_verify.json`.
