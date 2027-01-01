# Performance Report — Finvora 2.0 (Phase 16)

**Branch:** `feature/finvora-2-premium-redesign`  
**Runtime Dependencies Added:** **0** (pure CSS3, vanilla ES5/ES6 JS, HTML5 Canvas, inline SVG)

---

## Asset Footprint (New & Updated Phase 16 Static Assets)

| Asset | Raw Size | Gzip Size | Role |
| --- | ---: | ---: | --- |
| `app/static/css/aurora.css` | 23,912 B | 5,311 B | Design system, 6 themes, light/dark, hero, nav, sheets |
| `app/static/js/living_orb.js` | 11,053 B | 3,538 B | Multi-layer Canvas Living Orb + low-perf throttling |
| `app/static/js/intro.js` | 6,637 B | 2,291 B | 5-second opening intro + skip/reduced-motion |
| `app/static/js/aurora.js` | 5,235 B | 1,549 B | Theme switcher, privacy toggle, compact orb, onboarding |
| `app/static/sw.js` | 3,055 B | 1,090 B | Public shell cache `v5` (excludes all private routes) |
| `app/static/icons/icon.svg` | 1,767 B | — | Geometric Finvora `F` ribbon icon |
| `app/static/icons/favicon.svg` | 968 B | — | Favicon SVG |
| **Total new Phase 16 JS/CSS** | **46,837 B** | **12,689 B** | **~12.4 KB gzipped** |

Existing `app/static/css/style.css` (`50,078 B` raw) remains intact to preserve all Phase 1–15.1 layouts cleanly.

---

## Measured Browser Load Metrics (Playwright Chromium, Local Dev Server)

| Page | `DOMContentLoaded` | `load` Event | Resource Count | Transferred KB | Notes |
| --- | ---: | ---: | ---: | ---: | --- |
| `/login` (cold) | 1,011 ms | 2,128 ms | 12 | 173 KB | Includes external Bootstrap/Icons/Google Fonts CDN fetch |
| `/dashboard` (warm cache) | 2,716 ms | 2,716 ms | 14 | 59 KB | Includes Flask dev server render of guest demo summary + Living Orb (`orbCanvasPresent: true`) |

*Note: Production deployments behind Gunicorn + reverse-proxy compression (`gzip`/`br`) and HTTP/2 typically serve static assets faster; server-side dev timings are recorded verbatim and not extrapolated.*

---

## Runtime Optimizations & Security Posture
- **Living Orb Low-Perf Throttling:** Automatically lowers particle count / frame cadence when `navigator.deviceMemory <= 2` or `navigator.hardwareConcurrency <= 2`, and renders a static frame under `prefers-reduced-motion: reduce`.
- **Opening Intro Non-Blocking:** Plays once per browser via `localStorage.finvora_intro_seen_v2`; skips automatically on reduced motion and automated WebDriver contexts.
- **Zero Private Data Caching:** Service Worker `finvora-public-shell-v5` caches only public shell assets (`css`, `js`, `icons`, `manifest.webmanifest`, `/offline`). All authenticated routes (`/dashboard`, `/expenses`, `/astra`, `/reports`, `/api/*`, etc.) are strictly excluded. `localStorage` stores only non-sensitive UI preferences (palette name, privacy toggle boolean, compact orb boolean, intro-seen flag).
- **Security Preserved:** All CSRF tokens, scrypt password hashing, multi-user SQLAlchemy isolation, and `Decimal` financial arithmetic remain unchanged.
