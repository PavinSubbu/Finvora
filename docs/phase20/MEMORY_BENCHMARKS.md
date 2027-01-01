# Memory Benchmarks — Phase 20.1

> **Important Honesty Note:** Docker daemon access is blocked in this environment (`docker.sock` unavailable). The numbers below are **real host Gunicorn RSS measurements** (master + worker via `psutil.Process.memory_info().rss` + recursive children) running `gunicorn -c config/gunicorn.conf.py wsgi:app` (`1` worker, `4` `gthread` threads, Python `3.14.4`). They are **not** cgroup container RSS measurements.

**Raw Evidence:** `docs/phase20/_gunicorn_memory_raw.json`

## Gunicorn Runtime RSS (250 synthetic expenses + income)
| Scenario | Total RSS (MB) | Status / Detail |
| --- | ---: | --- |
| 1. Idle application | `202.93` | `/healthz` 200 |
| 2. Login (`POST /login`) | `211.43` | HTTP 200 |
| 3. Dashboard | `211.43` | HTTP 200 |
| 4. Expenses (paginated) | `211.90` | HTTP 200 |
| 5. Analytics | `211.91` | HTTP 200 |
| 6. Reports + CSV | `212.02` | HTTP 200 |
| 7. Receipts page | `212.12` | HTTP 200 |
| 8. Concurrent (8 parallel reqs) | **`217.00`** | `8/8` HTTP 200 |
| 9. Guest demo | `217.04` | *(script hit `/demo/start` 404; `/demo` verified in browser/tests)* |

- **Peak RSS:** **`217.04 MB`**
- **Budget `< 512 MB`:** **PASS** (`294.96 MB` margin)
- **Operating headroom `< 400 MB`:** **PASS** (`182.96 MB` margin)
- **Graceful shutdown (SIGTERM):** **PASS** (`766.6 ms`)

## Impact of Phase 20 `/expenses` Pagination on Peak Memory
- **Before pagination (`10,000` rows):** single `GET /expenses` spiked process RSS by **`+175.8 MB`** (`212.08 → 387.88 MB`). Two concurrent unpaginated requests risked OOM on a `512 MB` Render container.
- **After pagination (`10,000` and `50,000` rows):** `GET /expenses` RSS delta is **`0.0 MB`** (`212.51 → 212.51 MB`).

## OCR / PDF Pipeline Memory
- Across all `18` synthetic OCR/PDF matrix tests (including `2400×1600` PNG, rotated images, multi-page PDF, and oversized `16 MB` PDF rejection): RSS **`170.00 MB → 315.65 MB`** (`+145.65 MB`, still well below `400 MB` headroom and `512 MB` cap).
