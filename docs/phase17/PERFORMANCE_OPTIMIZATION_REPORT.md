# Performance Optimization Report — Finvora 2.0 (Phase 17.10)

## Measured Runtime Metrics (2026-12-31, Local Dev Environment)
- **App factory cold startup (`create_app()`):** **`1,261.8 ms`** (includes Python/SQLAlchemy/blueprint imports)
- **Fastest routes (Flask test client, isolated SQLite):** `/healthz` `1.3 ms` (`1` q), `/offline` `2.0 ms` (`0` q), `/settings` `8.1 ms` (`0` q), `/dashboard` `12.5 ms` (`12` q)
- **Heaviest routes:**
  - `/astra/insights`: **`162.8 ms`**, **`228` cold / `217` warm SQL queries**, `114 KB` HTML — **P1 Neon latency risk!**
  - `/receipts`: `119.2 ms`, `4` queries (Tesseract version/status probe on render — cacheable for 60s)
  - `/expenses`: `33.2 ms`, `1` query, **`187 KB` HTML** (full list rendered server-side without pagination; fine for hundreds, heavy for thousands of rows)
  - `/readyz`: `95.6 ms`, `2` queries (checks Alembic + DB connectivity)
- **Total gzipped core shell (CSS+JS on `/dashboard`):** `~39.6 KB` (`style.css` `9.9` + `aurora.css` `8.6` + `app.js` `4.5` + `aurora.js` `3.4` + `living_orb.js` `7.7` + `intro.js` `5.5`).

## Runtime Efficiency Verified
- Living Orb pauses `requestAnimationFrame` via `IntersectionObserver` and `document.hidden`, throttles particles on low-memory/low-CPU devices, and renders statically under `prefers-reduced-motion: reduce`.
- Opening intro auto-skips on returning sessions (`~550ms` light transition), reduced motion, and WebDriver environments.
- Zero unnecessary polling intervals; theme/privacy/detail sheet listeners use delegated single registration.

## Lighthouse Targets (Honest Status)
Lighthouse CLI was **not installed/executed** in this environment; targets below remain **`NOT TESTED`** until run online behind Gunicorn + gzip/br reverse proxy:
- Lighthouse Performance (`90+`), Accessibility (`95+`), Best Practices (`95+`), LCP (`<2.5s`), CLS (`<0.1`), INP (`<200ms`).

## Priority Optimizations Recommended (Phase 18)
1. **P1:** Request-scoped financial snapshot loader in `app/ai/` to drop `/astra/insights` from `217` queries to `<=15` queries.
2. **P2:** Add server-side pagination on `/expenses` and `/income` for accounts with `>500` records.
3. **P2:** Cache `get_ocr_status()` result for `60s` to drop `/receipts` TTFB from `~119 ms` to `~15 ms`.
4. **P3:** Enable `gunicorn` / reverse-proxy gzip or Brotli compression and immutable cache headers for static assets in production.
