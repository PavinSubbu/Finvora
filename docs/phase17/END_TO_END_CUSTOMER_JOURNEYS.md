# End-to-End Customer Journeys — Finvora 2.0 (Phase 17.19)

**Environment:** Isolated disposable Alembic-migrated SQLite DB, Playwright Chromium (`1440×900`, `reduced_motion="reduce"`), `AI_ENABLED=false` (rule-based fallback), `MAIL_BACKEND=none`.  
**Result:** **`16 / 16` assertions passed** (`24s`, exit `0`).  
**Firefox cold `/login` load + reload:** **`0` console errors**.

| Journey | Assertion | Result |
| --- | --- | --- |
| J1 — New User | `register_and_login` → `/dashboard` | **PASS** |
| J1 — New User | `add_income_redirect` (`Monthly Salary E2E`, `₹80,000`) | **PASS** |
| J1 — New User | `add_expense_redirect` (`Groceries E2E`, `₹4,500`, `Food`) | **PASS** |
| J1 — New User | `budget_configured` (`₹30,000`) | **PASS** |
| J1 — New User | `persistence_after_relogin` (`Groceries E2E` persists after logout + login) | **PASS** |
| J2 — Regular User | `analytics_totals_match` (`80,000` & `4,500` consistent on `/analytics`) | **PASS** |
| J2 — Regular User | `privacy_mode_toggle` (`data-privacy-mode="true"`) | **PASS** |
| J2 — Regular User | `theme_switch_ocean` (`data-finvora-theme="ocean"`) | **PASS** |
| J3 — Receipts & Statements | `receipts_page_ready` (HTTP `200`) | **PASS** |
| J3 — Receipts & Statements | `statements_page_ready` (HTTP `200`) | **PASS** |
| J4 — Savings & Debt | `savings_goal_created` (`Emergency E2E`, `₹10,000`) | **PASS** |
| J4 — Savings & Debt | `emi_calculator_ready` (EMI calculator renders) | **PASS** |
| J5 — AI | `astra_ui_ready` (`#astraInput` available in fallback mode) | **PASS** |
| J6 — Multi-User | `user_b_cannot_see_user_a_data` (isolated User B sees zero User A records) | **PASS** |
| J7 — Error Recovery | `invalid_negative_rejected` (negative expense rejected on `/expenses/add`) | **PASS** |
| J7 — Error Recovery | `offline_fallback_renders` (centered Aurora `/offline`) | **PASS** |

*Note:* Synthetic OCR extraction (`8/9` matrix) and bank statement CSV import/duplicate detection were verified separately via `OCR_VERIFICATION_REPORT.md`, `tests/phase11_test.py` (`117/117`), and `tests/phase12_13_test.py` (`58/58`).
