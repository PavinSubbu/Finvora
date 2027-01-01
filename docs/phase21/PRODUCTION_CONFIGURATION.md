# Production Configuration Audit — Phase 21.3

**Status:** **VERIFIED**

| Requirement | Config Location | Value / Behavior | Status |
| --- | --- | --- | :---: |
| Debug disabled | `render.yaml`, `Dockerfile`, `wsgi.py` | `APP_ENV=production`, `FLASK_DEBUG=false` | **PASS** |
| Strong `SECRET_KEY` | `config/settings.py` | Fails fast if empty, `<32` chars, or placeholder | **PASS** |
| Secure cookies / HTTPS | `config/settings.py` | `HttpOnly`, `SameSite=Lax`, `Secure`, `PREFERRED_URL_SCHEME=https` | **PASS** |
| Reject SQLite in prod | `app/utils/database.py` | Requires `postgres://`/`postgresql://` | **PASS** |
| Accurate `/healthz` DB label | `app/utils/database.py` *(Phase 21.1 fix)* | `"PostgreSQL (Neon)"` only for `neon.tech`; `"PostgreSQL"` otherwise | **PASS** |
| DB SSL & pooling | `app/utils/database.py` | Auto `sslmode=require` on Neon, `pool_pre_ping=True`, `pool_recycle=300` | **PASS** |
| No auto-create / demo seed | `render.yaml` *(explicitly pinned Phase 21.3)* | `DB_AUTO_CREATE=false`, `SEED_DEMO_DATA=false` | **PASS** |
| Gunicorn low-memory profile | `config/gunicorn.conf.py` | `1` worker, `4` `gthread`, `max_requests=500`, `timeout=120`, `graceful_timeout=30` | **PASS** |
| Static gzip (BREACH-safe) | `app/routes/core.py` | Static CSS/JS/SVG/manifest only; never dynamic HTML/CSRF | **PASS** |
| Crawler protection | `app/routes/core.py` | `/robots.txt` disallows all private routes | **PASS** |
| AI fallback (no localhost dep) | `render.yaml` | `AI_ENABLED=false`, `AI_PROVIDER=rules`, `AI_CLOUD_ENABLED=false` | **PASS** |
| OCR / upload safety | `render.yaml`, `Dockerfile` | `RECEIPT_PERSIST_FILES=false`, `10 MB` img / `15 MB` PDF, `pypdfium2` | **PASS** |
| Non-root container | `Dockerfile` | `USER appuser` (UID `1000`), `chmod 700 /var/data/receipts` | **PASS** |
| Manual rollout control | `render.yaml` | `autoDeploy: false`, `healthCheckPath: /readyz` | **PASS** |
| Zero secrets committed | `.dockerignore`, `.gitignore` | `.env` excluded; never copied into image | **PASS** |
