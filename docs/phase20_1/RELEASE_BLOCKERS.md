# Release Blockers & Disposition — Phase 20.1 Final Host Verification

## Newly Resolved in Final Host Verification
- **`B20.1-04` (Lighthouse CLI):** **RESOLVED** — Official **`lighthouse@13.9.1`** executed on all 6 pages (mobile & desktop): **`Perf 98–100`**, **`A11y 97–100`**, **`BP 96`**, **`Public SEO 92`**! Added static-only gzip (`-86.6%` on Bootstrap CSS) & `/robots.txt`.
- **`B20.1-05` (Live Ollama skip):** **RESOLVED** — `phase10a_test.py` **`163/0/0`**, `phase10b_ollama_test.py` **`26/0/0`**, `phase10e_ollama_test.py` **`60/0/0`** (`0` skipped!).
- **PDF alternative prototype:** **BENCHMARKED** — `pypdfium2==5.16.1` (`BSD-3-Clause / Apache-2.0`) proved `-14.7%` faster & **`-70.7 MB` (`-45.4%`) lower RSS** than `pymupdf==2.3` with full EN/TA/render parity (kept `pymupdf` untouched pending dedicated swap PR).

## Remaining Release Blockers
| ID | Severity | Status | Host vs Agent | Required Action | Admin Access? | Blocks Beta? |
| --- | :---: | --- | --- | --- | :---: | :---: |
| `B20.1-01` | **P1** | **MANUAL RUN** | Host Docker `29.1.3` **AVAILABLE** (`sudo docker`) · Agent **BLOCKED** (`docker.sock` permission denied) | Run the 6 reviewed `sudo docker` commands in [DOCKER_VERIFICATION.md](DOCKER_VERIFICATION.md) to verify `python:3.12-slim` cgroup RSS `<512 MB` & in-container OCR. | Yes (`sudo`) | **Yes (soft gate before deploying container)** |
| `B20.1-02` | **P1** | **LEGAL / PR** | `pymupdf==2.3` (`AGPL-3.0`/commercial) still active in `.venv` | Migrate 2 call sites to benchmarked **`pypdfium2==5.16.1`** (`BSD-3-Clause/Apache-2.0`) in a dedicated PR + re-run `phase11`/`phase12_13`, OR obtain Artifex commercial license before commercial release. | No | **No** *(private beta)* · **Yes** *(commercial)* |
| `B20.1-03` | **P2** | **MANUAL TEST** | Physical phones unavailable to CLI | Complete 15-step [REAL_DEVICE_CHECKLIST.md](../phase20/REAL_DEVICE_CHECKLIST.md) on Android Chrome, Vivo V30 & iPhone Safari. | No | **Yes (soft gate)** |
