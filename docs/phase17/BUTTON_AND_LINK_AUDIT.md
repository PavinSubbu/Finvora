# Button, Form & Link Audit — Finvora 2.0 (Phase 17.5)

## Verified Interactive Flows
- **Navigation & Shell:** Sidebar links (`Dashboard`, `Finvora AI`, `Insights`, `Income`, `Expenses`, `Receipts`, `Bank Import`, `Recurring`, `Budgets`, `Savings`, `Debts`, `EMI Calculator`, `Repayment Planner`, `Calendar`, `Analytics`, `Reports`, `Profile`, `Settings`), mobile 5-tab bottom bar (`Home | Activity | + | Insights | More`), search bar, notification bell, privacy toggle, dark mode toggle, logout form — all verified HTTP `200` with zero broken internal links.
- **Forms & Validation:**
  - `/login`, `/register` (email/password complexity + confirm password match).
  - `/income/add`, `/expenses/add` (verified HTML5 `required` guards on `category`/`date`/`payment_method` AND server-side rejection of negative amounts).
  - `/budget`, `/savings/add` (verified persistence and Decimal rounding).
- **Theme & Personalization:** All `6` Aurora themes (`aurora`, `ocean`, `forest`, `sunset`, `midnight`, `minimal`), Light/Dark/System mode, privacy toggle (`••••••`), onboarding modal dismissal.
- **Live Visual Inspection:** Confirmed via Phase 17 screenshots (`1440×900` & `390×844`) on `/dashboard`, `/expenses`, `/analytics`, `/offline`.
- **Note on Prior Phase 16.3 Interactive Evidence:** Mobile `#fvTxDetailModal` bottom sheet, client-side sorting (`Newest`/`Highest`/`Lowest`), quick category chips, EMI loan presets, and bank statement pills were verified in Phase 16.3 (`38/38` Chromium assertions) with zero regression changes to their templates/JS in Phase 17.
