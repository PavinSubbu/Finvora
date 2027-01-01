# Route Coverage Report — Finvora 2.0 (Phase 17.5)

**Total Flask Routes Discovered (AST):** `125`  
**Public Endpoints (no `@login_required`):** `10` — `/healthz`, `/readyz`, `/offline`, `/sw.js`, `/register`, `/login`, `/forgot-password`, `/reset-password/<token>`, `/demo`, `/demo/convert` (all intentionally public).

## Core UI & Operational Route Matrix
| Route | HTTP | Auth | Queries (Demo) | Size (B) | Static/Template |
| --- | ---: | --- | ---: | ---: | --- |
| `/healthz` | 200 | Public | 1 | 80 | JSON |
| `/readyz` | 200 | Public | 2 | 152 | JSON |
| `/offline` | 200 | Public | 0 | 2,056 | `offline.html` (CDN-free) |
| `/sw.js` | 200 | Public | 0 | 3,055 | `app/static/sw.js` (`v6`) |
| `/login`, `/register` | 200 | Public | — | — | `auth/*.html` |
| `/dashboard` | 200 | Required | 12 | 59,520 | `dashboard.html` |
| `/expenses` | 200 | Required | 1 | 187,238 | `expenses.html` |
| `/income` | 200 | Required | 4 | 56,783 | `income.html` |
| `/budget` | 200 | Required | 14 | 51,406 | `budget.html` |
| `/savings` | 200 | Required | 2 | 49,349 | `savings.html` |
| `/debts` | 200 | Required | 2 | 40,592 | `debts.html` |
| `/emi-calculator` | 200 | Required | 0 | 37,117 | `emi_calculator.html` |
| `/repayment-planner` | 200 | Required | 2 | 47,659 | `repayment_planner.html` |
| `/calendar` | 200 | Required | 9 | 54,249 | `calendar.html` |
| `/recurring` | 200 | Required | 2 | 47,639 | `recurring.html` |
| `/analytics` | 200 | Required | 6 | 48,861 | `analytics.html` |
| `/reports` | 200 | Required | 7 | 53,655 | `reports.html` |
| `/astra` | 200 | Required | 6 | 68,023 | `astra.html` |
| `/astra/insights` | 200 | Required | **228/217** | 114,184 | `astra_insights.html` (P1 N+1) |
| `/receipts` | 200 | Required | 4 | 56,425 | `receipts.html` |
| `/statements` | 200 | Required | 1 | 37,789 | `statements.html` |
| `/profile` | 200 | Required | 0 | 40,839 | `profile.html` |
| `/settings` | 200 | Required | 0 | 41,587 | `settings.html` |
