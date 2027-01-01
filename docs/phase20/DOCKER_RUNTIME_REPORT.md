# Docker & Production Runtime Report — Phase 20.1

**Status:** **BLOCKED (host Docker daemon/group access)** — static configuration, Python `3.12` compatibility, and host Gunicorn runtime verified.

## What Was Verified
- **Python `3.12-slim` syntax compatibility:** All **`119`** Python source files parse cleanly under Python 3.12 AST grammar (`0` syntax errors).
- **Dockerfile audit (`Dockerfile`):**
  - Base image: `python:3.12-slim`
  - Installs minimal OCR runtime: `tesseract-ocr`, `tesseract-ocr-eng`, `tesseract-ocr-tam`, `libglib2.0-0`, `libgomp1`, `curl`; clears `/var/lib/apt/lists/*`.
  - Uses `--no-cache-dir` for `pip install`.
  - Executes as non-root user **`appuser`** (`--shell /usr/sbin/nologin`).
  - Private receipt directory `/var/data/receipts` with `chmod 700`.
  - Built-in `HEALTHCHECK` against `/healthz`.
  - Production flags baked in: `APP_ENV=production`, `FLASK_DEBUG=false`, `AI_CLOUD_ENABLED=false`, `AI_CLOUD_FALLBACK=false`, `AI_CLOUD_OPT_IN=false`.
- **`.dockerignore` hygiene:** Excludes `.git`, `.venv`, `.env`, `.env.*` (keeps `.env.example`), `.local`, `*.db`/`*.sqlite*`, `receipts_storage`, `statements_storage`, `uploads`, `docs`, `scripts`, `tests`, `*.log`, `*.gguf`, `*.onnx`. No secrets embedded in build context.
- **Gunicorn config (`config/gunicorn.conf.py`):** `workers=1`, `threads=4`, `worker_class="gthread"`, `timeout=120`, `graceful_timeout=30`, `max_requests=500`, `max_requests_jitter=50`, `preload_app=False`.
- **Host Gunicorn runtime benchmark:** Verified live (`gunicorn -c config/gunicorn.conf.py wsgi:app`): peak RSS **`217.04 MB`** across idle, login, dashboard, paginated expenses, analytics, reports+CSV, receipts, 8 concurrent requests (`8/8` HTTP 200), and guest demo; graceful SIGTERM shutdown in **`766.6 ms`** (see [MEMORY_BENCHMARKS.md](MEMORY_BENCHMARKS.md)).

## Blocker (Minimum Required Action)
Docker CLI `29.1.3` is installed, but `/var/run/docker.sock` is unavailable inside the execution environment and `pavin` lacks `docker` group membership (Phase 19 baseline). Rootless Docker tools (`dockerd-rootless-setuptool.sh`, `rootlesskit`, `slirp4netns`) are not installed.

No group memberships, socket permissions, or privileged host settings were modified.

**To complete container verification on a Docker-enabled host:**
```bash
sudo usermod -aG docker "$USER"  # log out and back in
docker build -t finvora:phase20-test .
docker run --rm -p 5000:5000 --memory=512m \
  -e APP_ENV=production \
  -e FLASK_DEBUG=false \
  -e SECRET_KEY="$(python3 -c 'import secrets; print(secrets.token_hex(32))')" \
  -e DATABASE_URL="postgresql://<disposable-local-db>" \
  finvora:phase20-test
```
Measure actual cgroup container memory (`docker stats --no-stream`) and run the OCR matrix inside the container.
