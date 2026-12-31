# File Size & Footprint Report — Finvora 2.0 (Phase 17.10)

## Repository Footprint Breakdown
| Segment | Bytes | Human Size | Files |
| --- | ---: | ---: | ---: |
| `.venv` (excluded from Git/Docker) | `783,135,179` | **783.14 MB** | 7,581 |
| `docs/qa/` media artifacts (mostly untracked) | `73,614,990` | **73.61 MB** | 147 |
| `.local` bundled Tesseract OCR (excluded) | `35,510,827` | **35.51 MB** | 98 |
| `.git` object store | `17,162,303` | **17.16 MB** | 616 |
| `__pycache__` (all) | `2,595,174` | **2.60 MB** | 114 |
| **Deployment-relevant source & assets** | **`3,670,130`** | **3.67 MB** | — |
| Git-tracked working files | `20,353,507` | **20.35 MB** | — |
| Total project disk usage (approx.) | `916,586,356` | **916.59 MB** | — |

## Largest First-Party Deployment Assets (Raw vs Gzip)
| File | Raw Size | Gzipped (level 6) | Notes |
| --- | ---: | ---: | --- |
| `app/static/fonts/DejaVuSans.ttf` | 759,720 B | — | Server-side PDF `₹` rendering only |
| `app/static/fonts/DejaVuSans-Bold.ttf` | 708,920 B | — | Server-side PDF `₹` rendering only |
| `app/static/js/astra.js` | 135,293 B | 25,475 B | Loaded only on `/astra` |
| `app/static/css/style.css` | 50,078 B | 9,896 B | Base stylesheet |
| `app/static/js/astra_insights.js` | 48,155 B | 11,419 B | Loaded only on `/astra/insights` |
| `app/static/css/aurora.css` | 42,037 B | 8,585 B | Finvora 2.0 Aurora system (6 themes) |
| `app/static/css/astra.css` | 41,437 B | 7,764 B | Loaded only on `/astra` |
| `app/static/js/living_orb.js` | 27,947 B | 7,715 B | Canvas Living Orb engine |
| `app/static/js/intro.js` | 18,160 B | 5,484 B | Cinematic opening animation |
| `app/static/js/app.js` | 15,975 B | 4,504 B | Global UI helpers |
| `app/static/js/aurora.js` | 13,302 B | 3,359 B | Theme/privacy/onboarding/detail sheet |
| `app/static/js/analytics.js` | 12,513 B | 3,301 B | Charts on `/analytics` |
| `app/static/js/reports.js` | 8,572 B | 2,257 B | Charts on `/reports` |
| `app/static/sw.js` | 3,055 B | 1,092 B | Public shell SW `v6` |

## Largest Storage Optimization Opportunities
1. **`.venv` (`783 MB`):** `pymupdf 2.3` pulls in `onnxruntime`, `pymupdf_layout`, `pymupdf4llm`, `networkx`, `protobuf`, `flatbuffers` (not imported directly). Evaluate lighter PDF text extractor (`pypdf`) if image size becomes critical.
2. **QA media (`73.61 MB`, `11` WebM recordings):** Keep out of Git; `6` exact-duplicate PNGs in `docs/qa/` can be deduplicated later (~`3 MB` saved).
3. **Git-tracked `docs/qa/phase15*` & `phase16/` (~`16 MB`):** Moving historical PNGs out of Git history would shrink clones dramatically (not done automatically — preserves history).
4. **Subset `DejaVuSans*.ttf` (`1.47 MB`):** Only needed for ReportLab PDF `₹` rendering — never downloaded by browsers.
