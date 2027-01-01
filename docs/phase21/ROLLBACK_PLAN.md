# Rollback Plan — Phase 21 Controlled Beta

**Database Schema Compatibility:** Phase 21 introduces **zero Alembic migrations** (head remains `0010_guest_demo_mode`). Application rollback requires **no database downgrade**.

## Local Checkpoints & Rollback Targets
| Target | Reference | Notes |
| --- | --- | --- |
| Phase 20.1 (last committed, pre-PDF swap) | **`3c1e822`** | Contains `pymupdf==2.3`, date-boundary fixes, static gzip, `/robots.txt`, `/healthz` DB label, Finvora AI branding. |
| Phase 20 (pagination, CLS, PWA icons) | **`14b8af0`** | Safe fallback if Phase 20.1 static gzip/robots/branding caused any issue. |
| Phase 19 (pre-Phase 20 baseline) | **`bf32c9e`** | Unpaginated `/expenses`, pre-CLS fix. |
| Current verified Docker image (`pypdfium2`) | **`finvora:phase21-beta`** (`2e8706aad21e`) | Verified `14/0` on Ubuntu host (`204.8 MiB`, peak `340.55 MB`). |
| Previous verified Docker image (`pymupdf`) | **`finvora:phase20_1-test`** (`572b55b3faf5`) | Verified `14/0` on Ubuntu host (`348.50 MB` peak). Keep tagged for rollback. |

## Rollback Procedures

### 1. Local Code Rollback (if Phase 21 changes are reverted before commit)
```bash
git status --short
# Only after confirming no wanted edits remain:
git restore app/receipts/ocr_engine.py app/receipts/preprocessing.py app/statements/parser.py render.yaml requirements-ocr.txt scripts/finvora_docker_final_test.sh scripts/verify_docker_p20_1.sh tests/phase11_test.py
```

### 2. Docker Image Rollback (local host)
```bash
# Re-run verification against preserved Phase 20.1 image
IMAGE=finvora:phase20_1-test ./scripts/finvora_docker_final_test.sh
```

### 3. Render Deployment Rollback (post-deploy issues)
1. Open Render Dashboard → **Finvora Web Service** → **Events / Deploys**.
2. Select the last known healthy deploy and click **Rollback to this deploy** (instant image rollback; no rebuild needed).
3. Verify `GET /healthz` returns HTTP `200` with `"status": "ok"` and accurate database label (`"PostgreSQL (Neon)"` on Neon).
4. Verify `/login` and `/demo` load cleanly with zero error logs.

### 4. Git Branch Rollback (if already pushed)
- Prefer `git revert <commit-sha>` over force-pushing so history stays auditable.
- Because `render.yaml` sets `autoDeploy: false`, verify Render Dashboard manual-deploy state before pushing any revert.

### 5. Database Recovery (only if data corruption is suspected)
- Restore from the pre-deploy Neon branch/point-in-time snapshot taken before launching the beta (do **not** run destructive SQL against the live `public` schema).
- Confirm migration head with `flask db current` (expected: `0010_guest_demo_mode`).
