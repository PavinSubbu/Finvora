# Dependency & License Review — Finvora 2.0 (Phase 18.7)

**Issue Status:** **`P17-08` (REQUIRES MANUAL REVIEW for commercial/legal distribution)**

## Verified Installed Package Metadata (`importlib.metadata`)
| Package | Version | Reported License | Direct Dependencies |
| --- | --- | --- | ---: |
| **`pymupdf`** | `2.3` | **`Dual Licensed - GNU AFFERO GPL 3.0 or Artifex Commercial License`** | 9 (`pymupdf_layout`, `pymupdf4llm`, `onnxruntime`, etc.) |
| `psycopg` | `3.3.10` | `LGPL-3.0-only` | 27 |
| `opencv-python-headless` | `5.1.0.95` | `Apache 2.0` | 2 |
| `pytesseract` | `0.3.13` | `Apache License 2.0` | 2 |
| `onnxruntime` | `1.32.0` | `MIT License` | 6 |
| `pillow` | `13.0.0` | `MIT-CMU` | 26 |
| `SQLAlchemy` | `2.1.10` | `MIT` | 33 |
| `Flask` | `3.1.3` | `BSD-3-Clause` | 9 |
| `networkx` | `3.7` | `BSD-3-Clause` | 39 |
| `numpy` | `2.6.0` | `BSD-3-Clause AND 0BSD AND MIT AND CC0-1.0` | 0 |
| `reportlab` | `5.2.0` | `BSD` | 7 |
| `psutil` | `7.2.2` | `BSD-3-Clause` | 38 *(not imported anywhere in repo; dev leftover)* |

## PyMuPDF Usage & Alternatives Evaluation
- **Where used:** Digital PDF text extraction and PDF-to-image rendering in `app/receipts/preprocessing.py` and `app/statements/pdf_parser.py` (with graceful `PYMUPDF_AVAILABLE=False` fallback).
- **Alternatives comparison (not switched automatically to preserve verified OCR/statement accuracy):**
  - `pypdf` (BSD-3-Clause): Lighter text extraction, **cannot** render scanned PDF pages to images without `poppler`/`pdf2image`.
  - `pdfplumber` (MIT): Great table extraction for digital statements, still needs `pdfium`/`poppler` for rasterization.
- **Compliance note:** This audit reports factual upstream package metadata only; consult legal counsel if distributing closed-source/commercial SaaS built on `AGPL-3.0` PyMuPDF.
- **Recommendation:** Keep `pymupdf` in `requirements-ocr.txt` (optional extra) until commercial distribution requires a commercial Artifex license or migration to `pypdf`/`pdfium`. Uninstall unused `psutil` from local dev venv at discretion.
