# Consolidated Code Quality Report — Finvora 2.0 (Phase 17.4)

**Overall Assessment:** **Healthy and maintainable core architecture with targeted tech-debt hotspots.**

## Strengths
- Clean acyclic layered architecture (`config/` → `app/extensions.py` → `app/models/` → `app/services/`, `app/ai/`, `app/receipts/`, `app/statements/` → `app/routes/`).
- Zero syntax errors, zero mutable defaults, zero bare `except:`, zero `TODO`/`FIXME` debt, zero circular import crashes, zero JS syntax errors (`node --check`), zero broken template inheritance or static refs, zero duplicate HTML IDs.
- All `10` non-`@login_required` routes are intentionally public endpoints.
- Consistent `Decimal` arithmetic across financial core.

## Actionable Tech Debt (Non-Blocking)
1. **P1 Performance:** `/astra/insights` triggers `217–230` sequential SQL queries per load (request-scoped memoization / monthly aggregate prefetch needed before Neon production).
2. **P2 Complexity:** Decompose `register_core_routes()` (`1,533` lines), `classify_intent()` (`805` lines), and `chat_stream()` (`765` lines) gradually in Phase 18.
3. **P2 Linting Tooling:** Add `ruff` as an optional dev tool to enforce unused-import (`F401`), duplicate-import, and security checks automatically.
4. **P3 Dead Code & Cleanup:** Remove confirmed unused `app/templates/coming_soon.html`, empty `app/static/images/`, dead `_migrate_initial_sample_expenses()`, and prune `~65` unused imports.
5. **P3 Script Portability:** `scripts/local_status.sh`, `start_local.sh`, `stop_local.sh` default `ASTRA_STATE_DIR` to `/tmp/opencode` (works locally, better renamed to `/tmp/finvora-local`).
