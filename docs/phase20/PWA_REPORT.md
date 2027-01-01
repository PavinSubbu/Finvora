# PWA & Installable Application Report — Phase 20.6

**Status:** **VERIFIED (browser/SW emulation)** · *Physical iOS/Android installation pending ([REAL_DEVICE_CHECKLIST.md](REAL_DEVICE_CHECKLIST.md)).*

## Generated Brand-Consistent Assets (`app/static/icons/`)
Rasterized directly from existing Aurora `F` ribbon SVG logos (`icon.svg` and `icon-maskable.svg`) via Playwright Chromium + Pillow:
| File | Dimensions | Purpose | Size | HTTP |
| --- | --- | --- | ---: | ---: |
| `apple-touch-icon-180x180.png` | `180×180` | iOS Home Screen | `20,414 B` | `200` |
| `icon-192x192.png` | `192×192` | Android / PWA `any` | `22,254 B` | `200` |
| `icon-512x512.png` | `512×512` | Android / Splash `any` | `123,093 B` | `200` |
| `icon-maskable-192x192.png` | `192×192` | Android adaptive `maskable` | `22,679 B` | `200` |
| `icon-maskable-512x512.png` | `512×512` | Android adaptive `maskable` | `125,813 B` | `200` |
| `favicon-32x32.png` | `32×32` | Browser tab | `1,676 B` | `200` |
| `favicon-16x16.png` | `16×16` | Browser tab | `730 B` | `200` |
| `favicon.ico` | `16/32/48` | Legacy favicon | `2,449 B` | `200` |

## Manifest & Meta Verification
- `manifest.webmanifest`: `200 OK`, `start_url: "/dashboard"`, `scope: "/"`, `display: "standalone"`, `orientation: "portrait-primary"`, `theme_color: "#5645DA"`, `background_color: "#F8F9FC"`.
- `base.html`: `viewport-fit=cover`, `mobile-web-app-capable`, `apple-mobile-web-app-capable`, `apple-mobile-web-app-status-bar-style`, `apple-mobile-web-app-title`, PNG `apple-touch-icon`, `favicon.ico`, PNG favicons.

## Service Worker Privacy Verification
- Cache bumped **`finvora-public-shell-v7` → `finvora-public-shell-v8`**.
- **Active in Chromium:** `state: "activated"`, **`31` public assets cached**, **`private_cached: []`**.
- Strictly excludes: `/api/`, `/astra`, `/finvora`, `/receipts`, `/statements`, `/recurring`, `/expenses`, `/income`, `/budget`, `/savings`, `/debts`, `/reports`, `/dashboard`, `/profile`, `/settings`, `/calendar`, `/analytics`, `/demo`, `/onboarding`, `/healthz`, `/readyz`.
- Offline navigation falls back safely to `/offline` with zero exposed financial data.
- `tests/phase20_test.py` asserts manifest entries, PNG icon files, SW version, and private prefix exclusions.
