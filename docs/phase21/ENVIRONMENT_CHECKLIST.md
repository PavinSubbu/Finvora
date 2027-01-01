# Render Environment Variable Checklist — Phase 21.3

> **No secret values are stored or printed here.** Configure these in the Render Dashboard → Environment.

| Variable | Beta Value / Source | Required? | Notes |
| --- | --- | :---: | --- |
| `APP_ENV` | `production` | Yes | Enables strict checks, `Secure` cookies, HTTPS |
| `FLASK_DEBUG` | `false` | Yes | Must stay `false` |
| `SECRET_KEY` | Generate (`>= 32` chars) | Yes | Render `generateValue: true` |
| `DATABASE_URL` | Neon pooled URI (`?sslmode=require`) | Yes | Never commit or share |
| `DB_AUTO_CREATE` | `false` | Yes | Run Alembic explicitly |
| `SEED_DEMO_DATA` | `false` | Yes | Never seed real DBs on startup |
| `APP_BASE_URL` | `https://<your-render-app>.onrender.com` | Yes | Canonical HTTPS origin |
| `ALLOW_PUBLIC_REGISTRATION` | `true` *(or `false` for invite-only)* | Yes | Controls `/register` |
| `SESSION_LIFETIME_HOURS` | `12` | No | Default `12` (1–168) |
| `AI_ENABLED` | `false` | Yes | No Ollama on Render |
| `AI_PROVIDER` | `rules` | Yes | Offline deterministic Q&A |
| `AI_CLOUD_ENABLED` | `false` | Yes | Keeps cloud AI off |
| `AI_CLOUD_FALLBACK` | `false` | Yes | Zero silent external calls |
| `AI_CLOUD_OPT_IN` | `false` | Yes | Strict privacy default |
| `RECEIPT_OCR_ENABLED` | `true` | Yes | Local Tesseract `eng`+`tam` |
| `RECEIPT_PERSIST_FILES` | `false` | Yes | Ephemeral free-tier disk |
| `RECEIPT_MAX_IMAGE_MB` | `10` | No | Upload cap |
| `RECEIPT_MAX_PDF_MB` | `15` | No | PDF cap |
| `RECEIPT_STORAGE_DIR` | `/tmp/finvora-receipts` | No | Writable by `appuser` |
| `MAIL_BACKEND` | `none` *(or `resend`/`smtp`)* | Yes | `none` safe for beta |
| `MAIL_FROM` / `RESEND_API_KEY` | Only if `MAIL_BACKEND=resend` | Conditional | Password reset emails |
| `SMTP_*` | Only if `MAIL_BACKEND=smtp` | Conditional | SMTP fallback |
