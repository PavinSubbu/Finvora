# Phase 14 Production Readiness Assessment

**Branch:** `phase-14-production-fixes`  
**Deployment Status:** Not pushed or deployed (awaiting explicit approval and remaining external checks)

---

## Summary Checklist

| Area | Status | Notes |
| --- | --- | --- |
| Insights HTTP 500 (`Decimal`/`float` bug) | Ready | Fixed in `app/ai/anomaly_engine.py`; unit & API tested. |
| Auth submit button stuck on validation failure | Ready (pending live browser E2E) | Fixed in `app/static/js/app.js`; syntax & static verified. |
| Report Center consecutive downloads & WebKit CSV | Ready (pending WebKit E2E) | `fetch` + typed `Blob` + delayed revoke + `nosniff`; 21/21 server downloads verified. |
| Legacy DB migration (`manage_owner.py` pre-`0010`) | Ready | Schema-introspected SQL verified at `0001` → backfill → `head`. |
| Alembic head revision | `0010_guest_demo_mode` | All migration tests derive head dynamically. |
| Branding, terminology & Indian INR formatting | Ready | `format_money`, `reports.js`, templates, and Tamil AI strings updated. |
| Dark mode & WCAG 2.2 AA static fixes | Ready (pending live axe-core) | CSS tokens, ARIA rows, labels, nested buttons, and contrast updated. |
| Finvora AI offline rules & Guest Demo limits | Ready | Cash flow, category breakdown, upcoming payments, upload disables, reset confirm added. |
| PWA / Service Worker cache safety | Ready | Bumped to `finvora-public-shell-v3`; all private routes excluded. |
| Security (CSRF, auth, headers, no secrets leaked) | Ready | Preserved unchanged; no secrets added or modified. |

## Remaining Limitations & Pre-Deploy Gates

1. **Playwright & axe-core verification not executed locally:** Chromium, WebKit, Playwright, and `axe-core` are not installed in this environment. Run full visual/viewport checks (`320px–1920px`), WebKit CSV download verification, and axe-core light/dark scans against a local or staging server prior to production promotion.
2. **OCR dependencies not installed in local `.venv`:** `tests/phase11_test.py` and `tests/phase12_13_test.py` require `requirements-ocr.txt` (`pytesseract`, `opencv-python-headless`, `pymupdf`, plus system Tesseract). Verify them in the Docker image build (`docker build -t finvora:release .`).
3. **Live Neon PostgreSQL staging check:** Execute `tests/phase6_postgres_test.py` and `flask --app wsgi:app db upgrade head` against an isolated Neon staging branch before applying to production.
4. **Render ephemeral disk:** Keep `RECEIPT_PERSIST_FILES=false` on Render free tier (OCR runs in memory without retaining uploaded files on disk).

## Database Migration Requirements

No new Alembic revision was required for Phase 14; schema head remains **`0010_guest_demo_mode`**.

- Existing databases at `0009_phase12_final`: run `flask --app wsgi:app db upgrade head`.
- Legacy pre-`0002` databases with unowned expenses:
  1. Take a database snapshot/backup.
  2. `flask --app wsgi:app db upgrade 0001_multiuser_foundation`
  3. `python scripts/manage_owner.py setup --assign-legacy --confirm-owner-email <owner-email>`
  4. `flask --app wsgi:app db upgrade head`

## Deployment Instructions (When Approved)

1. Push branch `phase-14-production-fixes` and open/merge a PR to `main`.
2. Build and verify the Docker image (`docker build -t finvora:release .`) and confirm OCR tests pass inside it.
3. Run Playwright + axe-core + Neon staging checks.
4. Trigger manual Render deploy (keep `autoDeploy: false`).
5. Verify live health checks:
   ```bash
   curl -fsS https://finvora-yao6.onrender.com/healthz
   curl -fsS https://finvora-yao6.onrender.com/readyz
   ```

## Rollback Instructions

1. **Application rollback:** In Render Dashboard, roll back to the previous successful deployment (commit `49b701b`).
2. **Service worker cache:** Bumping `SHELL_CACHE` on rollback (or unregistering old SW) forces browsers to fetch rolled-back CSS/JS.
3. **Database rollback:** No Phase 14 schema migration was introduced, so no DB downgrade is needed. If rolling back `0010_guest_demo_mode` separately, run `flask --app wsgi:app db downgrade 0009_phase12_final` (note: drops guest demo columns).
