# PDF Library Migration Report — Phase 21.2

**Status:** **MIGRATED & VERIFIED** (`pymupdf==2.3` removed → **`pypdfium2==5.16.1`** active)  
**Disclaimer:** Technical dependency & license verification only — **not legal clearance or legal advice**.

## Authoritative License Verification (`importlib.metadata` & Wheel `licenses/`)
- **`pypdfium2==5.16.1`** (`REQUIRES: None` — zero Python dependencies!)
- **License metadata:** **`BSD-3-Clause, Apache-2.0, dependency licenses`**
- **Bundled PDFium notices inspected inside wheel (`dist-info/licenses/`):** `Apache-2.0.txt`, `BSD-3-Clause.txt`, `CC-BY-4.0.txt`, `pdfium.txt`, `pdfium-binaries.txt`, `harfbuzz.txt`, `icu.txt`, `freetype.txt`, `zlib.txt`, `libpng.txt`, `libtiff.txt`, `libjpeg_turbo.md`, `v8.txt`, `abseil.txt`, `simdutf.txt`, `lcms.txt`.
- **Removed AGPL packages from `.venv`:** `pymupdf 2.3`, `pymupdf4llm 2.3`, `pymupdf-layout 2.3`.
- **Dependency integrity:** `.venv/bin/pip check` → **`No broken requirements found.`**

## Production Changes
- [`app/receipts/preprocessing.py`](../../app/receipts/preprocessing.py): Replaced `pymupdf` with `pypdfium2` (`PDF_ENGINE = "pypdfium2"`), explicit `textpage`/`bitmap`/`page`/`doc` cleanup, `\r\n` normalization, clean errors for password-protected/corrupted/empty PDFs.
- [`app/statements/parser.py`](../../app/statements/parser.py): Replaced `pymupdf` with `pypdfium2`, explicit resource closing, `\r\n` normalization, clean `StatementParseError` for password-protected/corrupted/empty PDFs.
- [`app/receipts/ocr_engine.py`](../../app/receipts/ocr_engine.py): Reports `"pdf_available": True`, `"pdf_engine": "pypdfium2"`, `"pymupdf_available": False`.
- [`requirements-ocr.txt`](../../requirements-ocr.txt): Replaced `pymupdf==2.3` with `pypdfium2==5.16.1`.
- [`tests/phase11_test.py`](../../tests/phase11_test.py) + Docker scripts updated (`reportlab` + `pypdfium2`).

## Parity & Security Matrix (`12 / 12` PASS)
**Raw Evidence:** `docs/phase21/_pdf_migration_matrix.json`
- Status reports `pdf_engine=pypdfium2`, `pymupdf_available=False` — **PASS**
- Multi-page digital PDF receipt (`2` pages, `₹590.00`, `96.0%` conf) — **PASS**
- Scanned image-only PDF receipt (`220 DPI` PDFium + Tesseract, `₹345.00`, `96.0%` conf) — **PASS**
- Multi-page PDF bank statement (`hdfc.pdf`, `3` rows) — **PASS**
- Corrupted PDF receipt & statement rejected — **PASS**
- Password-protected PDF receipt & statement rejected — **PASS**
- Empty PDF statement rejected — **PASS**
- Oversized PDF (`>15 MB`) rejected — **PASS**
- 6-page PDF capped at `max_pdf_pages=5` with warning — **PASS**
- Unsupported `.docx` rejected — **PASS**
- `tests/phase11_test.py`: **`117 passed, 0 failed`**
- `tests/phase12_13_test.py`: **`58 passed, 0 failed`**
- Peak RSS across matrix: `135.7 → 294.6 MB`.

## Benchmark Comparison (Phase 20.1 Isolated Prototype)
| Metric | `pymupdf 2.3` | `pypdfium2 5.16.1` | Improvement |
| --- | ---: | ---: | --- |
| 2-page text + 200 DPI render | `213.74 ms` | **`182.37 ms`** | **`-14.7%` faster** |
| Process RSS | `155.57 MB` | **`84.89 MB`** | **`-70.7 MB` (`-45.4%`)** |
