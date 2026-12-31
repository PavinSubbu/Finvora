# Infrastructure Verification Status — Finvora 2.0 (Phase 18.11)

| Gate | Status | Notes |
| --- | --- | --- |
| Chromium (online & CDN-blocked) | **VERIFIED** | `0` console/page errors, `0` overflows, `0` `axe-core` violations, SW `v7` active |
| Firefox (online & CDN-blocked) | **VERIFIED** | `0` cold-load errors, `0` JS/page errors |
| Bundled Tesseract `5.5.0` OCR | **VERIFIED** (`eng`, `osd`, `tam`) | `11/11` synthetic matrix incl. `0°/90°/180°/270°`; `0.011 ms` cached status |
| WebKit browser suite | **BLOCKED** | Missing OS libraries (`libevent-2.1-7t64`, `libavif16`, `libmanette-0.2-0`, `gstreamer1.0-libav`) |
| Docker image build & container OCR | **BLOCKED** | `docker` binary not installed |
| Local PostgreSQL (`tests/phase6_postgres_test.py`) | **BLOCKED** | `psql` / PostgreSQL server not installed |
| Neon staging branch migration | **BLOCKED** | No staging branch credentials configured; production DB untouched |
| Live Ollama LLM tests | **BLOCKED** | CLI `0.40.25` installed, server inactive, `~/.ollama/models` absent |
| Physical mobile device PWA | **NOT TESTED** | See `docs/phase17/REAL_DEVICE_TEST_CHECKLIST.md` |
| Lighthouse CLI audit | **NOT TESTED** | CLI not installed in environment |

## Consolidated Administrator Commands (Ubuntu 26.04 LTS)
```bash
# Enables WebKit QA
sudo .venv/bin/playwright install-deps webkit

# Enables Docker image build + container OCR + isolated Postgres container
sudo apt-get update && sudo apt-get install -y docker.io postgresql postgresql-client
sudo systemctl start postgresql

# Optional native system Tesseract (bundled .local/tesseract/tesseract 5.5.0 already works locally)
sudo apt-get install -y tesseract-ocr tesseract-ocr-eng tesseract-ocr-tam
```
