# Phase 15 Browser Compatibility & Responsive Report

## Browser Matrix

| Browser | Version | Launch | Core Flows | Downloads (CSV/XLSX/PDF) | Overflow (`360px–1920px`) | `320x640` | Console Errors |
| --- | --- | --- | --- | --- | --- | --- | ---: |
| **Chromium** | Playwright 1.66.1 (Chrome for Testing 161) | PASS | 15/15 PASS | PASS (consecutive, no refresh) | 0px (all 13 viewports) | `2px` (`322px`) | 0 |
| **Firefox** | Playwright 1.66.1 | PASS | 14/14 PASS | PASS (consecutive, no refresh) | 0px (tested matrix) | `2px` (`322px`) | 2 (`sw.js` SVG icon intercept on cold `/login`) |
| **WebKit** | Playwright 1.66.1 (v2413 downloaded) | BLOCKED | BLOCKED | BLOCKED | BLOCKED | BLOCKED | Missing OS libs: `libevent-2.1-7t64`, `libavif16`, `libmanette-0.2-0`, `gstreamer1.0-libav` |

## Responsive Viewport Matrix (Chromium)

Tested across all **14 viewports**: `320x640`, `360x740`, `375x812`, `390x844`, `412x915`, `430x932`, `768x1024`, `820x1180`, `844x390` (landscape), `1024x768`, `1280x720`, `1366x768`, `1440x900`, `1920x1080` on `dashboard`, `insights`, `reports`, `profile`, `settings`, `savings`, `income`, and `calendar`.

| Width | Page Overflow | Header Overflow | Notes |
| --- | --- | --- | --- |
| `320x640` | `2px` (`scrollWidth: 322`) | `0px` | Minor 2px horizontal overflow on Chromium & Firefox |
| `360x740` | `0px` | `0px` | Clean |
| `375x812` | `0px` | `0px` | Profile/Settings long email wrapped cleanly |
| `390x844` | `0px` | `0px` | Clean mobile layout & bottom nav |
| `412x915` | `0px` | `0px` | Clean |
| `430x932` | `0px` | `0px` | Clean |
| `768x1024` | `0px` | `0px` | Clean tablet layout |
| `820x1180` | `0px` | `0px` | Clean |
| `844x390` (landscape) | `0px` | `0px` | Clean |
| `1024x768` | `0px` | `0px` | Previously reported tablet header overflow confirmed fixed |
| `1280x720` | `0px` | `0px` | Clean (sidebar scrolls cleanly to Sign Out) |
| `1366x768` | `0px` | `0px` | Clean |
| `1440x900` | `0px` | `0px` | Primary KPI cards show full Indian currency values without ellipsis |
| `1920x1080` | `0px` | `0px` | Clean |

## WebKit Unblock Command (On Host with `sudo`)

```bash
sudo .venv/bin/playwright install-deps webkit
.venv/bin/python /home/pavin/.gemini/antigravity-cli/brain/a160a093-44eb-4116-a2dc-cd6468ccd5c6/scratch/phase15_browser_qa.py
```
