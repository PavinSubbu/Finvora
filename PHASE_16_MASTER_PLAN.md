# FINVORA 2.0 — Phase 16 Master Implementation Plan

**Brand:** Finvora  
**Tagline:** Money in Motion  
**Signature Feature:** Interactive Liquid Glass Living Orb  
**Design Language:** Aurora Finance  
**Branch:** `feature/finvora-2-premium-redesign` (branched from checkpoint `30fc700`, preserving Phase 14–15.1 fixes)

---

## Core Principles

1. Preserve every existing Flask route, API contract, authentication guard, CSRF protection, multi-user isolation boundary, Decimal financial calculation, and Alembic migration chain (`0010_guest_demo_mode`).
2. Never fabricate financial figures in production or registered user accounts; connect the Living Orb, Aurora Insight strip, and dashboard exclusively to real authenticated database data.
3. Layer the **Aurora Finance** design system cleanly over the verified Phase 15.1 baseline (`aurora.css` + modular JS) for zero regression risk and high performance.
4. Keep WebKit, Docker, PostgreSQL, Neon staging, and live Ollama verification explicitly marked pending until actually executed on a capable host.

## 20 Subphases

| ID | Subphase | Deliverables & Acceptance Criteria | Status |
| --- | --- | --- | --- |
| 16.1 | Centralized Design System | `aurora.css` CSS variables for Aurora colors, `Plus Jakarta Sans` / `Inter` / `Manrope` typography, radii, elevation, glass tokens, dark mode, WCAG 2.2 AA contrast. | Planned |
| 16.2 | Animated Finvora Logo & Branding | Original geometric ribbon **F** monogram (`icon.svg`, `favicon.svg`, inline animated mark), updated tagline `"Money in Motion"`. | Planned |
| 16.3 | Cinematic 5-Second Opening Experience | `intro.js` timeline (`0.0–0.8s` particles, `0.8–1.8s` F logo draw, `1.8–3.2s` liquid morph to sphere, `3.2–4.2s` wordmark reveal, `4.2–5.0s` glide to dashboard); skip button, `Esc`, `prefers-reduced-motion`, first-launch vs short returning transition, replay control. | Planned |
| 16.4 | Interactive Liquid Glass Living Orb | `living_orb.js` HTML5 Canvas multi-layer liquid glass sphere (indigo/mint/lavender/sky), Fresnel reflections, breathing motion, pointer/touch ripples, real backend moods (income mint, expense peach, savings fill level, goal complete aurora burst, budget warning amber, empty state), compact & reduced-motion modes, low-perf throttling. | Planned |
| 16.5 | Three-Screen Onboarding Experience | Dismissible 3-slide modal (Welcome + Orb → Theme & Privacy picker → First action shortcuts), replayable from Settings. | Planned |
| 16.6 | Login & Registration Redesign | Aurora split hero with glowing glass sphere visual, crisp floating card, single clear Sign In / Create Free Account / Try Live Demo actions, improved password feedback. | Planned |
| 16.7 | Complete Home Dashboard Redesign | Friendly greeting, privacy amount toggle (`••••••`), hero balance + Living Orb card, income/expense/savings summary, one meaningful real-data Aurora Insight, quick actions, recent transactions, all existing KPI & chart contracts intact. | Planned |
| 16.8 | Native Mobile Bottom Navigation | `Home \| Activity \| + \| Insights \| More` 5-tab glass bar (`>=44px` targets, safe-area inset); center `+` opens Fast Entry sheet; `More` houses all advanced modules. | Planned |
| 16.9 | Fast Transaction Entry | Slide-up Quick Add sheet (`+ Expense`, `+ Income`, `+ Savings Goal`, `Scan Receipt`, `Ask Finvora AI`) + refined form cards across `/expenses/add`, `/income/add`, `/savings/add`, `/debts/add`. | Planned |
| 16.10 | Transaction History & Filtering | Polished glass filter bar, Manrope tabular amounts, semantic income/expense badges, smooth card layout on mobile, accessible table rows on desktop. | Planned |
| 16.11 | Analytics & Financial Insights | Aurora palette applied to `/analytics`, `/reports`, and `/astra/insights` with glass KPI tiles, clean chart containers, and refined summary hierarchy. | Planned |
| 16.12 | Savings Goals & Achievements | Elevated goal progress bars, milestone achievement badges (`Starter`, `25%`, `50%`, `75%`, `Goal Achieved` aurora glow), crisp Manrope currency figures. | Planned |
| 16.13 | Advanced Feature Redesign | Cohesive Aurora glass polish across `/astra` (Finvora AI), `/receipts`, `/statements`, `/recurring`, `/debts`, `/emi-calculator`, `/repayment-planner`, `/calendar`, `/profile`, `/settings`, and Guest Demo banner. | Planned |
| 16.14 | Six Customizable Themes & Personalization | `Aurora`, `Ocean`, `Forest`, `Sunset`, `Midnight`, `Minimal` + Light/Dark/System mode + Compact Orb + Privacy Mode + Replay Intro inside Settings & Profile (live preview + `localStorage` persistence). | Planned |
| 16.15 | Premium Micro-Interactions | Soft card hover lift, tactile button press spring, glass shimmer accents, smooth sheet/modal reveals, privacy toggle animation, 100% disabled under `prefers-reduced-motion`. | Planned |
| 16.16 | Native Mobile & PWA Experience | Updated `manifest.webmanifest`, `theme-color` sync, `sw.js` bumped to `finvora-public-shell-v5` keeping all private routes uncached, safe-area spacing, mobile bottom sheet ergonomics. | Planned |
| 16.17 | Desktop & Tablet Experience | Refined glass sticky sidebar with `overflow-y: auto`, translucent aurora topbar, balanced `768px–1920px` grid proportions. | Planned |
| 16.18 | Performance, Security & Accessibility | Zero new backend deps, no private data in `localStorage`, preserved CSRF/auth/headers, lazy-safe Canvas rendering, zero `axe-core` WCAG 2.2 AA violations. | Planned |
| 16.19 | Complete Regression & Visual QA | All 14 Python suites + new `tests/phase16_test.py` + Chromium/Firefox Playwright across `320px–1920px` + `axe-core` + E2E + before/after screenshots under `docs/qa/phase16/`. | Planned |
| 16.20 | Documentation & Final Release Audit | Populate `PHASE_16_PROGRESS.md`, `REDESIGN_PROGRESS.md`, `DESIGN_SYSTEM.md`, `UI_UX_CHANGELOG.md`, `RESPONSIVE_QA.md`, `ACCESSIBILITY_REPORT.md`, `PERFORMANCE_REPORT.md`, `TEST_REPORT.md`. | Planned |

## Explicit Pending External Gates (Until Host Provides Tools)

- WebKit browser verification (`sudo .venv/bin/playwright install-deps webkit`)
- Docker image build & in-container OCR verification (`docker.io`)
- Local PostgreSQL & Neon staging branch execution (`tests/phase6_postgres_test.py`)
- Live local Ollama integration tests (`phase10b_ollama_test.py`, `phase10e_ollama_test.py`)
