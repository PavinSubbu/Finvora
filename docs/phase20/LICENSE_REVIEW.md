# Dependency License Review — Phase 20.7

> **Disclaimer:** This is a technical inventory of installed package metadata, **not legal advice or legal approval**. Consult qualified legal counsel before commercial/closed-source SaaS distribution.

## Authoritative Installed Wheel Metadata (`importlib.metadata`)
| Package | Version | License Metadata | Commercial Considerations |
| --- | --- | --- | --- |
| **`pymupdf`** | **`2.3`** | **`Dual Licensed - GNU AFFERO GPL 3.0 or Artifex Commercial License`** | **REVIEW REQUIRED.** AGPL-3.0 requires offering full source code to users interacting over a network (SaaS) unless a paid Artifex commercial license is purchased. |
| `psycopg` | `3.3.10` | `LGPL-3.0-only` | Permissive for unmodified dynamic/library use in SaaS; preserve attribution & notice. |
| `pytesseract` | `0.3.13` | `Apache License 2.0` | Permissive commercial use with attribution. |
| `opencv-python-headless` | `5.1.0.95` | `Apache 2.0` | Permissive commercial use with attribution. |
| `pillow` | `13.0.0` | `MIT-CMU` | Permissive commercial use with attribution. |
| `reportlab` | `5.2.0` | `BSD license` | Permissive commercial use with attribution. |
| `SQLAlchemy` | `2.1.10` | `MIT` | Permissive commercial use with attribution. |
| `Flask` | `3.1.3` | `BSD-3-Clause` | Permissive commercial use with attribution. |

## Permissive Alternatives to `pymupdf` (Not Replaced Yet)
Per Phase 20 rules, `pymupdf` was **not** replaced without proving full functional parity across digital PDF text extraction AND PDF-to-image rasterization (used for scanned PDF OCR).

| Alternative | License | Digital Text Extraction | PDF → Image Rasterization | Notes |
| --- | --- | --- | --- | --- |
| `pypdf` | BSD-3-Clause | Good | No (needs `pypdfium2` or `pdf2image`/poppler) | Pure Python, tiny footprint; ideal pair with `pypdfium2`. |
| `pypdfium2` | Apache-2.0 / BSD-3-Clause | Good | Excellent (PDFium) | Strong permissive replacement candidate for both rendering + text. |
| `pdfplumber` | MIT (wraps `pdfminer.six`, MIT) | Excellent (tables) | Via `pypdfium2` | Great for bank statement tables; heavier memory than `pypdf`. |

**Recommended path for commercial launch:** Either purchase an Artifex commercial license for PyMuPDF, OR run a dedicated migration spike benchmarking `pypdf` + `pypdfium2` on the full Phase 11/12 receipt + bank statement regression suites.
