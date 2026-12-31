# Finvora 2.0 — UI/UX Changelog (Phase 16)

**Branch:** `feature/finvora-2-premium-redesign`  
**Baseline preserved:** `30fc700` (`phase-14-production-fixes` — Phase 15.1 verified)  
**Design Language:** Aurora Finance (`Money in Motion`)

---

## Summary of Visual & Experience Changes

### 1. Brand Identity & Animated Mark (16.2)
- Replaced legacy brand mark with an original geometric **Finvora "F" Ribbon in Motion** SVG (`#5645DA` → `#75CFFF` → `#52E5C2`, peach motion crossbar `#FFAA89`, specular orb accent) in `app/static/icons/icon.svg` and `app/static/icons/favicon.svg`.
- Updated `config/branding.py` tagline to **`Money in Motion`**.
- Updated `app/static/manifest.webmanifest` (`theme_color: #5645DA`, `background_color: #F8F9FC`, `"Money in Motion"` description).
- Updated desktop sidebar, mobile offcanvas drawer, and mobile login/register brand marks (`login.html`, `register.html`) to use the new SVG icon consistently.
- Fixed duplicate sidebar badge copy (`"Finvora AI  AI"` → `"Finvora AI  Chat"`) while keeping `.astra-nav-badge` and `>Finvora AI</span>` intact for regression compatibility.

### 2. Centralized Aurora Finance Design System (16.1 & 16.14)
- Created `app/static/css/aurora.css` defining semantic tokens (`--fv-bg`, `--fv-surface`, `--fv-primary`, `--fv-indigo`, `--fv-mint`, `--fv-peach`, `--fv-sky`, `--fv-text`, `--fv-text-muted`, `--fv-income`, `--fv-expense`, `--fv-savings`).
- Integrated typography hierarchy via Google Fonts: **Plus Jakarta Sans** (headings), **Inter** (body), and **Manrope** (tabular lining financial figures).
- Implemented **6 inclusive customizable color themes**, each tuned for both **Light** and **Dark** modes (plus system mode):
  1. **Aurora** — Indigo & Mint
  2. **Ocean** — Deep Blue & Cyan
  3. **Forest** — Emerald & Sage
  4. **Sunset** — Coral & Peach
  5. **Midnight** — Indigo & Lavender
  6. **Minimal** — Monochrome & Slate
- Added pre-paint localStorage restoration in `app/templates/base.html` for palette, privacy mode, and compact orb state (UI preferences only; zero private financial data stored in `localStorage`).

### 3. Interactive Liquid Glass Living Orb (16.4)
- Created `app/static/js/living_orb.js` rendering a multi-layer HTML5 Canvas liquid-glass sphere (`data-living-orb`) wired directly to real backend metrics via `#living-orb-data`.
- Supports dynamic wave physics, floating bokeh/celebration particles, Fresnel rim glow, specular glass reflection, pointer/touch ripples, and mood states (`income`, `expense`, `warning`, `complete`, `empty`).
- Automatically optimizes for low-performance devices (`deviceMemory <= 2` or `hardwareConcurrency <= 2`) and renders statically when `prefers-reduced-motion: reduce` is active.
- Supports **Compact Orb** toggle in Settings.

### 4. Cinematic 5-Second Opening Experience (16.3)
- Created `app/static/js/intro.js` orchestrating 5 stages (`particles` 0–0.8s → `logo` 0.8–1.8s → `morph` 1.8–3.2s → `reveal` 3.2–4.2s → exit 4.8s).
- Includes `Skip intro` button, `Escape` key dismissal, `localStorage.finvora_intro_seen_v2` first-launch detection, fast transition for returning visits, and `?replay_intro=1` / `window.finvoraReplayIntro()`.
- Automatically skips blocking auto-play for `prefers-reduced-motion: reduce` and automated WebDriver contexts.
- Visually calibrated the cyan liquid ring in `playParticles()` to center cleanly around `.fv-intro-logo` without overlapping the `Finvora` / `MONEY IN MOTION` wordmark.

