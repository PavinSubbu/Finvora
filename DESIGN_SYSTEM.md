# FINVORA 2.0 — Aurora Finance Design System

## Brand Identity
- **Name:** Finvora
- **Tagline:** Money in Motion
- **Design Language:** Aurora Finance (clean, calm, inclusive, liquid-glass elegance)
- **Signature Feature:** Interactive Living Orb (Canvas liquid-glass sphere reflecting real backend savings/cash-flow health)

## Core Color Tokens (Aurora Default — Light Mode)
| Token | Hex | Purpose |
| --- | --- | --- |
| `--fv-bg` | `#F8F9FC` | Primary canvas background |
| `--fv-surface` | `#FFFFFF` | Cards, navigation, sheets |
| `--fv-primary` | `#5645DA` | Primary buttons, active nav, key accents |
| `--fv-indigo` | `#635BFF` | Secondary aurora gradient stop |
| `--fv-mint` | `#52E5C2` | Liquid orb crest, positive flow accent |
| `--fv-peach` | `#FFAA89` | Expense mood pulse, warm aurora accent |
| `--fv-sky` | `#75CFFF` | Reflection highlight, secondary liquid wave |
| `--fv-text` | `#15182B` | Primary headings and body text |
| `--fv-text-muted` | `#4B5368` / `#60677A` | Secondary captions & labels (WCAG AA compliant) |
| `--fv-income` | `#087A58` | Income amounts & positive status |
| `--fv-expense` | `#BF4056` | Expense amounts & alert accents |
| `--fv-savings` | `#5141C4` | Savings progress & goal milestones |

## Typography
- **Headings:** `Plus Jakarta Sans` (700/800, tight `-0.025em` tracking)
- **Body / UI:** `Inter` (400/500/600)
- **Financial Amounts:** `Manrope` (700/800, `font-variant-numeric: tabular-nums lining-nums`)

## Six Customizable Themes (`data-finvora-theme`)
1. **Aurora** — Indigo (`#5645DA`) & Aqua Mint (`#52E5C2`)
2. **Ocean** — Deep Blue (`#0B63CE`) & Cyan (`#22D3EE`)
3. **Forest** — Emerald (`#0F766E`) & Sage (`#6EE7B7`)
4. **Sunset** — Coral (`#C2410C`) & Soft Peach (`#FFAA89`)
5. **Midnight** — Indigo (`#4338CA`) & Lavender (`#A78BFA`)
6. **Minimal** — Monochrome (`#1E293B`) & Slate (`#64748B`)

Every theme supports **Light**, **Dark**, and **System** modes with full WCAG 2.2 AA contrast targets.

## Radii, Elevation & Spacing
- Cards: `20px` radius, soft multi-layer shadow (`0 1px 2px rgba(21,24,43,0.04), 0 12px 32px rgba(86,69,218,0.06)`)
- Controls / Buttons: `12px` radius, `>=42px` desktop / `>=44px` mobile touch target
- Bottom Sheet / Modals: `24px` top radius, subtle backdrop blur
- Privacy Masking: toggling `[data-privacy-mode="true"]` replaces amounts with `••••••` cleanly without mutating DOM data
