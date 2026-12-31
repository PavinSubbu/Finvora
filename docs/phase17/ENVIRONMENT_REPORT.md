# Environment Report — Finvora 2.0 (Phase 17.9)

**Date:** 2026-12-31

| Component | Detected State | Notes |
| --- | --- | --- |
| Operating System | Ubuntu `26.04.1 LTS` (`resolute`) | Kernel `7.0.0-56-generic` |
| Architecture / CPU | `x86_64`, `8` cores | — |
| Memory | `14 GiB` total (`9.0 GiB` available, `4.0 GiB` swap) | Sufficient for dev/QA; constrain Ollama to `qwen3:4b` or smaller |
| Disk Space | `468G` total, `31G` used, `413G` free (`7%`) | Plenty of headroom |
| Python | `3.14.4` (`.venv`) | `pip 25.1.1`; `pip check` clean |
| Node.js / npm | `v26.15.0` / `11.21.3` | Used for `node --check` & local `axe-core@4.10.2` |
| Playwright | `1.66.1` | Chromium `1260`, Firefox `1589`, WebKit `2413` cached |
| WebKit OS libs | **MISSING** | Requires `sudo .venv/bin/playwright install-deps webkit` (`libevent-2.1-7t64`, `libavif16`, `libmanette-0.2-0`, `gstreamer1.0-libav`) |
| Docker | **NOT INSTALLED** | `docker` binary missing |
| PostgreSQL | **NOT INSTALLED** | `psql` / `postgres` missing |
| Tesseract OCR (system PATH) | **NOT INSTALLED** | Missing from `/usr/bin` |
| Tesseract OCR (bundled `.local`) | **AVAILABLE (`5.5.0`)** | `.local/tesseract/tesseract` with `eng`, `osd`, `tam` (auto-discovered by `app/receipts/config.py`) |
| Ollama CLI | **INSTALLED (`0.40.25`)** | `/usr/local/bin/ollama`; server not running; `~/.ollama/models` absent |

## Consolidated Administrator Commands (Ubuntu 26.04 LTS)
*(Run on a host with `sudo` privileges; never share your password.)*

```bash
# 1. WebKit system libraries
sudo .venv/bin/playwright install-deps webkit

# 2. Docker engine (container build & in-container Tesseract OCR test)
sudo apt-get update && sudo apt-get install -y docker.io

# 3. Local PostgreSQL (for isolated tests/phase6_postgres_test.py)
sudo apt-get update && sudo apt-get install -y postgresql postgresql-client
sudo systemctl start postgresql

# 4. Optional native system Tesseract (not needed when running bundled .local/tesseract or Docker)
sudo apt-get install -y tesseract-ocr tesseract-ocr-eng tesseract-ocr-tam
```
