# OCR & PDF Production Reliability Report — Phase 20.7

**Status:** **VERIFIED (`17/18` synthetic matrix)**  
**Engine:** Bundled local Tesseract **`5.5.0`** (`eng`, `osd`, `tam`), `opencv-python-headless 5.1.0.95`, `pillow 13.0.0`, `pymupdf 2.3` (`cloud_ocr: false`, `local_only: true`)  
**Raw Evidence:** `docs/phase20/_ocr_p20_raw.json`

## Synthetic Matrix Results (`17` PASS, `1` synthetic font artifact)
| Case | Result | Time (ms) | Amount | Confidence | Notes |
| --- | :---: | ---: | ---: | ---: | --- |
| EN receipt `0°` | **PASS** | `1,060.1` | `450.50` | `95.2%` | Exact |
| EN receipt `90°` | **PASS** | `3,362.4` | `450.50` | `95.1%` | Auto-rotated via OSD/fallback |
| EN receipt `180°` | **PASS** | `2,242.7` | `450.50` | `95.4%` | Auto-rotated |
| EN receipt `270°` | **PASS** | `2,908.5` | `450.50` | `95.4%` | Auto-rotated |
| EN low-res (`420×260`) | **PASS** | `863.7` | `450.50` | `95.2%` | Upscaled & parsed |
| EN missing date | **PASS** | `763.1` | `180.00` | `95.7%` | Clean `date=None` (manual review) |
| Blank / unreadable | **PASS** | `2,100.3` | `None` | `0.0%` | Never invents financial values |
| Multi-page digital PDF | **PASS** | `1,172.2` | `590.00` | `95.8%` | Embedded text extracted |
| Large valid PNG (`2400×1600`) | **PASS** | `985.0` | `450.50` | `95.2%` | Exact |
| Tamil receipt (`tam`) | **PASS** | `347.5` | `320.00` | `91.4%` | Date `2026-12-28` + amount exact |
| Mixed EN+TA (`eng+tam`) | **SYNTH FONT LIMIT** | `4,228.7` | `None` | `68.3%` | Synthetic image rendered Latin letters using Tamil-only `Lohit-Tamil.ttf`; safely flagged low confidence (`68.3%`) with no silent save |
| Invalid PDF bytes | **PASS** | `0.1` | — | — | Magic-byte rejection |
| Corrupted PNG bytes | **PASS** | `46.8` | — | — | Clean decode rejection |
| Unsupported `.exe` | **PASS** | `0.1` | — | — | Extension allowlist rejection |
| Unsupported `.txt` | **PASS** | `0.0` | — | — | Extension allowlist rejection |
| Spoofed ext (TXT as `.png`) | **PASS** | `0.0` | — | — | Magic-byte rejection |
| Oversized PNG (`11 MB`) | **PASS** | `0.1` | — | — | Exceeds `10 MB` image cap |
| Oversized PDF (`16 MB`) | **PASS** | `2.7` | — | — | Exceeds `15 MB` PDF cap |

- **Process RSS across all 18 cases:** `170.00 MB → 315.65 MB` (`+145.65 MB`, `< 400 MB` headroom).
- **Licensing:** See [LICENSE_REVIEW.md](LICENSE_REVIEW.md) for `pymupdf==2.3` (`AGPL-3.0` / Artifex commercial).
