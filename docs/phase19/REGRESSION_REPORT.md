# Complete Regression Report — Phase 19.9

**Date:** 2026-12-31 | **Checkpoint:** `e08c9ac` + `app/routes/astra.py:709` `_is_builtin_provider()` fix  
**Result:** **`19/19` runnable suites exited `0` — `2,865 passed, 0 failed, 0 skipped`** *(including live Ollama tests!)*

## All 17 Core Suites
| Suite | Exit | Passed | Failed | Skipped |
| --- | ---: | ---: | ---: | ---: |
| `tests/phase8_test.py` | 0 | 271 | 0 | 0 |
| `tests/phase8_multiuser_test.py` | 0 | 130 | 0 | 0 |
| `tests/phase8_migration_test.py` | 0 | 53 | 0 | 0 |
| `tests/phase9_test.py` | 0 | 693 | 0 | 0 |
| `tests/phase9_migration_test.py` | 0 | 61 | 0 | 0 |
| `tests/phase10a_test.py` *(with live Ollama enabled)* | 0 | **163** | 0 | **0** |
| `tests/phase10b_test.py` | 0 | 236 | 0 | 0 |
| `tests/phase10c_test.py` | 0 | 253 | 0 | 0 |
| `tests/phase10d_test.py` | 0 | 251 | 0 | 0 |
| `tests/phase10e_test.py` | 0 | 205 | 0 | 0 |
| `tests/phase11_test.py` | 0 | 117 | 0 | 0 |
| `tests/phase12_13_test.py` | 0 | 58 | 0 | 0 |
| `tests/guest_demo_test.py` | 0 | 59 | 0 | 0 |
| `tests/phase14_test.py` | 0 | 85 | 0 | 0 |
| `tests/phase16_test.py` | 0 | 61 | 0 | 0 |
| `tests/phase16_2_test.py` | 0 | 50 | 0 | 0 |
| `tests/phase18_test.py` | 0 | 33 | 0 | 0 |
| **Core Subtotal** | **17/17** | **2,779** | **0** | **0** |

## Live Local Ollama Suites (`qwen3:4b`)
| Suite | Exit | Passed | Failed | Skipped |
| --- | ---: | ---: | ---: | ---: |
| `tests/phase10b_ollama_test.py` | 0 | **26** | 0 | 0 |
| `tests/phase10e_ollama_test.py` *(post-fix)* | 0 | **60** | 0 | 0 |
| **Grand Total** | **19/19** | **2,865** | **0** | **0** |

## Not Passed / Blocked External Suites
- `tests/phase6_postgres_test.py`: Timed out at `300s` against remote Neon staging (`597.7 ms` RTT); re-run against local PG `18.7` once role `pavin` is created. Orphaned schemas dropped cleanly.
- **Note on Phase 19 code change:** Only `app/routes/astra.py:709` was modified (fixing `_is_builtin_provider()` prefix check from `"ai."` to `("app.ai.", "ai.")`). All 17 core suites + both live Ollama suites passed after this change.
