# Self-Hosted Vendor Assets & Licenses

All third-party runtime frontend libraries self-hosted under `app/static/vendor/` are version-pinned and licensed under the MIT License:

| Library | Version | Source | License |
| --- | --- | --- | --- |
| Bootstrap CSS & JS bundle | `5.3.3` | `cdn.jsdelivr.net/npm/bootstrap@5.3.3` | MIT |
| Bootstrap Icons CSS & WOFF2 | `1.11.3` | `cdn.jsdelivr.net/npm/bootstrap-icons@1.11.3` | MIT |
| Chart.js UMD | `4.4.4` | `cdn.jsdelivr.net/npm/chart.js@4.4.4` | MIT |

Self-hosting these assets removes critical external CDN dependencies so Finvora renders and functions reliably even when external CDNs are unreachable.
