# Finvora

**Your Money. Your Intelligence.**

A production-ready, privacy-first personal finance platform built with **Flask**, **SQLAlchemy**, **PostgreSQL (Neon)**, **local Tesseract OCR**, and **ASTRA** (a local-first AI finance assistant powered by Ollama with deterministic offline fallback).

> Modular Flask personal finance platform with local-first AI, offline Tesseract OCR, and Neon PostgreSQL + Docker + Render deployment configuration.

---

## Features

- **Multi-user Authentication & Security:** Werkzeug `scrypt` password hashing, Flask-Login sessions with session versioning, remember-me cookies, DB-backed rate limiting, CSRF protection, password reset (Resend HTTPS API or SMTP), change password, logout-all-devices, strict per-user isolation, and hardened HTTP security headers.
- **Core Personal Finance:** Expenses, budgets (Decimal math, overall & per-category bands), income & recurring income schedules, savings goals with contribution/withdrawal ledgers, debt/EMI management (including revolving credit cards), EMI calculator, Debt Snowball/Avalanche repayment planner, reminders & payment calendar, and interactive Chart.js analytics (including Indian Financial Year April–March).
- **Finvora AI Assistant (`/astra` & `/astra/insights`):** Local Ollama streaming chat (`qwen3:4b` default) with automatic deterministic offline rules fallback, English/Tamil/Tanglish parsing, exact Decimal financial answers, preview-before-write transaction confirmation, smart conversation memory, quick slash commands, spending forecasts, anomaly review, financial health scoring, smart alerts, and optional local-only voice STT/TTS. Cloud AI is disabled by default.
- **Local Receipt Scanner & OCR (`/receipts`):** Offline Tesseract OCR (`eng`, `tam`, `eng+tam`) with mobile camera capture, magic-byte validation, preprocessing/deskew, duplicate detection, editable preview-before-save, 10 MB image / 15 MB PDF limits, and `RECEIPT_PERSIST_FILES` toggle for ephemeral free-tier hosts.
- **Bank Statement Import (`/statements`):** Indian (HDFC, ICICI, SBI, Axis, Kotak) and generic CSV (10 MB) + text-based PDF (15 MB) import with automatic expense/income/transfer classification, duplicate flagging, and atomic confirm/rollback.
- **Recurring Transactions (`/recurring`):** Detects repeated monthly bills and subscriptions with confirm/dismiss persistence and duplicate-safe reminder creation.
- **Exports & PWA:** CSV, ReportLab PDF (bundled DejaVu fonts for `₹`), zero-dependency OOXML Excel (`.xlsx`) with formula-injection neutralization, plus installable PWA manifest and safe `/sw.js` that never caches private financial data or API responses.
- **Operations & Probes:** `/healthz` (DB connectivity) and `/readyz` (DB, Alembic schema, local OCR status, `receipt_persist_files`, `cloud_ocr: false`).

---

## Tech Stack

- **Backend:** Python 3.12+ (local dev tested on 3.14; Docker targets `python:3.12-slim`), Flask 3.1, Flask-SQLAlchemy, Flask-Login, Flask-Migrate / Alembic, Flask-WTF, Gunicorn (`gthread`)
- **Database:** PostgreSQL (Neon free tier, `psycopg[binary]`) in production; SQLite for local dev/testing
- **OCR / PDF / Data:** Tesseract 5 (`eng`, `tam`), `pytesseract`, Pillow, OpenCV headless, PyMuPDF, ReportLab, custom zero-dependency `.xlsx` writer
- **Frontend:** Jinja2, Bootstrap 5, Bootstrap Icons, Chart.js, vanilla CSP-safe JavaScript
- **Deployment:** Docker, Render Blueprint (`render.yaml`), Neon PostgreSQL

---

## Architecture

