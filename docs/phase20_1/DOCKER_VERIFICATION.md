# Docker Verification Report — Phase 20.1 (User-Provided Host Results)

**Status:** **VERIFIED (user-provided actual Ubuntu host execution)**  
**Source Note:** The runtime results below were executed directly on the user's Ubuntu host via `./scripts/finvora_docker_final_test.sh` and supplied to Phase 21 — they are recorded as **user-provided host verification results**, not new agent executions.

## Verified Image & Container Results (`14 passed, 0 failed`)
| Check | Verified Value | Status |
| --- | --- | :---: |
| Image tag / ID | `finvora:phase20_1-test` (`572b55b3faf5`) | **PASS** |
| Python runtime | `3.12.16` (`python:3.12-slim`) | **PASS** |
| PostgreSQL container | `18.7` (disposable ephemeral) | **PASS** |
| Migration head | `0010_guest_demo_mode` (`3.43s`) | **PASS** |
| Runtime user / secret check | `appuser` (UID `1000`), `/app/.env` absent | **PASS** |
| Gunicorn startup & `/healthz` | `2s` | **PASS** |
| Eight concurrent requests | `8/8` HTTP `200` in `140.5 ms` | **PASS** |
| Idle cgroup memory | **`123.08 MB`** | **PASS** |
| Peak cgroup memory (`512 MB` cap) | **`348.50 MB`** (`< 400 MB` headroom!) | **PASS** |
| `OOMKilled` status | `false` | **PASS** |
| English OCR confidence | `95.6%` | **PASS** |
| Tamil OCR engine invocation | Invoked successfully (`tam` pack) | **PASS** |
| Digital PDF confidence | `95.8%` | **PASS** |
| Application error logs | `0` | **PASS** |
| Graceful SIGTERM shutdown | `0.65s` | **PASS** |
| Temporary resource cleanup | All created resources removed cleanly | **PASS** |

## Follow-Up Noted (`/healthz` DB Label)
`/healthz` previously returned `"PostgreSQL (Neon)"` for any PostgreSQL URI. **Fixed in Phase 21.1** (`app/utils/database.py:get_database_backend_label()`): returns `"PostgreSQL (Neon)"` only for `neon.tech` hosts and `"PostgreSQL"` for standard/local PostgreSQL (never leaks hostnames or credentials).

## Blocker Disposition
- **`B20.1-01`:** **RESOLVED** *(user-provided host verification; will re-run after Phase 21.2 PDF library migration if `requirements-ocr.txt` changes)*.
