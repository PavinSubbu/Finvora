# LIVING ORB — Automated & Visual Test Report (Phase 16.2)

**Branch:** `feature/finvora-2-premium-redesign`  
**Modules Tested:** `app/services/finance.py`, `app/services/portfolio.py`, `app/utils/orb_events.py`, `app/templates/dashboard.html`, `app/static/js/living_orb.js`, `app/static/js/intro.js`  
**Automated Suite:** [tests/phase16_2_test.py](tests/phase16_2_test.py) (`50/50` passed)  
**E2E Suite:** Real Playwright UI workflows on isolated SQLite DB (`http://127.0.0.1:5089`), **zero manual Orb overrides**

---

## 1. Root Cause Fixed — Budget Warning Eligibility Bug
- **Previous bug:** `app/services/finance.py:107` returned `"overspent": spent > 0` when `budget <= 0`, and `app/templates/dashboard.html:8` checked `overall_budget.overspent` without verifying `overall_budget.has_budget`.
- **Fix:** `budget_status()` now returns `"overspent": False` and `"overspent_by": Decimal("0.00")` whenever `budget <= 0`. All downstream consumers (`dashboard.html`, `budget.html`, `alerts_engine.py`, `financial_context.py`, `monthly_summary.py`) inherit accurate budget semantics automatically.
- **Query Budget Preserved:** Combined monthly savings contributions/withdrawals and cumulative non-archived savings goal progress into a single `LEFT OUTER JOIN` query inside `app/services/portfolio.py` (`tests/phase8_test.py`: **`dashboard_queries <= 12` PASS**).

---

## 2. Explicit Persistent Orb States Verified (Real Database Records)

| State | Real Data Condition Verified | Mood Value | Fill Ratio | Evidence |
| --- | --- | --- | ---: | --- |
| No goal / Empty workspace | New user, ₹0 income, ₹0 expenses, no goals, no budget | `no_goal` (`Ready to Begin`) | `0.26` | [e2e_01_empty_no_budget.png](docs/qa/phase16_2/e2e_01_empty_no_budget.png) |
| High-retention income | ₹80,000 income, ₹0–₹18,000 expense, no budget (`>=25%` retention) | `savings_thriving` (`Thriving Flow`) | `0.786`–`0.88` | [e2e_03_income_dashboard_orb.png](docs/qa/phase16_2/e2e_03_income_dashboard_orb.png) |
| Positive flow (unbudgeted) | ₹80,000 income, ₹65,000 expense (`18.8%` retention), **no budget** | `positive_flow` (`Positive Momentum`) | `0.58` | [e2e_05_expense_unbudgeted_orb.png](docs/qa/phase16_2/e2e_05_expense_unbudgeted_orb.png) |
| High outflow (unbudgeted) | ₹80,000 income, ₹88,000 expense, **no budget** | `high_outflow` (`High Outflow`) | `0.34` | Unit test verified (`phase16_2_test.py`) |
| Active savings goal | `Emergency Buffer` ₹4,000 / ₹10,000 (`40%`) | `active_goal` (`Savings Growing (40%)`) | `0.492` | [e2e_07_savings_active_orb.png](docs/qa/phase16_2/e2e_07_savings_active_orb.png) |
| Goal completed (calm) | `Emergency Buffer` ₹10,000 / ₹10,000 (`100%`) after reload | `goal_completed_calm` (`Goal Achieved`) | `0.86` | [e2e_09b_goal_completed_orb.png](docs/qa/phase16_2/e2e_09b_goal_completed_orb.png) |
| Budget approaching limit | Configured ₹92,000 budget, ₹88,000 spent (`95.65%`) | `budget_warning` (`Approaching Budget Limit`) | `0.78` | Unit test verified (`phase16_2_test.py`) |
| Budget exceeded | Configured ₹50,000 budget, ₹65,000–₹65,450 spent | `budget_exceeded` (`Budget Exceeded`) | `0.90` | [e2e_10_budget_exceeded_warning.png](docs/qa/phase16_2/e2e_10_budget_exceeded_warning.png) |

---

## 3. One-Time Session Event Reactions Verified (No Duplicates / No False Triggers)

| Event | Trigger | Duration | Verified Behavior | Video / Frame |
| --- | --- | ---: | --- | --- |
| `finvora:income-added` | Real `/income/add` commit | ~950 ms | Mint upward wave surge + sparkle particles + toast; zero repeat on reload | [income_reaction.webm](docs/qa/phase16_2/income_reaction.webm) · [e2e_02_income_reaction_toast.png](docs/qa/phase16_2/e2e_02_income_reaction_toast.png) |
| `finvora:expense-added` | Real `/expenses/add` commit | ~850 ms | Soft peach outward ripple + toast; invalid submit emits `0` events; unbudgeted expense emits `0` warnings | [expense_reaction.webm](docs/qa/phase16_2/expense_reaction.webm) · [e2e_04_expense_reaction_toast.png](docs/qa/phase16_2/e2e_04_expense_reaction_toast.png) |
| `finvora:savings-contributed` | Real `/savings/<id>/transaction` | ~1,150 ms | Animates `prevPct=0` → `nextPct=40%` with lavender/mint glow | [savings_progress.webm](docs/qa/phase16_2/savings_progress.webm) · [e2e_06_savings_progress_toast.png](docs/qa/phase16_2/e2e_06_savings_progress_toast.png) |
| `finvora:goal-completed` | Incomplete → complete transition | ~2,300 ms | 100% fill + aurora ring burst + particles + achievement toast; **verified zero repeat on reload and on extra contribution** | [goal_completion.webm](docs/qa/phase16_2/goal_completion.webm) · [e2e_08_goal_completion_celebration.png](docs/qa/phase16_2/e2e_08_goal_completion_celebration.png) · [e2e_09_goal_reload_no_repeat.png](docs/qa/phase16_2/e2e_09_goal_reload_no_repeat.png) |
| `finvora:budget-warning` | Valid configured budget `>=90%` / `>100%` | ~1,250 ms | Amber warning pulse + accurate `level: "exceeded"` / `"warning"` | [e2e_10_budget_exceeded_warning.png](docs/qa/phase16_2/e2e_10_budget_exceeded_warning.png) |
| `finvora:financial-data-updated` | Budget save / goal creation / withdrawal | ~650 ms | Soft sky-blue refresh ring | Unit test verified (`phase16_2_test.py`) |

---

## 4. Intro Animation & Performance Checks
- **Inline SVG stroke draw:** `getTotalLength()` + `stroke-dashoffset` verified in `intro_stage_02_svg_draw.png`.
- **Morph into real Living Orb:** 64 sampled `F`-path particles swirl-interpolate onto the sphere while `FinvoraOrb.createSphere()` blooms (`intro_stage_03_morph.png` + `logo_to_orb_morph.webm`).
- **FLIP glide:** Live intro Orb glides into exact `.fv-orb-canvas` rect with destination hidden so zero duplicate Orbs appear (`intro_stage_05_glide.png` + `orb_dashboard_transition.webm`).
- **Returning-user short transition (`~550ms`):** Verified (`returning_user_short_transition: true`).
- **Reduced motion & Skip:** Both verified (`reduced_motion_skips_intro: true`, `skip_intro_immediate: true`).
- **Efficiency:** Pauses `requestAnimationFrame` via `IntersectionObserver` & `document.hidden`; warm local `/dashboard` `DOMContentLoaded`/`load` measured **`144 ms`** (dev server); Firefox `0` console errors.
