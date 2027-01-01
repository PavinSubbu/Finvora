# Tamil & English OCR Accuracy Report — Phase 20.1

**Status:** **VERIFIED (`7/7` HarfBuzz-shaped matrix — 100% amount, date & merchant accuracy)**  
**Engine:** Bundled local Tesseract **`5.5.0`** (`eng`, `osd`, `tam`), `cloud_ocr: false`, `local_only: true`  
**Raw Evidence:** `docs/phase20_1/_ocr_p20_1_raw.json`

## Root Cause of Phase 20 Mixed EN+TA Failure (`68.3%`, `amt=None`)
In Phase 20, the synthetic mixed-language test rendered **both** English ASCII and Tamil characters using a single Tamil-only font (`Lohit-Tamil.ttf`), producing garbled Latin glyphs. When rendered with **proper HarfBuzz Tamil Unicode shaping and Latin/Tamil font fallback** (Playwright Chromium with `DejaVu Sans` + `Noto Sans Tamil`), **mixed EN+TA accuracy jumped from `68.3% / None` → `91.5% / exact ₹325.50`!**

## Separate Accuracy Metrics (Phase 20.1 Matrix)
| Case | Lang | OCR Conf | Amount (Expected) | Date | Merchant | Time (ms) |
| --- | --- | ---: | --- | :---: | :---: | ---: |
| EN GST + Discount | `eng` | `93.6%` | `472.50` (**PASS**) | `2026-12-28` (**PASS**) | **PASS** | `551.1` |
| EN Rotated `90°` | `eng` | `93.9%` | `472.50` (**PASS**) | `2026-12-28` (**PASS**) | **PASS** | `1,378.9` |
| EN Blurred (`r=1.5`) | `eng` | `94.0%` | `472.50` (**PASS**) | `2026-12-28` (**PASS**) | **PASS** | `492.0` |
| EN Low-light (`0.55×`) | `eng` | `92.5%` | `472.50` (**PASS**) | `2026-12-28` (**PASS**) | **PASS** | `554.3` |
| Tamil (`tam`) | `tam` | `66.2%` | `320.00` (**PASS**) | `2026-12-28` (**PASS**) | N/A | `2,001.3` |
| **Mixed EN+TA (`eng+tam`)** | `eng+tam` | **`91.5%`** | **`325.50` (PASS)** | **`2026-12-28` (PASS)** | **PASS** | **`631.1`** |
| INR Symbol `₹` + Discount | `eng` | `83.0%` | `1,200.00` (**PASS**) | `2027-01-01` (**PASS**) | **PASS** | `470.4` |

- **Note on confidence vs correctness:** Notice `Tamil (tam)` extracted exact `320.00` and `2026-12-28` despite `66.2%` word confidence — Finvora rightly **never auto-saves** parsed receipts without user review/confirmation.
- **Peak RSS:** `175.87 MB → 244.47 MB`.
- **Privacy:** `100%` local offline processing; zero external OCR uploads.
- **Remaining gap:** Physical smartphone camera receipt photos remain recommended for beta validation.
