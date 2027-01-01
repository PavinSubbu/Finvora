# Real Database Performance Benchmarks — Phase 19.6

**Database:** Neon Staging PostgreSQL `18.7` (isolated temporary schema `p19_bench_20261231_221507_104435`, dropped in `finally`)  
**Raw Evidence:** `docs/phase19/_pg_bench_raw.json`  
**Auth Verified:** Every request returned HTTP **`200`** (authenticated session).  
**Network Context:** Remote Neon TLS RTT is ~`100–600 ms` per query (plus one transient wake retry logged at startup: `Database connection attempt 1/3 failed; retrying in 1 second`). Absolute HTTP times reflect remote WAN RTT × query count; **SQL query count scaling** is the primary optimization metric.

## SQL Query Counts (`0 → 100 → 1,000 → 10,000` Synthetic Expenses)
| Route | 0 rows (Cold/Warm) | 100 rows (Cold/Warm) | 1,000 rows (Cold/Warm) | 10,000 rows (Cold/Warm) | Scaling |
| --- | :---: | :---: | :---: | :---: | --- |
| `/dashboard` | `12 / 12` | `12 / 12` | `12 / 12` | `12 / 12` | **`O(1)`** |
| `/astra/insights` | `29 / 24` | `30 / 24` | `28 / 24` | `29 / 24` | **`O(1)`** |
| `/analytics` | `8 / 8` | `8 / 8` | `8 / 8` | `8 / 8` | **`O(1)`** |
| `/reports` | `7 / 7` | `9 / 9` | `9 / 9` | `9 / 9` | **`O(1)`** |
| `/expenses` | `3 / 3` | `3 / 3` | `3 / 4` | `3 / 3` | **`O(1)`** |
| `/savings` | `4 / 4` | `4 / 4` | `4 / 4` | `4 / 4` | **`O(1)`** |
| `/debts` | `4 / 4` | `4 / 4` | `4 / 4` | `4 / 4` | **`O(1)`** |

## Warm HTTP / SQL Execution Times (ms, Remote Neon WAN)
| Route | 0 rows | 100 rows | 1,000 rows | 10,000 rows |
| --- | ---: | ---: | ---: | ---: |
| `/dashboard` | `2,280 / 1,970` | `1,598 / 1,401` | `1,439 / 1,264` | `2,022 / 1,824` |
| `/astra/insights` | `3,994 / 3,539` | `2,881 / 2,432` | `4,080 / 3,231` | `7,777 / 5,372` |
| `/analytics` | `1,324 / 1,104` | `1,026 / 806` | `853 / 716` | `1,251 / 997` |
| `/reports` | `1,230 / 911` | `1,320 / 1,111` | `1,424 / 1,279` | `1,114 / 973` |
| `/expenses` | `930 / 605` | `624 / 398` | `2,383 / 1,564` | **`4,478 / 2,125`** |
| `/savings` | `714 / 405` | `406 / 243` | `789 / 668` | `599 / 475` |
| `/debts` | `716 / 502` | `507 / 345` | `1,241 / 813` | `599 / 474` |

## Key Findings & Honest Notes
1. **Phase 18 `P17-01` optimization confirmed on real PostgreSQL:** `/astra/insights` remains strictly **`O(1)`** from `0` to `10,000` rows (`24` warm queries vs Phase 17's `217` warm — **`-88.9%`**). On SQLite warm count was `12`; the extra `12` queries on PostgreSQL represent auth/session/PostgreSQL-dialect statements worth inspecting if targeting sub-second remote Neon WAN latency.
2. **Real scaling opportunity (`10,000` rows):** `/expenses` executes only `3` queries, yet takes `4.48s` HTTP (`2.12s` SQL) at `10,000` rows because it fetches and HTML-renders all rows in one page without pagination. Add server-side pagination for heavy power users.
3. **Memory (RSS):** Flat **`545.75 MB`** across `0 → 10,000` rows (process already had `pymupdf` + `opencv` + `numpy` + test harness imported). Note: validate live Gunicorn RSS inside Docker against Render free tier's `512 MB` RAM limit!
4. **Concurrency & Parity:** `4`-thread concurrent insert test **`20/20` (`₹205.00`, `0` errors)**; `10,000`-row Decimal parity **`MATCH`** (`₹2,507,000.00`).
5. **Wall-clock note:** Background run spanned a host suspend/resume window; individual request timings were measured with `time.perf_counter()`.
