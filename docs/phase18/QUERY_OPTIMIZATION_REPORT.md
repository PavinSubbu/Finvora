# App-Wide Query Optimization Report — Finvora 2.0 (Phase 18.3)

## Full Route Benchmark (Phase 17 vs Phase 18, Isolated SQLite Demo Dataset)
| Route | Phase 17 ms | Phase 18 ms | Phase 18 Queries | Payload (B) |
| --- | ---: | ---: | ---: | ---: |
| `/dashboard` | 12.5 | **6.9** | 12 | 59,401 |
| `/expenses` | 33.2 | **21.1** | 1 | 187,169 |
| `/income` | 34.1 | **23.9** | 4 | 56,714 |
| `/budget` | 36.6 | **32.8** | 14 | 51,337 |
| `/savings` | 31.8 | **24.8** | 2 | 49,280 |
| `/debts` | 30.3 | **12.0** | 2 | 40,523 |
| `/emi-calculator` | 13.8 | **8.1** | 0 | 36,989 |
| `/repayment-planner` | 22.6 | **23.9** | 2 | 47,590 |
| `/calendar` | 39.7 | **36.1** | 9 | 54,171 |
| `/recurring` | 15.9 | **16.8** | 2 | 47,601 |
| `/analytics` | 31.0 | **17.5** | 6 | 48,742 |
| `/reports` | 29.7 | **19.0** | 7 | 53,536 |
| `/astra` | 25.9 | **13.3** | 6 | 67,954 |
| **`/astra/insights`** | **162.8** | **17.1** *(warm `12.5`)* | **`12` warm / `23` cold** | 114,065 |
| **`/receipts`** | **119.2** | **2.6** *(60s OCR status TTL)* | 4 | 56,356 |
| `/statements` | 11.2 | **4.3** | 1 | 37,720 |
| `/profile` | 13.5 | **7.0** | 0 | 40,770 |
| `/settings` | 8.1 | **6.1** | 0 | 41,518 |
| `/readyz` | 95.6 | **1.2** | 2 | 152 |

## Key Optimizations Applied
1. **`app/ai/request_snapshot.py`** wired across `financial_health.py`, `savings_intelligence.py`, `debt_intelligence.py`, `spending_analysis.py`, `anomaly_engine.py`, `forecast_service.py`, `alerts_engine.py`, and `insights_service.py`.
2. **Batched `persist_insights_snapshots()`** in `app/ai/insights_service.py` (1 query for existing `ForecastSnapshot` rows, 1 query for `AIInsight` rows, fixed `str(horizon)` key match, skips redundant `UPDATE`/`COMMIT` when unchanged while preserving `committed: True` return contract).
3. **60-second TTL cache** on `get_ocr_status()` in `app/receipts/ocr_engine.py`: cold `58.9 ms` → cached **`0.011 ms`**, cutting `/receipts` TTFB by **`45.8×`**.
4. **Pagination note:** `/expenses` uses `1` SQL query (`21.1 ms`) and client-side sort/filter over loaded records; server-side pagination remains a safe future enhancement if individual accounts exceed `>1,000` rows.
