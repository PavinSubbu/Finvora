# Backend Code Quality Audit — Finvora 2.0 (Phase 17.4)

**Files Audited:** `96` first-party Python files (`app/`, `config/`, `scripts/`, `migrations/versions/`, `wsgi.py`)  
**Tools Executed:** `python -m compileall`, custom AST analyzer, route inspection, manual review  
*(Note: `ruff`, `pyflakes`, `flake8`, `mypy`, `pytest` are not installed in this environment.)*

## Aggregate Metrics
| Check | Count | Assessment |
| --- | ---: | --- |
| Syntax errors (`compileall` + `ast.parse`) | **0** | Clean |
| Mutable default arguments | **0** | Clean |
| Bare `except:` blocks | **0** | Clean |
| `TODO` / `FIXME` / `HACK` / `XXX` markers | **0** | Clean |
| Broad `except Exception` handlers | **54** | Mostly defensive boundary/provider/fallback guards |
| Silent `except ...: pass` blocks | **21** | Primarily cleanup/rollback/AI stream guards; recommend structured `logger.debug` where diagnostic value exists |
| Non-script `print()` calls | **3** | All in `app/ai/alerts_cli.py` (intentional CLI utility) |
| Duplicate imports | **16** | Low-risk cleanup candidates (see `DUPLICATE_CODE_REPORT.md`) |
| Unused import candidates (AST) | **95** | Includes intentional re-exports in `app/models/*`; ~65 genuine cleanup candidates |
| Functions `>=120` lines | **43** | Top complexity hotspots below |
| Potential SQL `text(f"...")` patterns | **3** | Reviewed in `scripts/manage_owner.py` (lines 239, 251, 270) — **safe**: column names come from static allowlist `wanted`/`user_cols`, all values use bound parameters |
| Total Flask routes | **125** | All `10` routes without `@login_required` verified intentionally public (`/healthz`, `/readyz`, `/offline`, `/sw.js`, `/register`, `/login`, `/forgot-password`, `/reset-password/<token>`, `/demo`, `/demo/convert`) |

## Top Complexity / Modularity Hotspots
1. `app/routes/core.py:292 register_core_routes()` — `1,533` lines (nested route definitions inside closure).
2. `app/ai/intent_router.py:396 classify_intent()` — `805` lines (large rule table + branching).
3. `app/routes/astra.py:2300 chat_stream()` — `765` lines (SSE streaming + action orchestration).
4. `scripts/dev_seed.py:37 seed_demo_data()` — `603` lines.
5. `app/services/demo.py:176 seed_guest_demo_data()` — `326` lines.
6. `app/services/portfolio.py:599 build_analytics_data()` — `323` lines.

## Safe Fixes Applied (Phase 17.21)
- Removed confirmed unused imports `BASE_DIR` and `Budget` in `app/utils/database.py`.
- Replaced dev-specific hardcoded default `"/tmp/opencode/astra-voice"` in `app/ai/voice.py:19` with `os.path.join(tempfile.gettempdir(), "finvora-voice")`.
