# Tesseract OCR Verification Report — Finvora 2.0 (Phase 17.16)

**Status:** **`PARTIALLY VERIFIED`** *(Native bundled `.local/tesseract/tesseract` 5.5.0 verified on synthetic receipts + `tests/phase11_test.py`; containerized OCR remains **`BLOCKED`** due to missing Docker, and 90° rotated receipt auto-orientation needs improvement).*

## Environment Discovery
- **System PATH `tesseract`:** Missing
- **Bundled `.local/tesseract/tesseract`:** **AVAILABLE — Tesseract `5.5.0`** (auto-discovered first by `app/receipts/config.py`)
- **Installed languages:** `eng`, `osd`, `tam` (supports `eng`, `tam`, `eng+tam`)
- **Supporting libraries:** `opencv_available: true`, `pillow_available: true`, `pymupdf_available: true`
- **Privacy posture:** `cloud_ocr: false`, `local_only: true` (`RECEIPT_PERSIST_FILES=false` on Render free tier so files remain in memory only)

## Synthetic Receipt Verification Matrix (Executed 2026-12-31)
| Test Case | Expected Total | Extracted Total | Confidence | Date | Merchant | Currency | Result |
| --- | ---: | ---: | ---: | --- | --- | --- | --- |
| `clear_inr_receipt` | `110.25` | `110.25` | `95.8%` | `2026-12-15` | `FRESH MART SUPERMARKET` | `INR` | **PASS** (subtotal `105.00`, tax `5.25`) |
| `low_res_receipt` | `180.00` | `180.00` | `95.8%` | `2026-12-20` | `CAFE AROMA` | `INR` | **PASS** (emitted low-res warning) |
| `usd_currency_receipt` | `12.50` | `12.50` | `95.8%` | `2026-12-18` | `TECH SUPPLIES LLC` | `USD` | **PASS** |
| `discounted_receipt` | `450.00` | `450.00` | `95.2%` | `2026-12-05` | `BOOK HOUSE` | `INR` | **PASS** (note: `discount` field blank) |
| `multiple_totals_receipt` | `882.00` | `882.00` | `95.9%` | `2026-12-10` | `GRAND HOTEL DINING` | `INR` | **PASS** (subtotal `800.00`, tax `42.00`) |
| `rotated_90_receipt` | `250.00` | `""` | `34.1%` | `""` | `(Co) (o)` | `INR` | **FAIL (P2)** — `standard` profile lacks OSD auto-rotation |
| `invalid_corrupt_png` | Reject | Rejected | — | — | — | — | **PASS** (`Could not decode the uploaded image`) |
| `unsupported_exe` | Reject | Rejected | — | — | — | — | **PASS** (`Unsupported file type`) |
| `empty_file` | Reject | Rejected | — | — | — | — | **PASS** (`The uploaded file is empty`) |

## Additional Verification & Defects
- Full automated receipt suite `tests/phase11_test.py`: **`117 passed, 0 failed`** (`22.08s`).
- All receipts require explicit user review/confirmation before creating financial records.
- **P2 Defect:** `rotated_90_receipt` failed extraction (`34.1%` confidence) because OSD auto-rotation isn't run automatically in `prepare_receipt_pages()`.
- **P3 Observation:** Clean synthetic white-background PNGs trigger the false-positive warning `"Image looks overexposed or very faint."`
- **Containerized OCR:** **`BLOCKED`** (Docker not installed).
