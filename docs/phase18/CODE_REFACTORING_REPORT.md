# Code Refactoring Report — Finvora 2.0 (Phase 18.8)

**Issue Status:** **`P17-09` (PARTIALLY RESOLVED — modularized snapshot layer, error logging & DOM print handler; core route/AI monoliths preserved intact for zero regression risk)**

## Modular Extractions Completed in Phase 18
1. **New module `app/ai/request_snapshot.py`:** Cleanly centralized per-user, request-scoped batch loading and column-safe row detachment across 8 AI/insights modules (`financial_health`, `savings_intelligence`, `debt_intelligence`, `spending_analysis`, `anomaly_engine`, `forecast_service`, `alerts_engine`, `insights_service`).
2. **New helper `_try_orientation_recovery()` in `app/receipts/ocr_engine.py`:** Extracted orthogonal rotation detection cleanly out of `run_ocr_on_pages()`.
3. **Eliminated inline event handlers:** Moved `window.print()` handlers from `calendar.html` and `emi_calculator.html` into a single delegated listener in `app/static/js/app.js`.
4. **Improved error observability:** Replaced silent `except Exception: db.session.rollback()` in `app/routes/astra_insights.py` with `current_app.logger.exception(...)` (no financial data leaked).

## Deferred Monolith Decompositions (Documented Safely)
- `app/routes/core.py:register_core_routes()` (`1,533` LOC)
- `app/ai/intent_router.py:classify_intent()` (`805` LOC)
- `app/routes/astra.py:chat_stream()` (`765` LOC)

*Rationale:* Splitting these three high-surface closures without dedicated characterization tests for every branch carries unnecessary regression risk for a hardening phase. Recommend targeted blueprint/module splits one at a time in Phase 19.
