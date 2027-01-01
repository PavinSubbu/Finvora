# PDF Dependency & Licensing Evaluation — Phase 20.1 Final Host Verification

> **Disclaimer:** Technical engineering comparison only — **not legal clearance or legal advice**.

## Isolated Prototype Benchmark (`pymupdf 2.3` vs `pypdf 7.4.2 + pypdfium2 5.16.1`)
Tested in disposable `/tmp/finvora_pdf_proto` (removed after run; production `.venv` untouched).  
**Raw Evidence:** `docs/phase20_1/_pdf_proto_bench.json`

| Criterion | `pymupdf==2.3` *(Current)* | `pypdf==7.4.2` | `pypdfium2==5.16.1` |
| --- | --- | --- | --- |
| **License** | **`AGPL-3.0` / Artifex Commercial** | **`BSD-3-Clause`** | **`BSD-3-Clause, Apache-2.0`** |
| Digital PDF text + 200 DPI render (2 pages) | `213.74 ms` | `6.60 ms` *(text only)* | **`182.37 ms` (`-14.7%` faster)** |
| English amount (`590.00`) & bank row (`UPI-SWIGGY`) | **PASS / PASS** | **PASS / PASS** | **PASS / PASS** |
| Tamil digital PDF (`320.00`, char count) | **PASS** (`52` chars, `1.61 ms`) | **PASS** (`52` chars*) | **PASS** (`50` chars, clean) |
| Render output (`200 DPI` A4) | PNG bytes OK | No rasterizer | **`1653×2339` PIL Image OK** |
| Process RSS | **`155.57 MB`** | — | **`84.89 MB` (`-70.7 MB`, `-45.4%`)** |

*(`*` `pypdf` emitted minor CMap warnings on the embedded Noto Tamil font: `Odd-length string`.)*

## Production Call Sites (Only 2 Files)
1. `app/receipts/preprocessing.py` (lines `22, 291, 306`) — `open`, `get_text`, `get_pixmap` → drop-in replaceable with `pypdfium2.PdfDocument`.
2. `app/statements/parser.py` (lines `12, 288`) — `open`, `get_text` → drop-in replaceable with `pypdfium2.PdfDocument`.

## Migration Decision
- **Kept `pymupdf==2.3` in production for this stabilization phase** (minimal-change beta rule; full `phase11`/`phase12_13` scanned-PDF bank statement regression parity should be run on the actual swap PR).
- **Clear winning candidate for next PR (pre-commercial):** **`pypdfium2==5.16.1`** (`BSD-3-Clause / Apache-2.0`, single library handles BOTH text extraction AND rendering, **`-14.7%` faster**, **`-70.7 MB` lower RSS** — huge win on Render's `512 MB` free tier!).
