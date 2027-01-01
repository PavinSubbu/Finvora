# Lighthouse & Web Vitals Report — Phase 20.11

> **Honest Tooling Note:** Official `lighthouse` CLI is **not installed** in this environment (`which lighthouse: NOT FOUND`). Official 0–100 Lighthouse category scores (Performance / Accessibility / Best Practices / SEO) are **not fabricated or claimed**. Below are deterministic **Chromium `161` `PerformanceObserver` lab measurements** (external Google Fonts aborted; local/synthetic DB). These are **lab measurements only**, not real-user CrUX / INP field data.

**Raw Evidence:** `docs/phase20/_browser_p20_raw.json`

## Laboratory Web Vitals Comparison (Phase 19 → Phase 20)
| Page / Mode | LCP (ms) | Phase 19 CLS | Phase 20 CLS | CLS Target (`< 0.1`, pref `< 0.05`) |
| --- | ---: | ---: | ---: | :---: |
| `/login` (public) | `252` | `0.0000` | **`0.0000`** | **PASS** |
| `/dashboard` (regular user) | `188` | `0.0002` | **`0.0002`** | **PASS** |
| `/expenses` (regular user, paginated) | `300` | `0.0007` | **`0.0009`** | **PASS** |
| `/analytics` (regular user) | `264` | `0.0002` | **`0.0002`** | **PASS** |
| `/astra/insights` (regular user) | `308` | `0.0137` | **`0.0137`** | **PASS** |
| `/debts` (regular user) | `196` | `0.0004` | **`0.0004`** | **PASS** |
| **Guest Demo `/dashboard` (`1440px`)** | — | **`0.3942`** | **`0.0003`** | **PASS (-99.92%)** |
| **Guest Demo `/analytics` (`1440px`)** | — | **`0.3958`** | **`0.0002`** | **PASS (-99.95%)** |
| **Guest Demo `/astra/insights` (`1440px`)** | — | **`0.3966`** | **`0.0108`** | **PASS (-97.28%)** |
| **Guest Demo `/dashboard` (`390px` mobile)** | — | *(unmeasured)* | **`0.0000`** | **PASS** |

- **LCP target (`< 2,500 ms`):** **PASS** on every measured page (`188–308 ms` local lab).
- **CLS target (`< 0.1`, preferred `< 0.05`):** **PASS** on every page, including Guest Demo mode.
- **INP / field data:** Unavailable in headless lab environment (marked **pending real-user/device audit**).
- **Authenticated SEO:** Authenticated pages remain login-gated and are **not** exposed to search engines.