```mermaid
flowchart TD
    Entry["wsgi.py / Gunicorn"] --> Factory["app.create_app()"]
    Factory --> Config["config/settings.py"]
    Factory --> Ext["app/extensions.py"]
    Factory --> Routes["app/routes/*"]
    Routes --> Services["app/services/*"]
    Routes --> AI["app/ai/*"]
    Routes --> Receipts["app/receipts/*"]
    Routes --> Statements["app/statements/*"]
    Services --> Models["app/models/*"]
    AI --> Services
    AI --> Models
    Receipts --> Models
    Statements --> Models
    Models --> Ext
    Ext --> DB[("PostgreSQL (Neon) / SQLite")]
```

---

## Folder Structure

```text
.
├── app/
│   ├── __init__.py          # create_app() Flask factory
│   ├── extensions.py        # db, migrate, login_manager, csrf
│   ├── models/              # constants, user, finance, ai, imports
│   ├── routes/              # core, phase9, astra, astra_insights, receipts, statements, recurring
│   ├── services/            # analytics, finance, planning, portfolio, reporting, xlsx_export
│   ├── ai/                  # Finvora AI providers, parsers, intelligence, voice
│   ├── receipts/            # local Tesseract OCR pipeline & storage
│   ├── statements/          # CSV/PDF bank statement parser & service
│   ├── utils/               # database, security
│   ├── templates/           # Jinja2 templates
│   └── static/              # css, js, fonts, icons, images, manifest, sw.js
├── config/
│   ├── settings.py          # env-backed Flask configuration
│   └── gunicorn.conf.py     # low-memory gthread Gunicorn config
├── migrations/              # Alembic revisions (0001–0009)
├── scripts/                 # dev_seed, manage_owner, migrate_sqlite_to_postgres, *_local.sh
├── tests/                   # automated Phase 6–13 regression suites
├── docs/
│   ├── architecture/        # architecture overview
│   └── screenshots/         # demo screenshots (none committed yet)
├── deployment/              # deployment guide
├── Dockerfile
├── Procfile
├── render.yaml
├── requirements.txt
├── requirements-ocr.txt
├── wsgi.py
├── .env.example
├── .gitignore
├── .dockerignore
└── .python-version
```

---

## Local Setup

```bash
# 1. Create and activate virtual environment
python3 -m venv .venv
source .venv/bin/activate

# 2. Install dependencies (requirements-ocr.txt is optional for OCR/PDF)
pip install -r requirements.txt
pip install -r requirements-ocr.txt

# 3. Copy env template (never commit .env)
cp .env.example .env

# 4. Run against an isolated local SQLite DB (preserves expenses.db)
export DATABASE_URL="sqlite:////tmp/finvora-dev.db"
export DB_AUTO_CREATE=false
flask --app wsgi:app db upgrade head
python3 wsgi.py
```

Or use the included safe local lifecycle scripts from the project root:

```bash
./scripts/start_local.sh
./scripts/local_status.sh
./scripts/stop_local.sh
```

---

## Environment Variables

See [`.env.example`](.env.example) for the complete list. Key variables:

| Variable | Description |
| --- | --- |
| `APP_ENV` | `development` or `production` |
| `FLASK_DEBUG` | `true` locally; must be `false` in production |
| `SECRET_KEY` | Strong random key (`>=32` chars in production) |
| `DATABASE_URL` | Leave empty for local SQLite; Neon **pooled** PostgreSQL URI with `?sslmode=require` in production |
| `APP_BASE_URL` | Public URL used for password reset links |
| `MAIL_BACKEND` | `none` (default on initial Render deploy), `resend`, or `smtp`. With `none`, registration/login work normally and password recovery is gracefully disabled. |
| `MAIL_FROM` / `RESEND_API_KEY` | Required for live Resend password-reset emails |
| `RECEIPT_OCR_ENABLED` | Enable/disable local Tesseract OCR (`true` default) |
| `RECEIPT_PERSIST_FILES` | `true` locally/with disk; `false` on ephemeral free hosts (Render) |
| `AI_PROVIDER` | `ollama` (local) or `rules` (deterministic offline) |
| `AI_CLOUD_ENABLED` | `false` by default; no financial data leaves the host |

---

## Guest Demo Mode & Onboarding

