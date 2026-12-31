# Unused Files & Dead Code Report — Finvora 2.0 (Phase 17.3)

**Policy:** No files were automatically deleted. Every candidate was cross-checked against Python imports, blueprints, Jinja `extends`/`include`, dynamic references, `sw.js`, `manifest.webmanifest`, migrations, and tests.

## File & Directory Findings
| Path | Classification | Evidence & Recommendation |
| --- | --- | --- |
| `app/templates/coming_soon.html` (`19` lines) | **CONFIRMED UNUSED** | Zero references across `app/`, `config/`, `scripts/`, and `tests/`. Safe candidate for removal after manual confirmation. |
| `app/static/images/` (empty dir) | **CONFIRMED UNUSED** | Empty directory with zero files and zero references. |
| `docs/screenshots/.gitkeep` (`0` bytes) | **LEGACY BUT REQUIRED** | Intentional Git placeholder keeping `docs/screenshots/` tracked. |
| `app/utils/database.py:_migrate_initial_sample_expenses()` (lines 95–146) | **CONFIRMED UNUSED** | Uncalled legacy Phase 3 helper; does not set `user_id` (would violate `NOT NULL` owner constraint if called). Recommend removing in next cleanup pass. |
| `app/utils/database.py` (`BASE_DIR`, `Budget`) | **FIXED** | Confirmed unused imports removed safely in Phase 17.21. |
| `psutil` (`7.2.2` in `.venv`) | **POSSIBLY UNUSED** | Zero imports across `app/`, `config/`, `scripts/`, `tests/`. Likely leftover dev benchmark package; not listed in `requirements.txt`. |
| `app/static/icons/icon-maskable.svg` | **LEGACY BUT REQUIRED (UPDATED)** | Was still Phase 15 blue/emerald icon; updated to Finvora 2.0 Aurora `F` monogram in Phase 17.21. |

## Verification Cleanliness
- **Unreferenced Python modules in `app/`:** **`0`**
- **Broken template `extends`/`include`:** **`0`**
- **Broken static asset references:** **`0`**
- **Unreferenced static files in `app/static/`:** **`0`**
- **Duplicate HTML element IDs:** **`0`**

## Static Unused Import Summary (`95` candidates detected by AST)
Primarily concentrated in `app/ai/*` (`~40`), `app/models/*` (re-exported constants `~21`), `app/services/portfolio.py` (`7`), `app/services/reporting.py` (`6`), `app/routes/core.py` (`7`), `app/routes/phase9.py` (`4`), and `scripts/dev_seed.py` (`1`). Note: `app/models/*` imports are intentional schema/namespace references; the remainder can be pruned incrementally with `ruff --select F401` after verifying tests.
