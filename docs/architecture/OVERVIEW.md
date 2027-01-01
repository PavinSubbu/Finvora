# Finvora Architecture Overview

## Layered Package Design

Finvora follows a strict, acyclic Flask application-factory layout:

- **`config/`**: Centralized environment loading (`settings.py`), brand constants (`branding.py`), and Gunicorn runtime settings (`gunicorn.conf.py`).
- **`app/__init__.py`**: Side-effect-free `create_app(config_overrides=None)` factory.
- **`app/extensions.py`**: Unbound Flask extensions (`db`, `migrate`, `login_manager`, `csrf`) preventing circular imports.
- **`app/models/`**: SQLAlchemy ORM models split by domain (`constants`, `user`, `finance`, `ai`, `imports`), re-exported cleanly from `app/models/__init__.py`.
- **`app/utils/`**: Shared cross-cutting helpers (`database.py`, `security.py`, `orb_events.py`).
- **`app/services/`**: Business logic (`analytics`, `finance`, `planning`, `portfolio`, `reporting`, `xlsx_export`).
- **`app/ai/`**: Local-first Finvora AI assistant, deterministic financial parsers, insights, forecasts, alerts, memory, and optional local voice.
- **`app/receipts/`**: Local-only Tesseract OCR pipeline (`eng`, `tam`, `eng+tam`), validation, preprocessing, storage, and `RECEIPT_PERSIST_FILES` handling.
- **`app/statements/`**: Indian (HDFC, ICICI, SBI, Axis, Kotak) and generic CSV/PDF bank statement parser & atomic import service.
- **`app/routes/`**: Core routes (`core.py` registered via `register_core_routes(app)` to preserve exact endpoint names) and feature Blueprints (`phase9`, `astra`, `astra_insights`, `receipts`, `statements`, `recurring`).
- **`app/templates/` & `app/static/`**: Jinja2 templates, CSS, JS, bundled DejaVu fonts (for `₹` PDF rendering), PWA manifest, service worker, and icons.
- **`migrations/`**: Reversible Alembic revisions (`0001` through `0010_guest_demo_mode`), compatible with SQLite and PostgreSQL/Neon.
- **`scripts/`**: Local lifecycle (`start_local.sh`, `stop_local.sh`, `local_status.sh`), demo seeding (`dev_seed.py`), owner backfill (`manage_owner.py`), and SQLite-to-PostgreSQL migration (`migrate_sqlite_to_postgres.py`).

## Request & Dependency Flow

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

## Security Boundaries
- Production startup rejects missing/weak `SECRET_KEY` and non-PostgreSQL `DATABASE_URL`.
- Every financial query is strictly scoped to `current_user.id`.
- Global `MAX_CONTENT_LENGTH` is 1 MB; only `/receipts/api/scan` and `/statements/api/upload` accept 10 MB images/CSVs and 15 MB PDFs.
- Cloud AI and cloud OCR stay disabled by default (`AI_CLOUD_ENABLED=false`, `cloud_ocr: false`).
- Service worker (`/sw.js`) caches only public shell assets and never caches private financial routes or APIs.
