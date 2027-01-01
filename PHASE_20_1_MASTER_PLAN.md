# FINVORA 2.0 — PHASE 20.1 MASTER PLAN
## Final Stabilization and Beta Release Preparation

**Authorized Directory:** `/home/pavin/AstraFinance-AI`
**Branch:** `feature/finvora-2-premium-redesign`
**Previous Checkpoints:** `bf32c9e` (Phase 19) → Phase 20 checkpoint
**Legacy Repo (DO NOT MODIFY):** `/home/pavin/CloudExpenseTracker/app.py`
**Mode:** Autonomous local stabilization & beta preparation (**no push, merge, deploy, or production DB writes**)

## Tasks
| Task | Focus | Target |
| ---: | --- | --- |
| 1 | Safe Phase 20 checkpoint | Commit reviewed Phase 20 code, assets, tests & docs; exclude secrets/DBs/raw dumps/screenshots. |
| 2 | Resolve all regression failures | Investigate & fix `phase8_test.py`, `phase10d_test.py`, `phase10e_test.py` date-boundary issues + add dedicated date-boundary regression coverage + investigate skipped test. |
| 3 | Docker production verification | Check Docker/daemon/rootless availability; prepare reproducible `scripts/verify_docker_p20_1.sh` if blocked. |
| 4 | PDF dependency & licensing | Verify PyMuPDF license; audit all PDF workflows; prototype `pypdf`/`pypdfium2` compatibility if installable or document verified options. |
| 5 | Tamil & English OCR reliability | Fix mixed EN+TA synthetic shaping/font issue; measure OCR confidence, merchant, date, amount, time, memory separately. |
| 6 | Complete Finvora branding | Replace `"Saved that to your ASTRA memory"` + audit remaining user-facing legacy references across templates/JS/emails/exports. |
| 7 | Official Lighthouse audit | Check Node/Chrome/Lighthouse; run 3× medians per page if available/installable locally without risking prod/network policy. |
| 8 | Final mobile & PWA validation | Verify 320–1920px, 8 themes, portrait/landscape, Chromium/WebKit (Firefox where permitted), SW privacy & logout safety. |
| 9 | AI & financial accuracy | Verify Ollama/rules fallback, EN/TA/Tanglish, calculation determinism, isolation, timeouts. |
| 10 | Full regression & release audit | Run ALL suites to completion (zero early-exit hides!), compare against Phase 19/20. |
| 11 | Beta release preparation | Render checklist, env vars (no secrets), DB migration/backup/rollback, beta guide, release notes. |
| 12 | Final documentation | Root reports + all `16` `docs/phase20_1/*.md` reports + comparison table + 5 verdicts. |
