# Finvora 2.0 — Beta Release Notes (Phase 21)

**Release Candidate:** `feature/finvora-2-premium-redesign` (Controlled Friends & Family Beta)  
**Target Environment:** Render Docker (`Python 3.12-slim`, `512 MB` RAM budget) + Neon PostgreSQL

## Highlights
- **Permissive PDF Engine Migration (`pypdfium2 5.16.1`):** Replaced `pymupdf` (`AGPL`) in receipt scanning (`app/receipts/preprocessing.py`) and bank statement parsing (`app/statements/parser.py`) with `pypdfium2` (`BSD-3-Clause / Apache-2.0`, zero Python transitive dependencies). Isolated benchmarks showed **-45.4% RSS (`155.6 → 84.9 MB`)** and **-14.7% faster rendering (`213.7 → 182.4 ms`)**. Verified `12/12` parity/security cases (digital & scanned PDFs, multi-page statements, password/corrupt/empty/oversized/unsupported rejections, 5-page cap).
- **Explicit Production Guardrails (`render.yaml`):** Added explicit `DB_AUTO_CREATE: "false"` and `SEED_DEMO_DATA: "false"` alongside existing `autoDeploy: false`, non-root `appuser` (UID `1000`), and `/healthz` accurate database backend labeling (`"PostgreSQL (Neon)"` only for `neon.tech`, `"PostgreSQL"` otherwise, `"SQLite (Local)"` locally).
- **Carryover Performance & Quality Improvements (Phases 20–20.1):**
  - `/expenses` server-side pagination (`25/50/100`), DB `GROUP BY` totals, streaming full CSV export (`10k` PG 18: `23.07 ms`, `50k`: `42.57 ms`, `135.5 KB` HTML).
  - Guest Demo server-rendered banner & countdown timer eliminating layout shift (`CLS: 0.395 → 0.0004` mobile guest dashboard).
  - Static-only gzip (`bootstrap.min.css`: `227.35 KB → 30.39 KB`), `Cache-Control` for vendored/icon assets, and `/robots.txt` yielding Lighthouse `13.9.1` scores of **Performance `98–100`**, **Accessibility `97–100`**, **Best Practices `96`**, **Public SEO `92`**.
  - Deterministic calendar-boundary test coverage (`35/35`) across year-end, leap days, month lengths, and `Asia/Kolkata`.
  - Complete Finvora AI user-facing branding (EN/TA/Tanglish) and rules-based fallback when Ollama is absent.
  - Public-only PWA service worker (`finvora-public-shell-v8`) and `8` PNG/ICO/maskable icons.

## Known Limitations (Controlled Beta)
- **Use synthetic data during beta** — friends-and-family beta testers should not enter real bank statements or sensitive financial records.
- **No cloud Ollama in Render free tier:** Finvora AI runs deterministic rules-based fallback in hosted deployments without an external AI endpoint.
- **Guest Demo receipt uploads disabled intentionally** for privacy and storage safety.
- **Scanned PDFs are not supported in bank statement import** (digital PDFs/CSV/XLSX supported; scanned PDFs work in receipt OCR).
- **Physical device verification pending** on `Vivo V30`, Android Chrome, and iPhone Safari.
- **No schema changes in Phase 21** — migration head remains `0010_guest_demo_mode`.
