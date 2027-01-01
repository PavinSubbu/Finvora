# Physical Device Testing Checklist — Phase 20.13

> **Status:** **ALL ITEMS PENDING** *(physical hardware testing cannot be claimed from desktop/browser emulation).*

## Target Device & Network Matrix
- [ ] **Android Chrome** (general current Android release)
- [ ] **Vivo V30** (Funtouch OS / Chrome mobile, AMOLED display, notch/gesture nav)
- [ ] **iPhone Safari** (iOS Safari + installed Home Screen standalone PWA)
- [ ] **Slow mobile network** (Chrome DevTools 3G/4G throttling or real cellular edge)
- [ ] **Offline mode** (Airplane mode / disconnected Wi-Fi)
- [ ] **Themes** (Light, Dark, Aurora, Ocean, Forest, Sunset, Midnight, Minimal)

## 15-Step Physical Device Verification Checklist
| # | Workflow | Android Chrome | Vivo V30 | iPhone Safari | Notes / Check |
| ---: | --- | :---: | :---: | :---: | --- |
| 1 | Registration | PENDING | PENDING | PENDING | Validation messages, numeric/email keyboards, safe area |
| 2 | Login | PENDING | PENDING | PENDING | Password visibility toggle, autofill, redirect |
| 3 | Guest demo | PENDING | PENDING | PENDING | Banner visible, countdown stable (no jump), Create Account CTA |
| 4 | Adding expenses | PENDING | PENDING | PENDING | `inputmode="decimal"` opens numeric keypad, no double submit |
| 5 | Editing expenses | PENDING | PENDING | PENDING | Prefilled values, updated totals, back nav |
| 6 | Receipt camera upload | PENDING | PENDING | PENDING | Native camera capture, rotation, review before save |
| 7 | Dashboard navigation | PENDING | PENDING | PENDING | Bottom nav `>=44px`, one-handed reach, zero overlap |
| 8 | Charts | PENDING | PENDING | PENDING | Chart resize, tooltip readability, no horizontal scroll |
| 9 | Finvora AI | PENDING | PENDING | PENDING | Streaming/fallback UX, keyboard doesn't hide composer |
| 10 | Keyboard interaction | PENDING | PENDING | PENDING | Inputs remain visible above virtual keyboard |
| 11 | PWA installation | PENDING | PENDING | PENDING | PNG icon `192/512`/`180`, splash, `standalone` mode |
| 12 | Logout and privacy | PENDING | PENDING | PENDING | Back button after logout shows no private data |
| 13 | Back button behaviour | PENDING | PENDING | PENDING | Gesture back / Safari swipe back / modal dismissal |
| 14 | Session expiration | PENDING | PENDING | PENDING | Clean redirect to login, no crash/blank screen |
| 15 | App reopening | PENDING | PENDING | PENDING | Reopen from Home Screen; offline shows `/offline` safely |