- **Login & Registration:** `/login` and `/register` offer three clear actions: **Sign In**, **Create Free Account**, and **Try Live Demo**.
- **Passwordless Live Demo (`/demo`):** Creates a dedicated, isolated 30-minute guest account (`is_guest=True`, non-shared) preloaded with 3 months of realistic Indian sample data (₹50,000 monthly income; ₹12,000 rent, ₹6,000 food, ₹3,500 transport, ₹4,000 shopping, ₹2,500 utilities, ₹5,000 EMI), budgets, savings goals, an active loan, reminders, and 2 sample OCR receipts.
- **Safety Limits:** Real file uploads (receipts & bank statements), external/Ollama AI calls, password changes, and account security endpoints are blocked for guest sessions. Finvora AI runs in deterministic offline rules mode with rate limits. Expired guest accounts are cleaned up automatically on requests without paid background workers.
- **Demo-to-Account Conversion (`/demo/convert`):** Guests can upgrade to a permanent registered account with an optional unchecked checkbox (`"Keep the transactions I added during this demo."`) that atomically transfers only visitor-created expenses/income (`is_demo_sample=False`), never sample data, and deletes/invalidates the guest session immediately.
- **New Registered Users:** Start with empty financial records and see a dismissible onboarding checklist on `/dashboard`.

---

## Database Migrations

```bash
flask --app wsgi:app db current
flask --app wsgi:app db upgrade head
flask --app wsgi:app db downgrade -1
```

Current Alembic head: `0010_guest_demo_mode` (reversible; compatible with SQLite and Neon PostgreSQL).

Production startup (`APP_ENV=production`) never runs `create_all()` automatically and rejects SQLite URLs or weak `SECRET_KEY` values.

---

## Testing

Run any suite from the repository root (isolated SQLite, preserves `expenses.db`):

```bash
python3 tests/phase8_test.py
python3 tests/phase8_multiuser_test.py
python3 tests/phase8_migration_test.py
python3 tests/phase9_test.py
python3 tests/phase9_migration_test.py
python3 tests/phase10b_test.py
python3 tests/phase10c_test.py
python3 tests/phase10d_test.py
python3 tests/phase10e_test.py
python3 tests/phase11_test.py
python3 tests/phase12_13_test.py
python3 tests/guest_demo_test.py
```

---

## Docker & Deployment (Neon + Render)

```bash
# Build image (requires Docker)
docker build -t finvora:release .

# Apply migrations explicitly on Neon PostgreSQL
export APP_ENV=production
export DATABASE_URL="postgresql://<user>:<pass>@<neon-pooler-host>/<db>?sslmode=require"
export SECRET_KEY="$(python3 -c 'import secrets; print(secrets.token_hex(32))')"
flask --app wsgi:app db upgrade head
```

For Render Blueprint deployment, connect the GitHub repository (Render reads `render.yaml`), fill `sync: false` environment variables, trigger the manual deploy (`autoDeploy: false`), and verify:

```bash
curl -fsS https://<your-app>.onrender.com/healthz
curl -fsS https://<your-app>.onrender.com/readyz
```

See [`deployment/DEPLOYMENT.md`](deployment/DEPLOYMENT.md) and [`docs/architecture/OVERVIEW.md`](docs/architecture/OVERVIEW.md) for details.

---

## Known Limitations

- **Ephemeral disk on Render free tier:** `RECEIPT_PERSIST_FILES` is set to `false` in `render.yaml`, so receipt OCR runs in memory and extracted fields are stored in PostgreSQL without retaining uploaded image files. Attach a persistent disk/volume to enable stored receipt previews and rescans.
- **Image size & RAM:** `pymupdf==2.3` pulls transitive ML/layout dependencies (`onnxruntime`, `networkx`, `numpy`); monitor free-tier 512 MB RAM during heavy PDF/OCR workloads.
- **Local voice & Ollama:** Optional STT/TTS binaries (`whisper`/`vosk`/`piper`) and Ollama are not bundled in the Docker image; voice endpoints return `503` gracefully and Finvora AI falls back to deterministic offline rules.
- **Pending external checks:** Docker image build, Playwright browser screenshots (`docs/screenshots/`), and live staging Neon PostgreSQL execution have not been run in this offline environment.
