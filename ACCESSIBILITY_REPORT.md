# Accessibility Report (`axe-core` WCAG 2.2 AA) — Phase 15.1 & Phase 16

**Tool:** `axe-core` (tags: `wcag2a`, `wcag2aa`, `wcag21a`, `wcag21aa`, `wcag22aa`)  
**Scope:** **20 screens × 2 themes = 40 scans** (`login`, `register`, `dashboard`, `expenses`, `budget`, `income`, `savings`, `debts`, `reports`, `insights`, `astra`, `settings`, `profile`, `calendar`, `receipts`, `statements`, `analytics`, `recurring`, `emi`, `planner`) in **Light and Dark modes** (`1440×900`, Chromium).

---

## Phase 16 Verified Result

| Metric | Phase 15 Run 1 | Phase 15 Run 2 | Phase 15.1 | **Phase 16 (Finvora 2.0)** |
| --- | ---: | ---: | ---: | ---: |
| Screens × themes scanned | 40 | 40 | 40 | **40** |
| Critical violations | 0 | 0 | 0 | **0** |
| Serious / moderate / minor violations | 111 nodes | 49 nodes | **0 nodes** | **0 nodes** |
| Screens with violations | 18 | 18 | **0** | **0** |

No `axe-core` rules were disabled or suppressed.

---

## Phase 16 Accessibility Fixes Applied

1. **Dark-mode `Aurora Insight` eyebrow contrast (`dashboard.html`, `aurora.css`):** Replaced inline `color: var(--fv-primary)` (too dark on `#11162B`) with `.fv-insight-eyebrow`, resolving dark mode to `#A5B4FC`.
2. **Unachieved Savings milestone badge contrast (`aurora.css`):** Removed `opacity: 0.78` on `.fv-milestone-badge` (which measured `4.03:1` in light mode) and kept full-opacity muted slate tokens (`--fv-text-muted` on `--fv-surface-subtle`), bringing all 40/40 scans to **0 violations**.
3. **Reduced Motion (`intro.js`, `living_orb.js`, `aurora.css`):** Automatically skips blocking 5-second intro auto-play, renders static Living Orb frame, and disables transitions under `prefers-reduced-motion: reduce`.
4. **Keyboard & Focusability:**
   - Opening intro overlay exposes `role="dialog"`, `aria-modal="true"`, `Skip intro` button, and `Escape` dismissal.
   - Living Orb is a semantic `<button>` with descriptive `aria-label` reflecting real financial mood and visible `:focus-visible` ring.
   - Privacy Toggle exposes `aria-pressed` and updates label between `Hide` / `Show`.
   - Theme swatches expose `aria-pressed` state.
   - Quick Add FAB (`+`) opens semantic Bootstrap modal `#fvQuickAddModal` with keyboard `Escape` support.
5. **Phase 15 & 15.1 Baseline Preserved:** Scrollable table regions (`tabindex="0" role="region"`), Calendar ARIA grid (`role="grid"` / `row` / `columnheader` / `gridcell`), `#notificationBellBtn` & `#insightsAlertsBell` accessible names, `#profileEmail` label association, and non-nested `#receiptDropzone`.
