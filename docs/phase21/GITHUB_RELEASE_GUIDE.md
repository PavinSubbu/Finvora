# GitHub Release Guide — Phase 21.6

> **Do NOT push or merge until you have reviewed all changes and approved release.**

## Current Repository State
- **Remote:** `origin` → `https://github.com/PavinSubbu/Finvora.git`
- **Current branch:** `feature/finvora-2-premium-redesign` (ahead of `origin/main` `49b701b`)
- **Checkpoints:** `bf32c9e` (Phase 19) → `14b8af0` (Phase 20) → `3c1e822` (Phase 20.1) → Phase 21 working tree
- **Auto-deploy safety:** `render.yaml` explicitly sets **`autoDeploy: false`**. Pushing this branch or merging to `main` will **not** auto-deploy via Blueprint *(verify in the Render Dashboard that manual-deploy mode is also active if the service was originally created outside Blueprint)*.

## Recommended Release Commit & PR
- **Commit title:** `release(beta): Finvora 2.0 Phase 21 — pypdfium2 migration, accurate healthz label & beta release prep`
- **PR title:** `Finvora 2.0 Controlled Beta Release (Phases 16–21)`
- **PR summary:**
  - Aurora redesign + Living Orb + 8 themes + mobile-first UX
  - `/expenses` server-side pagination (`23 ms` at `10k` PG rows, `-99.64%` HTML)
  - Guest Demo CLS fixed (`0.395 → 0.0004`)
  - Official Lighthouse `13.9.1`: `Perf 98–100`, `A11y 97–100`, `BP 96`, `Public SEO 92` (static gzip + `/robots.txt`)
  - Full `pymupdf` (`AGPL-3.0`) → `pypdfium2` (`BSD-3-Clause/Apache-2.0`) migration (`-14.7%` latency, `-45.4%` RSS)
  - PWA PNG/maskable/Apple icons + SW `finvora-public-shell-v8` (zero private routes cached)
  - Verified PostgreSQL 18, live Ollama `qwen3:4b`, Docker (`348.50 MB` peak vs `512 MB`), and `3,060+` tests

## Exact Approved Git Commands (Run Only After Final Approval)
```bash
cd /home/pavin/AstraFinance-AI
git status
# Stage reviewed Phase 21 files only (never git add . blindly)
git add render.yaml requirements-ocr.txt app/receipts/preprocessing.py app/receipts/ocr_engine.py app/statements/parser.py tests/phase11_test.py scripts/finvora_docker_final_test.sh scripts/verify_docker_p20_1.sh PHASE_21_MASTER_PLAN.md PHASE_21_PROGRESS.md PHASE_21_FINAL_REPORT.md FINAL_RELEASE_AUDIT.md TEST_REPORT.md docs/phase21/*.md
git commit -m "release(beta): Finvora 2.0 Phase 21 — pypdfium2 migration, accurate healthz label & beta release prep"
git push -u origin feature/finvora-2-premium-redesign
# Open PR on GitHub: feature/finvora-2-premium-redesign -> main
```
## Rollback Checkpoint
- Pre-Phase-21 commit: `3c1e822` (Phase 20.1) · Pre-redesign `main`: `49b701b` · Docker image: `finvora:phase20_1-test` (`572b55b3faf5`).
