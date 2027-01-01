# Consolidated Issue Tracker — Finvora 2.0 (Updated Phase 19)

Classifications: `RESOLVED` · `PARTIALLY RESOLVED` · `BLOCKED` · `REQUIRES MANUAL REVIEW` · `OPEN`

| ID | Sev | Location | Description | Phase 19 Status | Evidence |
| --- | --- | --- | --- | --- | --- |
| P17-01 | **P1** | `app/routes/astra_insights.py` & `app/ai/*` | `/astra/insights` ran `228` cold / `217` warm SQL queries | **RESOLVED** | SQLite `12q` warm; **Neon Staging PG `18.7`: `24q` warm `O(1)` at `0/100/1k/10k` rows** |
| P17-02 | **P1** | External Host Gates | WebKit, Docker, PostgreSQL, Neon staging, live Ollama, physical devices | **PARTIALLY RESOLVED** | **WebKit `27.2`, Neon Staging, & Live Ollama `qwen3:4b` VERIFIED!** Still blocked: Docker (`docker` group), local PG role `pavin`, physical devices |
| P17-03 | **P2** | `app/static/icons/icon-maskable.svg` | Legacy Phase 15 maskable icon | **RESOLVED** | Updated to Aurora `F` ribbon in Phase 17 (`200 OK`) |
| P17-04 | **P2** | `app/static/js/analytics.js:137` | `innerHTML` concatenation sink | **RESOLVED** | Safe `createElement` + `textContent` in Phase 17 |
| P17-05 | **P2** | `app/receipts/ocr_engine.py` | 90° rotated receipt failed OCR (`34.1%`) | **RESOLVED** | OSD + bounded `90°/180°/270°` fallback → **`11/11`** matrix (`90°`: **`96.0%`**) |
| P17-06 | **P2** | `app/templates/base.html` (+5 chart templates) | Critical CDN dependency (`cdn.jsdelivr.net`) | **RESOLVED** | Self-hosted MIT Bootstrap/Icons/Chart.js (`718.9 KB`), SW `v7`, verified CDN-blocked |
| P17-07 | **P2** | `app/routes/core.py` | Missing `Content-Security-Policy` header | **RESOLVED** | Enforced per-response nonce CSP (`0` `'unsafe-inline'` in `script-src`, `0` inline `onclick=`) |
| P17-08 | **P2** | `requirements-ocr.txt` | `pymupdf 2.3` `AGPL-3.0`/commercial license & weight | **REQUIRES MANUAL REVIEW** | Confirmed via `importlib.metadata`; documented in `DEPENDENCY_LICENSE_REVIEW.md` |
| P17-09 | **P2** | `core.py`, `intent_router.py`, `astra.py` | Oversized monolith functions | **PARTIALLY RESOLVED** | Extracted `request_snapshot.py` & OCR orientation helper; full splits deferred to Phase 19 |
| P17-10 | **P3** | `app/ai/voice.py:19` | Hardcoded `/tmp/opencode/astra-voice` default | **RESOLVED** | Updated to `tempfile.gettempdir()` in Phase 17 |
| P17-11 | **P3** | `app/utils/database.py:11,172` | Unused imports `BASE_DIR`, `Budget` | **RESOLVED** | Removed in Phase 17 |
| P17-12 | **P3** | `docs/architecture/OVERVIEW.md` | Stale migration range (`0009`) | **RESOLVED** | Updated to `0010_guest_demo_mode` in Phase 17 |
| P17-13 | **P3** | `coming_soon.html`, `app/static/images/` | Unused template & empty directory | **OPEN** | Documented in `CLEANUP_RECOMMENDATIONS.md` (no auto-delete) |
| P17-14 | **P3** | `app/utils/database.py:95` | Dead `_migrate_initial_sample_expenses()` helper | **OPEN** | Documented for manual removal |
| P17-15 | **P3** | `docs/qa/` (6 pairs) | Exact duplicate screenshots (`~3 MB`) | **OPEN** | Documented for optional cleanup |
| P17-16 | **P3** | `app/receipts/preprocessing.py` | False-positive `"overexposed"` warning on crisp PNGs | **OPEN** | Low-risk heuristic tuning |
| P17-17 | **P3** | `app/receipts/ocr_engine.py` | `/receipts` `119.2 ms` uncached Tesseract probe | **RESOLVED** | Added 60s TTL cache (`PYTESSERACT_AVAILABLE` in key) → **`2.6 ms`** (`0.011 ms` warm probe) |
| P17-18 | **P3** | `scripts/*.sh` | Default `ASTRA_STATE_DIR=/tmp/opencode` | **OPEN** | Documented for future cleanup |
| P17-19 | **P3** | Codebase-wide Python | Unused imports, duplicate local imports, silent excepts | **PARTIALLY RESOLVED** | Fixed `astra_insights.py` silent except; rest documented for `ruff` pass |
| P17-20 | **P3** | `Dockerfile` / `.python-version` | Python `3.14.4` local vs `3.12-slim` container | **BLOCKED** | Verify on Docker build once `docker` group is enabled |
| P19-01 | **P2** | `app/routes/astra.py:709` | `_is_builtin_provider()` checked stale `"ai."` prefix, bypassing health cache & recovery metadata on live Ollama | **RESOLVED** | Updated to `startswith(("app.ai.", "ai."))`; `phase10e_ollama_test.py` **`60/60 PASS`** |
| P19-02 | **P2** | `/expenses` | Unpaginated rendering (`4.48s` HTTP at `10,000` rows on Neon staging despite `3` SQL queries) | **OPEN** | Documented in `docs/phase19/DATABASE_BENCHMARKS.md` |
| P19-03 | **P3** | `.demo-banner` | Guest Demo banner shifts `main` by `+37.89px` (`CLS ~0.395`); regular user CLS is `0.0002–0.0137` | **OPEN** | Documented in `docs/phase19/LIGHTHOUSE_REPORT.md` |
| P19-04 | **P2** | `app/static/manifest.webmanifest` | SVG-only PWA icons; recommend adding PNG `180/192/512` (any + maskable) | **OPEN** | Documented in `docs/phase19/PWA_VERIFICATION.md` |
