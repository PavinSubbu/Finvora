# Dependency Audit — Finvora 2.0 (Phase 17.9)

**Date:** 2026-12-31  
**Python:** `3.14.4` (`.venv`) | **pip:** `25.1.1` | **`pip check`:** `No broken requirements found.`  
**Runtime Python Dependencies Added in Finvora 2.0:** `0`

## 1. Core Dependencies (`requirements.txt`)
| Package | Pinned Version | Role | Status |
| --- | --- | --- | --- |
| `Flask` | `3.1.3` | Web framework | Used & compatible |
| `Flask-SQLAlchemy` | `3.1.1` | ORM integration | Used & compatible |
| `Flask-Login` | `0.6.3` | Session auth | Used & compatible |
| `Flask-Migrate` | `4.1.0` | Alembic CLI integration | Used & compatible |
| `Flask-WTF` | `1.3.0` | CSRF protection | Used & compatible |
| `WTForms` | `3.3.2` | Form dependency | Used & compatible |
| `SQLAlchemy` | `2.1.10` | Database engine & ORM | Used & compatible |
| `alembic` | `1.20.1` | Schema migrations | Used & compatible |
| `psycopg[binary]` | `3.3.10` | PostgreSQL/Neon driver | Used & compatible |
| `python-dotenv` | `1.2.4` | `.env` loader | Used & compatible |
| `gunicorn` | `27.0.1` | Production WSGI server | Used & compatible |
| `reportlab` | `5.2.0` | PDF report generator | Used & compatible |

## 2. Optional OCR / PDF Dependencies (`requirements-ocr.txt`)
| Package | Pinned Version | Role | Notes |
| --- | --- | --- | --- |
| `pytesseract` | `0.3.13` | Local Tesseract wrapper | Verified with bundled Tesseract `5.5.0` |
| `pillow` | `13.0.0` | Image decoding & processing | Verified |
| `opencv-python-headless` | `5.1.0.95` | Preprocessing & deskewing | Verified (`opencv_available: true`) |
| `pymupdf` | `2.3` | Digital PDF & rendering | **Heavy transitive tree** — pulls in `pymupdf_layout`, `pymupdf4llm`, `onnxruntime 1.32.0`, `networkx 3.7`, `protobuf 7.37.1`, `flatbuffers`, `PyYAML`, `tabulate` (contributes significantly to `.venv` 783 MB footprint). None of those transitive packages are imported directly by Finvora. |

## 3. Extra Dev/Installed Packages in `.venv`
- `playwright 1.66.1` (browser QA — dev only, not in `requirements.txt` ✅)
- `psutil 7.2.2` (not imported anywhere in `app/`, `config/`, `scripts/`, or `tests/` — dev/benchmark leftover)

## 4. External CDN & Frontend Dependencies
- `cdn.jsdelivr.net` — Bootstrap 5 CSS/JS, Bootstrap Icons, Chart.js (used in `base.html`, `analytics.html`, `astra_insights.html`, `dashboard.html`, `emi_calculator.html`, `reports.html`)
- `fonts.googleapis.com` / `fonts.gstatic.com` — `Plus Jakarta Sans`, `Inter`, `Manrope` (graceful system font fallbacks exist)
- Note: `/offline` has **zero** external CDN dependencies.
- Phase 17 Accessibility QA eliminated CDN dependency for `axe-core` by installing pinned `axe-core@4.10.2` locally in scratch storage.

## 5. Findings & Constraints
- No duplicate dependencies or resolution conflicts (`pip check` clean).
- Python version discrepancy (minor note): local dev uses **Python `3.14.4`** (`.python-version`), while `Dockerfile` uses **`python:3.12-slim`**. All code compiles and runs cleanly; CI/container testing on `python:3.12-slim` remains required before release.
- **License compatibility:** All core and OCR dependencies use permissive/standard open-source licenses (`BSD`, `MIT`, `Apache-2.0`), except **`pymupdf` (`AGPL-3.0`)** — worth flagging for legal/commercial compliance review if distributing modified binaries or running proprietary SaaS!
