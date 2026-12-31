# Phase 15 Deployment Checklist

**Branch:** `phase-14-production-fixes`  
**Current Decision:** **NOT READY FOR DEPLOYMENT** *(complete the unchecked gates below first)*

---

## Completed & Verified

- [x] Branch `phase-14-production-fixes` verified cleanly; no production DB touched
- [x] `requirements-ocr.txt` installed and verified with local Tesseract 5 (`eng`, `tam`, `osd`)
- [x] All 14 runnable Python test suites passing (**2,629 passed, 0 failed, 1 skipped**)
- [x] Real OCR end-to-end verified (`phase11_test.py` 117/117 + synthetic E2E receipt `615.50`)
- [x] Upload limits, CSV/PDF bank imports, Excel formula neutralization, and SW safety verified (`phase12_13_test.py` 58/58)
- [x] Chromium & Firefox bug verification passing (registration retry, consecutive downloads, Insights 200, long emails, `1024px` header, Calendar ARIA, guest restrictions, reset confirmation, offline Finvora AI)
- [x] Visual screenshots inspected in light & dark modes (`docs/qa/phase15/`)
- [x] Visual/branding/a11y regressions caught and fixed (`[object Object]`, `"Cloud Expense Tracker"`, `"ASTRA"` chat badge, truncated KPIs, sticky sidebar scroll, pill wrap, `scrollable-region-focusable`)
- [x] Full E2E customer journey verified (register → login → income → expense → budget → savings → debt → EMI → OCR receipt → CSV preview → analytics → Finvora AI → CSV download → logout/login persistence → offline/online reconnect)

## Blocking / Remaining Pre-Deploy Gates

- [ ] **WebKit verification:** Run `sudo .venv/bin/playwright install-deps webkit` (or execute in CI) and verify WebKit CSV/XLSX/PDF downloads and layout.
- [ ] **Docker image build:** Install/use Docker to run `docker build -t finvora:release .` and verify OCR tests pass inside the container image.
- [ ] **PostgreSQL staging migration:** Run `tests/phase6_postgres_test.py` and `flask --app wsgi:app db upgrade head` against an isolated Neon PostgreSQL staging branch.
- [ ] **Fix remaining minor UI/a11y items:**
  - Eliminate the `2px` horizontal overflow at `320x640` (`scrollWidth: 322`).
  - Fix Firefox cold-load `sw.js` SVG icon interception warning (2 console errors on `/login`).
  - Clear remaining 11 `color-contrast` nodes (`savings` dark, `calendar` light, `receipts` light) and `label-content-name-mismatch` on `#notificationBellBtn` / `#insightsAlertsBell`.
- [ ] **Approval gate:** Review diff, commit to `phase-14-production-fixes`, open PR, and obtain explicit approval before merging/pushing/deploying to Render.

## Post-Deploy Verification (After Approval)

```bash
curl -fsS https://finvora-yao6.onrender.com/healthz
curl -fsS https://finvora-yao6.onrender.com/readyz
```

## Rollback Plan

1. Roll back Render deployment to commit `49b701b` if any runtime regression occurs.
2. No new Alembic schema migration was added in Phases 14–15 (head remains `0010_guest_demo_mode`), so no database downgrade is needed.
