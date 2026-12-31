# Cleanup Recommendations — Finvora 2.0 (Phase 17.3 & 17.21)

**No files were deleted automatically.** Below are safe, evidence-backed recommendations for manual review.

| Exact Path / Item | Current Purpose | Reason / Evidence | Potential Impact | Suggested Action | Est. Savings | Risk |
| --- | --- | --- | --- | --- | ---: | --- |
| `app/templates/coming_soon.html` | Legacy placeholder | Zero references in `app/`, `config/`, `scripts/`, `tests/` | None | Delete after confirmation | ~0.6 KB | Low |
| `app/static/images/` | Empty directory | Contains 0 files, 0 references | None | `rmdir app/static/images` | 0 B | Low |
| `app/utils/database.py:_migrate_initial_sample_expenses()` | Legacy Phase 3 helper | Never called; omits `NOT NULL user_id` | None | Remove function | ~1.8 KB | Low |
| `docs/qa/` duplicate PNGs (6 pairs) | Historical QA screenshots | Exact SHA-256 duplicates across `phase15`/`15_1` & `phase16`/`16_1` | Lose copy under older folder | Keep canonical copy in newer folder | ~3.0 MB | Low |
| `psutil` in `.venv` | Unused installed package | Zero imports in repo; not in `requirements.txt` | None | `pip uninstall psutil` | ~1 MB | Low |
| `app/ai/`, `app/services/`, `app/routes/` unused imports | ~65 unused imports | Detected via AST scan | None if re-exports excluded | Prune with `ruff --select F401` + test pass | Minor | Low |
| `scripts/{start,stop,local_status}.sh` | Local lifecycle scripts | Default `ASTRA_STATE_DIR=/tmp/opencode` | Dev-only scripts | Change default to user-private dir | 0 B | Low |
| `pymupdf 2.3` dependency tree | PDF text/rendering | Pulls `onnxruntime`, `pymupdf_layout`, `pymupdf4llm`, `networkx` (`AGPL-3.0`) | High refactor effort if replaced | Evaluate lighter PDF lib in Phase 18 if needed | ~150+ MB venv/image | Medium |
| Git-tracked `docs/qa/phase15*`, `phase16/` | Historical PNG evidence | Adds ~16 MB to Git repo | Rewriting history is destructive | Keep history intact; avoid tracking future media | ~16 MB clone | High (if rewriting history) |
