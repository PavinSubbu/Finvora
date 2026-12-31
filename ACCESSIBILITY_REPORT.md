# Phase 15 Accessibility Report (`axe-core` WCAG 2.2 AA)

**Tool:** `axe-core` (tags: `wcag2a`, `wcag2aa`, `wcag21a`, `wcag21aa`, `wcag22aa`)  
**Scope:** 18 authenticated screens + `login` + `register` in **both Light and Dark themes** (Chromium, `1440x900`)

---

## Before vs After Phase 15 Fixes

| Violation Rule | Impact | Before (Phase 15 Run 1) | After (Phase 15 Run 2) | Status |
| --- | --- | ---: | ---: | --- |
| `critical` violations (any) | Critical | **0** | **0** | PASS |
| `scrollable-region-focusable` | Serious | 6 nodes (Insights) | **0 nodes** | FIXED |
| `color-contrast` (light) | Serious | 41 nodes (16 screens) | **7 nodes** (`calendar`, `receipts`) | IMPROVED (-83%) |
| `color-contrast` (dark) | Serious | 24 nodes (8 screens) | **4 nodes** (`savings`) | IMPROVED (-83%) |
| `label-content-name-mismatch` | Serious | 40 nodes (18 screens) | **38 nodes** (18 screens, `#notificationBellBtn` & `#insightsAlertsBell`) | OPEN |

## Resolved in Phase 15

- Added `tabindex="0" role="region" aria-label="..."` to all 3 scrollable `.table-responsive` regions on `/astra/insights` (and Repayment Planner in Phase 14).
- Added accessible `aria-label` on Dashboard, Budget, and Reports progress bars and the Report Center download button.
- Fixed Calendar ARIA grid structure (`role="grid"` → `role="row"` → `role="columnheader"` / `role="gridcell"`).
- Added missing `for="profileEmail"` / `id="profileEmail"` association on `/profile`.
- Removed nested interactive `role="button" tabindex="0"` on `#receiptDropzone`.
- Tightened light & dark CSS contrast tokens for `.btn-outline-secondary`, `.btn-outline-primary`, `.btn-outline-danger`, `.btn-outline-success`, `.budget-band-yellow/orange/red`, `.auth-divider span`, `.form-text`, and `.outside-month` cells.
- Fixed `.sidebar` keyboard/scroll reachability with `overflow-y: auto`.

## Remaining Serious Violations to Clear

1. **`color-contrast` (dark) — 4 nodes on `/savings`:** Table amount cells using `.text-warning-emphasis` / `.text-success` need brighter dark-mode foreground (`#6ee7b7` / `#fde68a`).
2. **`color-contrast` (light) — 7 nodes on `/calendar` & `/receipts`:** Outside-month calendar day numbers (`opacity: 0.78` lowers effective contrast slightly below 4.5:1) and secondary muted copy inside the dimmed guest-demo `#uploadSection` (`opacity-75`).
3. **`label-content-name-mismatch` — `#notificationBellBtn` & `#insightsAlertsBell`:** Align `aria-label` so it starts with or matches visible text (`"Alerts"` / remove redundant `aria-label` where visible text exists, or use visually hidden text cleanly).
