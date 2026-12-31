# Docker Build & Container Test Report — Finvora 2.0 (Phase 17.13)

**Status:** **`BLOCKED`** *(Docker binary/daemon is not installed in this environment).*

## Static Audit of `Dockerfile` & `.dockerignore`
- **Base image:** `python:3.12-slim` (smaller than full image; Python 3.14 local vs 3.12 container parity untested until built).
- **System packages:** `tesseract-ocr`, `tesseract-ocr-eng`, `tesseract-ocr-tam`, `libglib2.0-0`, `libgomp1`, `curl` with `--no-install-recommends` and apt cache cleanup ✅.
- **Security hardening:**
  - Runs as non-root `appuser` (`useradd --create-home --shell /usr/sbin/nologin appuser`) ✅.
  - Private receipt directory `/var/data/receipts` with `chmod 700` ✅.
  - `FLASK_DEBUG=false`, `AI_CLOUD_ENABLED=false`, `AI_CLOUD_FALLBACK=false`, `AI_CLOUD_OPT_IN=false` ✅.
- **Healthcheck:** `curl -fsS http://127.0.0.1:${PORT:-5000}/healthz || exit 1` ✅.
- **Entrypoint:** `gunicorn -c config/gunicorn.conf.py wsgi:app` ✅.
- **`.dockerignore` review:** Excludes `.git`, `.venv`, `.env`, `.env.*` (except `.env.example`), `.local`, `*.db*`, `*.sqlite*`, `backups`, `instance`, `receipts_storage`, `statements_storage`, `uploads`, `docs`, `scripts`, `tests`, `*.md` (except `README.md`), `*.sh`, `*.log`, `*.gguf`, `*.onnx` ✅. No credentials, private DBs, or QA WebM recordings enter the build context.
- **Minor observation:** `render.yaml` overrides `RECEIPT_STORAGE_DIR` to `/tmp/finvora-receipts` (ephemeral free tier) while `Dockerfile` defaults to `/var/data/receipts` — consistent and intentional. Also `pip install --no-cache-dir --upgrade pip` uses latest pip unpinned (minor reproducibility note).

## Commands to Execute Once Docker Is Installed
```bash
sudo apt-get update && sudo apt-get install -y docker.io
sudo docker build -t finvora:release .
sudo docker run --rm -e APP_ENV=development -e SECRET_KEY=container-test-secret-0123456789abcdef \
  -e DATABASE_URL=sqlite:////tmp/container-qa.db -e DB_AUTO_CREATE=false \
  finvora:release sh -c "tesseract --list-langs && flask --app wsgi:app db upgrade head && curl -fsS http://127.0.0.1:5000/healthz || true"
```
