# Guest Demo Experience Report — Phase 20.4

**Status:** **VERIFIED** *(CLS reduced by 97%–99.95%; well below both 0.1 required and 0.05 preferred targets)*

## Root Cause
In Phase 19, `.demo-banner` rendered `<span id="demoCountdown">--:--</span>` and had no reserved `min-height` or `white-space: nowrap` constraints. When client JS hydrated the real timer string (`29:53` / `00:00 (Expired)`) and styles/icons settled, the banner expanded vertically by **`+37.89px`**, pushing all `<main>` content downward (`CLS ~0.395`).

## Changes Implemented
- **`app/routes/core.py`:** Context processor now computes `demo_remaining_label` server-side (`MM:SS` or `00:00 (Expired)`), matching `initDemoCountdown()` exactly.
- **`app/templates/base.html`:** Renders `{{ demo_remaining_label }}` directly in `#demoCountdown` before first paint.
- **`app/static/css/style.css`:** Reserves `min-height: 62px` on desktop and `min-height: 112px` on mobile (`<=575.98px`) with `contain: layout style`, plus `white-space: nowrap; flex-shrink: 0` on `.demo-pill`, `.demo-timer`, and `.demo-banner-actions`.

## Before vs After CLS (Playwright Chromium Lab Audit)
| Route / Viewport | Phase 19 CLS | Phase 20 CLS | Change | Target (`< 0.1`, pref `< 0.05`) |
| --- | ---: | ---: | ---: | --- |
| Guest Demo `/dashboard` (`1440px`) | `0.3942` | **`0.0003`** | **`-99.92%`** | **PASS** |
| Guest Demo `/analytics` (`1440px`) | `0.3958` | **`0.0002`** | **`-99.95%`** | **PASS** |
| Guest Demo `/astra/insights` (`1440px`) | `0.3966` | **`0.0108`** | **`-97.28%`** | **PASS** |
| Guest Demo `/dashboard` (`390px` mobile) | *(unmeasured)* | **`0.0000`** | — | **PASS** |
| Regular user `/dashboard` (`1440px`) | `0.0002` | **`0.0002`** | unchanged | **PASS** |
| Regular user `/expenses` (`1440px`) | `0.0007` | **`0.0009`** | unchanged | **PASS** |

- Visual inspection confirmed (`docs/qa/phase20/guest_demo_mobile_390.png`): clear `LIVE DEMO` badge, server-rendered `Expires in 29:53` countdown, `Reset Demo` & `Create Account` CTAs, zero horizontal overflow, full guest data isolation (`tests/guest_demo_test.py`).
