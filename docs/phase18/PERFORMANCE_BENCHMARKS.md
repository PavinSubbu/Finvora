# Performance Benchmarks — Finvora 2.0 (Phase 18.10 & 18.12)

## Before (Phase 17) vs After (Phase 18)
| Metric | Phase 17 | Phase 18 | Delta |
| --- | ---: | ---: | --- |
| `/astra/insights` cold SQL queries | `228` | `23` *(first-ever insert pass: `46`)* | **`-89.9%`** |
| `/astra/insights` warm HTTP SQL queries | `217` | **`12`** | **`-94.5%`** |
| `/astra/insights` response time (local SQLite) | `162.8 ms` | **`12.5–17.1 ms`** | **`9.5×–13.0×` faster** |
| `/astra/insights` `1,000`-txn uncached queries | Linear/repeated | **`10` (`82.4 ms`)** | **`O(1)`** |
| `/dashboard` response time | `12.5 ms` (`12` q) | **`6.9 ms` (`12` q)** | **`1.8×` faster** |
| `/receipts` response time | `119.2 ms` | **`2.6 ms`** | **`45.8×` faster** |
| `/readyz` response time | `95.6 ms` | **`1.2 ms`** | **`79.7×` faster** |
| `get_ocr_status()` warm call | `58.9 ms` | **`0.011–0.012 ms`** | **`>4,900×` faster** |
| OCR `90°` rotated receipt confidence | `34.1%` (FAIL) | **`96.0%` (PASS)** | **`+61.9 pts`** |
| Self-hosted vendor bundle (`app/static/vendor/`) | `0 B` (CDN) | **`718.9 KB`** | **100% CDN-independent** |
| Complete workspace (incl. `.venv` `783 MB`, `docs/qa` `73.6 MB`, `.local` `35.5 MB`) | `~916.6 MB` | `~917.3 MB` | `+0.7 MB` vendor |
| Deployment-relevant source/assets (excl. caches/tests/docs) | `~3.67 MB` | **`~4.39 MB`** | `+718.9 KB` vendor |
