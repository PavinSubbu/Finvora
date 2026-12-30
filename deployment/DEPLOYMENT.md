# Deployment Guide (Neon PostgreSQL + Render Free Tier)

Root-level files required by hosting platforms (`Dockerfile`, `render.yaml`, `Procfile`, `wsgi.py`, `requirements.txt`, `requirements-ocr.txt`, `.python-version`, `.env.example`) remain at the repository root. Supporting Gunicorn config lives at `config/gunicorn.conf.py`.

## Build & Start Commands
- **Docker build:** `docker build -t astrafinance-ai:release .`
- **Container CMD / Procfile:** `gunicorn -c config/gunicorn.conf.py wsgi:app`
- **Migrations (explicit, never on boot in prod):**
  `flask --app wsgi:app db upgrade head`

## Free-Tier Receipt Storage
Render free tier uses an ephemeral filesystem, so `render.yaml` sets `RECEIPT_PERSIST_FILES=false`. Local Tesseract OCR still processes uploads in memory and stores extracted text and metadata in Neon PostgreSQL without losing files on restart. Set `RECEIPT_PERSIST_FILES=true` only when attaching a persistent disk or volume mounted at `RECEIPT_STORAGE_DIR`.

## Required Production Environment Variables
| Variable | Notes |
| --- | --- |
| `SECRET_KEY` | Auto-generated in Render (`>=32` chars) |
| `DATABASE_URL` | Neon pooled URI (`?sslmode=require`) |
| `APP_BASE_URL` | `https://<your-app>.onrender.com` |
| `MAIL_BACKEND` | `resend` (default), `smtp`, or `none` |
| `MAIL_FROM` / `RESEND_API_KEY` | Needed for live password reset emails via Resend |
| `RECEIPT_PERSIST_FILES` | `"false"` on free-tier ephemeral hosts |

## Post-Deploy Verification
```bash
curl -fsS https://<your-app>.onrender.com/healthz
curl -fsS https://<your-app>.onrender.com/readyz
```
