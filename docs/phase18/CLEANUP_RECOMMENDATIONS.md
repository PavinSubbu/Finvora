# Cleanup Recommendations — Finvora 2.0 (Phase 18.9)

**No files, migrations, backups, or QA recordings were deleted automatically.**

| Exact Path / Item | Classification | Est. Savings | Action Recommended |
| --- | --- | ---: | --- |
| `app/templates/coming_soon.html` | **CONFIRMED UNUSED** | ~0.6 KB | Safe manual removal |
| `app/static/images/` | **CONFIRMED UNUSED** (empty dir) | 0 B | Safe `rmdir` |
| `app/utils/database.py:_migrate_initial_sample_expenses()` | **CONFIRMED UNUSED** (missing `user_id`) | ~1.8 KB | Safe removal |
| `docs/qa/` (`6` exact SHA-256 duplicate PNG pairs) | **DUPLICATE / GENERATED ARTIFACT** | ~3.0 MB | Deduplicate older copies manually |
| `psutil 7.2.2` in `.venv` | **POSSIBLY UNUSED** (0 imports) | ~1 MB | Optional `pip uninstall psutil` |
| `app/ai/`, `app/services/`, `app/routes/` unused imports | ~65 genuine non-reexport candidates | Minor | Prune incrementally via `ruff --select F401` |
| `16` duplicate local Python re-imports | Low-risk cleanup | Minor | Remove redundant function-scope imports |
| `scripts/{start,stop,local_status}.sh` | Dev `/tmp/opencode` state dir | 0 B | Rename default to user-private dir |
| Git-tracked `docs/qa/phase15*`, `phase16/` | Historical PNGs (~16 MB) | ~16 MB clone | Keep history intact; avoid tracking future media |

## Completed Safe Cleanups in Phase 18
- Removed all `2` inline `onclick=` handlers (`calendar.html`, `emi_calculator.html`) via delegated listener in `app/static/js/app.js`.
- Replaced silent `except Exception: db.session.rollback()` in `app/routes/astra_insights.py` with `current_app.logger.exception(...)` (no sensitive data logged).
- Added self-hosted vendor license attribution file `app/static/vendor/LICENSES.md`.
