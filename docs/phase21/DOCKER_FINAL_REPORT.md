# Docker Final Report — Phase 21

**Verified Release Image (`pypdfium2`):** **`finvora:phase21-beta`** (`2e8706aad21e`, **`204.8 MiB`**)  
**Rollback Image (`pymupdf`):** `finvora:phase20_1-test` (`572b55b3faf5`, `318,327,582 B` ≈ `303.6 MiB`)  
**Source Note:** Both `14/0` host runtime verification runs below were executed by the user on the Ubuntu host and supplied to Phase 21 (**user-provided host verification results**, not new agent executions).

## Side-by-Side Verified Host Results
| Check | Phase 20.1 (`finvora:phase20_1-test`) | Phase 21 (`finvora:phase21-beta`) | Change / Note | Status |
| --- | --- | --- | --- | :---: |
| Image ID | `572b55b3faf5` | **`2e8706aad21e`** | Rebuilt after `pypdfium2` migration | **PASS** |
| Image size | `318,327,582 B` (~`303.6 MiB`) | **`204.8 MiB`** | **-98.8 MiB (~-32.5%)** | **PASS** |
| Python / PostgreSQL / head | `3.12.16` / `18.7` / `0010_guest_demo_mode` | `3.12.16` / `18.7` / `0010_guest_demo_mode` | Unchanged schema head | **PASS** |
| Overall result | `14 passed, 0 failed` | **`14 passed, 0 failed`** | Zero failures | **PASS** |
| Startup time | `2s` | **`2s`** | Unchanged | **PASS** |
| Idle cgroup memory | `123.08 MB` | **`106.22 MB`** | **-16.86 MB (-13.7%)** | **PASS** |
| Peak cgroup memory (`512 MB` cap) | `348.50 MB` | **`340.55 MB`** | **-7.95 MB** (`< 400 MB` headroom) | **PASS** |
| `OOMKilled` | `false` | **`false`** | Zero OOM events | **PASS** |
| 8 concurrent requests | `8/8` in `140.5 ms` | **`8/8` in `433.3 ms`** | **+292.8 ms observed** *(see note)* | **PASS** |
| English OCR confidence | `95.6%` | **`95.2%`** | Parity | **PASS** |
| Tamil OCR engine invocation | PASS | **PASS** | Engine invoked cleanly | **PASS** |
| PDF processing confidence | `95.8%` | **`96%`** | **+0.2% (`pypdfium2`)** | **PASS** |
| Application error logs | `0` | **`0`** | Clean logs | **PASS** |
| Graceful shutdown (SIGTERM) | `0.65 s` | **`0.79 s`** | **+0.14 s observed** *(see note)* | **PASS** |
| Temporary resource cleanup | Successful | **Successful** | Clean teardown | **PASS** |

## Observed Latency Note (No Established Regression Claimed)
Two timing metrics were higher in the single `finvora:phase21-beta` host run compared with the single `finvora:phase20_1-test` host run:
- **8 concurrent requests:** `140.5 ms` → **`433.3 ms`** (`+292.8 ms`)
- **Graceful shutdown:** `0.65 s` → **`0.79 s`** (`+0.14 s`)

Because these are single-shot measurements on a shared development laptop without repeated warmup/median runs, **no performance regression is claimed**. Both remain well within acceptable operational limits (`< 500 ms` burst, `< 1 s` shutdown). Monitor request latency during controlled beta testing or run repeated host samples if investigating further.

**Blocker Status:** **`B21-01` — RESOLVED** (`finvora:phase21-beta` passed `14/0` on Ubuntu host).
