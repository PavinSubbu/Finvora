# Duplicate Code & Assets Report — Finvora 2.0 (Phase 17.3)

## 1. Exact Content-Hash Duplicate Files (`6` groups — all in `docs/qa/`)
Zero duplicate first-party source code, template, CSS, JS, SVG, or font files exist! All 6 exact SHA-256 duplicate groups are historical QA screenshots copied between `docs/qa/phase15/` / `phase15_1/` and `phase16/` / `phase16_1/`:

| Duplicate Group | Classification |
| --- | --- |
| `docs/qa/phase15/chromium_calendar_390x844_light.png` == `docs/qa/phase15_1/after_calendar_390x844_light.png` | **DUPLICATE / GENERATED ARTIFACT** |
| `docs/qa/phase15/chromium_dashboard_1440_dark_overspent.png` == `docs/qa/phase15_1/after_dashboard_1440_dark_overspent.png` | **DUPLICATE / GENERATED ARTIFACT** |
| `docs/qa/phase15/chromium_dashboard_1440x900_light.png` == `docs/qa/phase15_1/after_dashboard_1440x900_light.png` | **DUPLICATE / GENERATED ARTIFACT** |
| `docs/qa/phase15/chromium_dashboard_320x640_light.png` == `docs/qa/phase15_1/after_dashboard_320x640_light.png` | **DUPLICATE / GENERATED ARTIFACT** |
| `docs/qa/phase15/chromium_receipts_1440x900_light.png` == `docs/qa/phase15_1/after_receipts_1440x900_light.png` | **DUPLICATE / GENERATED ARTIFACT** |
| `docs/qa/phase16/login_1440_aurora_light.png` == `docs/qa/phase16_1/login_1440.png` | **DUPLICATE / GENERATED ARTIFACT** |

## 2. Duplicate Imports (`16` local re-imports)
Most are function-scoped lazy imports inside functions where the symbol is already imported at module scope:
- `app/ai/alerts_engine.py`: `DebtPayment` (243), `debt_metrics` (568)
- `app/ai/anomaly_engine.py`: `calendar` (362), `AIAlert` (477)
- `app/routes/astra.py`: `hashlib` (599)
- `app/routes/core.py`: `load_receipt_config` (613), `delete_guest_user` (834), `is_mail_configured` (849), `queue_orb_event` (1579)
- `app/routes/phase9.py`: `queue_orb_event` (514, 829)
- `app/utils/database.py`: `Expense` (172)
- `app/utils/security.py`: `db` (145, 217, 246), `request` (255)

## 3. Code / Asset Duplication Patterns
- `app/static/css/style.css` (`50.1 KB`, `41` `!important`) and `app/static/css/aurora.css` (`42.0 KB`, `15` `!important`) intentionally layer Finvora 2.0 Aurora tokens over the Phase 1–15.1 baseline; only `1` repeated selector block (`>2` occurrences) detected in `style.css`.
- `app/routes/core.py` (`1,826` lines), `app/routes/phase9.py` (`2,463` lines), and `app/routes/astra.py` (`3,274` lines) repeat standard ownership-scoped query/flash/redirect patterns that could be gradually consolidated into service helpers in Phase 18.
