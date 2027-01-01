# Finvora 2.0 Beta Tester Guide — Phase 20.1

Welcome to the **Finvora 2.0** controlled beta!

## Getting Started Safely
1. Open the beta URL provided by the maintainer.
2. Tap **Try Live Demo** on the login page to explore immediately with **temporary, isolated sample Indian finance data** — no real personal data needed!
3. If you create a test account, please **use synthetic/sample numbers** during beta rather than real bank statements or sensitive receipts.

## What to Test
- **Dashboard & Living Orb:** Add an income and an expense; watch totals and Orb state update smoothly.
- **Expenses (Paginated):** Search, filter by category/date, switch `25 / 50 / 100` rows per page, sort (`Newest`, `Oldest`, `Highest`, `Lowest`), and test **Export CSV**.
- **Budgets, Savings & Debts:** Set a monthly budget, add a savings goal, inspect Debt Repayment Intelligence scenarios.
- **Finvora Insights & AI:** Try asking `"How much did I spend this month?"`, `"Indha maasam total selavu evlo?"`, or Tamil questions. *(Beta runs the fast, offline rules engine — zero external AI data sharing.)*
- **Themes & Mobile:** Switch among the 8 themes (`Light`, `Dark`, `Aurora`, `Ocean`, `Forest`, `Sunset`, `Midnight`, `Minimal`), test portrait & landscape, and try **Add to Home Screen** (Android Chrome / iPhone Safari).
- **Privacy & Logout:** Sign out and press the browser Back button to verify private pages stay locked.

## Known Beta Limitations
- Live local LLM (`Ollama qwen3:4b`) is **disabled** on cloud hosting; Finvora AI uses deterministic rules-based responses.
- Uploaded receipt files are **not permanently stored** on free-tier hosting (`RECEIPT_PERSIST_FILES=false`); extracted text is reviewed by you before saving.
- Guest Demo sessions expire automatically and reset cleanly.

## Reporting Bugs
Share only: device/browser (e.g., *Vivo V30 / Chrome*), theme, exact page URL path, what you tapped, what happened vs expected, and a **redacted** screenshot (never include passwords or real financial info).
