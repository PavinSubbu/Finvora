# OCR Accuracy & Orientation Recovery Report — Finvora 2.0 (Phase 18.4)

**Issue Resolved:** **`P17-05` (RESOLVED for synthetic orthogonal orientations; real-world camera scans still require user review)**

## Implementation (`app/receipts/ocr_engine.py`)
Added `_try_orientation_recovery()`:
- Runs **only** when upright OCR yields scarce text (`<25` chars) or weak confidence (`<68%`) — **zero extra latency on clear upright receipts**.
- First queries Tesseract OSD (`image_to_osd`) to detect clockwise rotation hint (`90`/`180`/`270`).
- Applies bounded orthogonal fallback across remaining `(90, 270, 180)` angles with short per-attempt timeouts (`<=12s`), exiting early once confidence reaches `>=82%`.
- Records transparent warning: `"Auto-rotated page 1 by <angle>° to improve OCR readability."`
- Preserves mandatory human review before saving financial records.

## Complete 11-Scenario Synthetic Matrix (Bundled Tesseract `5.5.0`)
| Case | Expected | Extracted | Confidence | Result |
| --- | ---: | ---: | ---: | --- |
| `clear_inr_0deg` | `110.25` | `110.25` | `95.8%` | **PASS** |
| `low_res_receipt` | `180.00` | `180.00` | `95.8%` | **PASS** |
| `rotated_90_receipt` *(was FAIL `34.1%`)* | `250.00` | **`250.00`** | **`96.0%`** | **PASS** (auto-rotated `90°`) |
| `rotated_180_receipt` | `320.00` | **`320.00`** | **`95.6%`** | **PASS** (auto-rotated `180°`) |
| `rotated_270_receipt` | `415.00` | **`415.00`** | **`95.9%`** | **PASS** (auto-rotated `270°`) |
| `usd_currency_receipt` | `12.50` | `12.50` | `95.8%` | **PASS** |
| `discounted_receipt` | `450.00` | `450.00` | `95.2%` | **PASS** |
| `multiple_totals_receipt` | `882.00` | `882.00` | `95.9%` | **PASS** |
| `invalid_corrupt_png` | Reject | Rejected | — | **PASS** |
| `unsupported_exe` | Reject | Rejected | — | **PASS** |
| `empty_file` | Reject | Rejected | — | **PASS** |

*Note:* Synthetic receipts validate orientation recovery and parser logic; they do **not** guarantee universal accuracy on crumpled, handwritten, or heavily shadowed real-world thermal receipts.