### 5. Redesigned Dashboard & Onboarding (16.5 & 16.7)
- Added the **Aurora Hero** card in `app/templates/dashboard.html` showcasing greeting, Available Cash Flow spotlight, Income / Expenses / Saved trio, inline Privacy Toggle, Quick Action pills (`Add Expense`, `Income`, `Save`, `Scan`), and the live **Living Orb**.
- Added a single real-data **Aurora Insight** strip beneath the hero with accurate priority ordering (budget overspent → negative available cash flow → strong savings retention → upcoming payments → recorded income prompt → empty state).
- Added dark-mode accessible `.fv-insight-eyebrow` (`#A5B4FC` in dark mode).
- Added a dismissible 3-screen `#finvoraOnboardingModal` interactive tour triggered from the onboarding checklist.
- Preserved all existing Phase 8/9 KPI metrics, chart IDs, and Indian currency grouping (`₹1,00,000.00`, `-₹5,500.00`).

### 6. Native Mobile Bottom Nav & Fast Transaction Entry (16.8 & 16.9)
- Upgraded mobile bottom navigation in `app/templates/base.html` to a translucent 5-tab bar: **`Home | Activity | + | Insights | More`** with safe-area bottom inset padding and elevated floating **`+`** action button.
- Added `#fvQuickAddModal` Quick Add bottom sheet offering 6 large touch-friendly tiles (`Add Expense`, `Add Income`, `Savings Goal`, `Scan Receipt`, `Add Debt`, `Ask Finvora AI`).

### 7. Authentication, Savings & Settings Refinements (16.6, 16.12, 16.13, 16.16)
- Upgraded `.auth-visual` split hero on `/login` and `/register` to Aurora radial gradients with the new geometric `F` mark and `"Money in Motion"` eyebrow, preserving `Sign In`, `Create Free Account`, and `Try Live Demo` flows.
- Added **Savings Milestone Achievement Badges** (`Starter`, `25%`, `50%`, `75%`, `Achieved`) in `app/templates/savings.html` driven by real `metrics.completion_pct`. Toned unachieved badges to muted neutral slate with full WCAG AA contrast (`opacity: 1`).
- Rebalanced Savings card inline transaction form (`Amount` `col-6`, `Type` `col-6`, `Date` `col-7`, `Record` `col-5`) to eliminate `"Contributio"` truncation at desktop widths.
- Added **Appearance & Personalization** card to `app/templates/settings.html` with 6 interactive palette swatches, Privacy Mode switch, Compact Living Orb switch, `Replay Opening Animation` button, and `Preview on Dashboard` link.
- Bumped Service Worker cache in `app/static/sw.js` to `finvora-public-shell-v5`, caching `aurora.css`, `aurora.js`, `intro.js`, and `living_orb.js` while retaining strict exclusions on all private financial routes.

---

## Visual QA Artifacts
Screenshots are saved under `docs/qa/phase16/`:
- [dashboard_1440_aurora_light.png](docs/qa/phase16/dashboard_1440_aurora_light.png)
- [dashboard_1440_aurora_dark.png](docs/qa/phase16/dashboard_1440_aurora_dark.png)
- [dashboard_1440_ocean_dark.png](docs/qa/phase16/dashboard_1440_ocean_dark.png)
- [dashboard_1440_sunset_light.png](docs/qa/phase16/dashboard_1440_sunset_light.png)
- [dashboard_1440_privacy_on.png](docs/qa/phase16/dashboard_1440_privacy_on.png)
- [dashboard_390_mobile_light.png](docs/qa/phase16/dashboard_390_mobile_light.png)
- [quick_add_sheet_390.png](docs/qa/phase16/quick_add_sheet_390.png)
- [intro_reveal_stage.png](docs/qa/phase16/intro_reveal_stage.png)
- [login_1440_aurora_light.png](docs/qa/phase16/login_1440_aurora_light.png)
- [login_1440_aurora_dark.png](docs/qa/phase16/login_1440_aurora_dark.png)
- [savings_1440_aurora_light.png](docs/qa/phase16/savings_1440_aurora_light.png)
- [settings_1440_themes.png](docs/qa/phase16/settings_1440_themes.png)
