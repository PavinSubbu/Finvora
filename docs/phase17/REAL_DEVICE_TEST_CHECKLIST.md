# Physical Device & Real Mobile PWA Test Checklist — Finvora 2.0 (Phase 17.18)

**Status:** **`NOT TESTED`** *(browser emulation does NOT count as physical device verification).*

## Android (Chrome + Installed PWA)
- [ ] Cold open over 4G / throttled Slow 3G (`LCP`, splash screen, Living Orb smoothness)
- [ ] "Install app" / "Add to Home Screen" prompt appears with Aurora `icon-maskable.svg` (`F` ribbon monogram)
- [ ] Installed standalone mode hides browser URL bar, respects status-bar `theme-color` across all 6 themes
- [ ] 5-tab mobile bottom nav (`Home | Activity | + | Insights | More`) clears gesture bar / safe-area insets
- [ ] Soft keyboard does not obscure submit buttons on `/expenses/add`, `/income/add`, `/astra`
- [ ] Portrait & landscape rotation preserve layout with zero horizontal overflow
- [ ] Toggle Airplane Mode → navigating to `/dashboard` shows centered Aurora `/offline` fallback with zero broken images
- [ ] Reconnect network → reload restores live authenticated data (no stale cached balances)
- [ ] Logout & switch user → zero residual private financial data from previous user

## iPhone / iPad (Safari + Home Screen Web App)
- [ ] Opening 5-second animation morphs smoothly at 60Hz (and respects Settings → Accessibility → Reduce Motion)
- [ ] Safari "Share → Add to Home Screen" uses crisp icon and tagline
- [ ] `viewport-fit=cover` safe-area insets clear notch/Dynamic Island and home indicator
- [ ] Date inputs, dropdowns, and `#fvTxDetailModal` bottom sheet feel native and dismiss cleanly
- [ ] Back/forward swipe gestures and logout clear session cleanly
- [ ] Low Power Mode keeps Living Orb responsive without excessive battery drain
