# Lighthouse & Web Vitals Lab Report — Phase 19.11

**Status:** **PARTIALLY VERIFIED**

> **Honest Tooling Note:** The `lighthouse` CLI is **not installed** globally or locally in this environment (so official 0–100 Lighthouse Performance / Accessibility / Best Practices / SEO scores are **not fabricated or claimed**). Instead, we executed a **3-sample Playwright Chromium `PerformanceObserver` lab audit** (`1440×900`, external fonts aborted for deterministic offline measurement). **Lab data only — not real-user INP or CrUX field data.**

## Raw Evidence: `docs/phase19/_perf_lab_raw.json`

### 3-Sample Median Web Vitals (Guest Demo Session + Public `/login`)
| Page | FCP (ms) | LCP (ms) | CLS | TBT (ms) | Requests | Transfer (KB) | Target Check |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | --- |
| `/login` | `100` | `100` | **`0.0000`** | `0` | `14` | `7.4` | LCP & CLS **PASS** |
| `/demo` *(Guest Demo banner)* | `340` | `340` | **`0.3942`** | `0` | `16` | `58.3` | CLS **FAIL** *(demo banner shift)* |
| `/analytics` *(Guest Demo banner)* | `180` | `180` | **`0.3958`** | `14` | `17` | `47.9` | CLS **FAIL** *(demo banner shift)* |
| `/astra/insights` *(Guest Demo banner)* | `172` | `180` | **`0.3966`** | `13` | `19` | `118.0` | CLS **FAIL** *(demo banner shift)* |

### Regular Authenticated User CLS Check (No Guest Demo Banner)
| Page | Measured CLS | Target (`< 0.1`) |
| --- | ---: | --- |
| `/dashboard` | **`0.0002`** | **PASS** |
| `/analytics` | **`0.0002`** | **PASS** |
| `/astra/insights` | **`0.0137`** | **PASS** |
| `/expenses` | **`0.0007`** | **PASS** |
| `/debts` | **`0.0004`** | **PASS** |

## Root Cause Found (Real Layout-Shift Defect in Guest Demo Mode)
- `PerformanceObserver` `sources` pinpointed a `+37.89px` vertical shift (`y: 178.19 → 216.08`) on **`main` children** exclusively when the **`.demo-banner`** is active (regular users have `CLS = 0.0002–0.0137`!).
- **Recommended Polish (P3):** Reserve explicit `min-height` on `.demo-banner` so it never wraps/expands after stylesheets/icons settle.
- **Official Lighthouse CLI Run (optional follow-up):** Install locally (`npm i -g lighthouse`) and run against `http://127.0.0.1:<port>/login` and authenticated session cookies to obtain full 0–100 Lighthouse category scores.
