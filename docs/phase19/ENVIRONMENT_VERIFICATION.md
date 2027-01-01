# Environment Verification Report — Phase 19.2

**Date:** 2026-12-31 | **Host:** `/home/pavin/AstraFinance-AI` | **Branch:** `feature/finvora-2-premium-redesign`

| Component | Detected Version / State | Operational Status | Notes |
| --- | --- | --- | --- |
| Ubuntu | `Ubuntu 26.04.1 LTS (resolute)` | **VERIFIED** | Host OS |
| Python `.venv` | `Python 3.14.4` (`.venv/bin/python`) | **VERIFIED** | Active virtual environment |
| Docker CLI | `Docker version 29.1.3` | **VERIFIED** | Installed |
| Docker daemon | `systemctl is-active docker` → `active` | **VERIFIED** | Socket `/var/run/docker.sock` (`root:docker`, `0660`) |
| Docker permissions | `uid=1000(pavin)` not in `docker` (`115`) | **BLOCKED** | `permission denied while trying to connect to the docker API` |
| PostgreSQL server | `PostgreSQL 18.7`, `systemctl is-active` → `active` | **VERIFIED** | `/var/run/postgresql:5432 - accepting connections`; TCP `127.0.0.1:5432` |
| PostgreSQL client | `psql (PostgreSQL) 18.7` | **VERIFIED** | Installed |
| Local PG role access | `psql -l` → `FATAL: role "pavin" does not exist` | **BLOCKED** | No local role provisioned for `pavin` |
| Playwright | `1.66.1` | **VERIFIED** | Python sync API operational |
| Chromium | `161.0.8219.4` | **VERIFIED** | Launches & passes full QA |
| Firefox | `162.0.1` | **VERIFIED** | Launches & passes full QA |
| WebKit | `27.2` | **VERIFIED** | Launches & passes `22/22` workflows |
| Bundled Tesseract | `5.5.0` (`.local/tesseract/tesseract`) | **VERIFIED** | Languages: `eng`, `osd`, `tam` (system `tesseract` not in `PATH`) |
| Ollama | `0.40.25`, `active`, `127.0.0.1:11434` | **VERIFIED** | Local model installed: `qwen3:4b` (`2.5 GB`) |
| Node.js / npm | `v26.15.0` / `11.21.3` | **VERIFIED** | Installed |
| Lighthouse CLI | Not installed globally | **BLOCKED** | Used Playwright PerformanceObserver lab audit separately |
| Memory | `14 GiB` total, `11 GiB` available, `4.0 GiB` swap | **VERIFIED** | Healthy |
| Disk | `468G` total, `32G` used, `413G` free (`8%`) | **VERIFIED** | Healthy |

## Minimum Host Commands to Clear Remaining Permissions
```bash
# 1. Grant current user Docker socket access (start a new shell / log out & in afterward)
sudo usermod -aG docker "$USER"

# 2. Provision an isolated local PostgreSQL test role (do not use production DB)
sudo -u postgres createuser -s pavin
# OR minimal non-superuser test role:
# sudo -u postgres psql -c "CREATE ROLE finvora_test LOGIN CREATEDB PASSWORD '<strong-password>';"
```
*(Do not share sudo or database passwords in chat.)*
