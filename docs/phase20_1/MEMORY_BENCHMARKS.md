# Memory Benchmarks — Phase 20.1

> **Separation Notice:** Container cgroup memory measurements remain **BLOCKED** pending Docker daemon access ([DOCKER_VERIFICATION.md](DOCKER_VERIFICATION.md)). All measurements below are **actual host process RSS** via `psutil` / `resource.getrusage`.

## Host Gunicorn Runtime RSS (Phase 20 Baseline — Unchanged App Footprint)
- Config: `gunicorn -c config/gunicorn.conf.py wsgi:app` (`workers=1`, `threads=4`, `worker_class="gthread"`)
- Idle: **`202.93 MB`**
- Login / Dashboard / Paginated Expenses / Analytics / Reports+CSV / Receipts: **`211.43–212.12 MB`**
- 8 concurrent requests: **`217.00 MB`** (`8/8` HTTP 200)
- Peak RSS: **`217.04 MB`** (`294.96 MB` below `512 MB`, `182.96 MB` below `400 MB` headroom target)
- Graceful shutdown (SIGTERM): **`766.6 ms`**

## Phase 20.1 OCR Matrix Memory (HarfBuzz EN/TA/Mixed + Blur + Low-Light)
- Across 7 high-DPI (`2×` device scale) Playwright-rendered receipt OCR tests (`EN`, `90°`, `Blur`, `Low-light`, `Tamil`, `Mixed EN+TA`, `INR ₹`):
  - Start RSS: **`175.87 MB`**
  - End/Peak RSS: **`244.47 MB`** (`+68.60 MB` delta)
  - Budget `< 512 MB`: **PASS** (`267.53 MB` margin)
  - Headroom `< 400 MB`: **PASS** (`155.53 MB` margin)

## `/expenses` Pagination Impact (Preserved from Phase 20)
- `10,000` rows: **`+175.8 MB` → `0.0 MB` RSS delta** (`37.3 MB` HTML → **`135.5 KB`** PG 18).
