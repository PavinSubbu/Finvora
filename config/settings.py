"""Environment-backed Flask configuration for AstraFinance-AI."""

import os
from datetime import timedelta

PROJECT_ROOT = os.path.abspath(os.path.dirname(os.path.dirname(__file__)))
DEFAULT_SQLITE_PATH = os.path.join(PROJECT_ROOT, "expenses.db")

WEAK_SECRET_KEYS = {
    "change-me",
    "changeme",
    "replace-with-a-random-secret-key",
    "secret",
    "secret-key",
}


def is_production() -> bool:
    """Return True when running in a production deployment (e.g. Render)."""
    app_env = os.environ.get("APP_ENV", "development").strip().lower()
    return app_env == "production" or os.environ.get("RENDER", "").lower() == "true"


def load_flask_config() -> dict:
    """Validate runtime secrets and return Flask config dictionary."""
    production = is_production()

    secret_key = os.environ.get("SECRET_KEY", "").strip()
    if not secret_key:
        if production:
            raise RuntimeError(
                "SECRET_KEY is required in production. Set it in the Render Dashboard "
                "under Environment (or generate one with secrets.token_hex(32))."
            )
        secret_key = os.urandom(24)
    elif production and (
        len(secret_key) < 32 or secret_key.lower() in WEAK_SECRET_KEYS
    ):
        raise RuntimeError(
            "SECRET_KEY must be at least 32 characters and must not be a placeholder. "
            'Generate a strong value with: python -c "import secrets; print(secrets.token_hex(32))"'
        )

    session_hours = int(os.environ.get("SESSION_LIFETIME_HOURS", "12") or 12)
    session_hours = max(1, min(session_hours, 168))

    config = {
        "SECRET_KEY": secret_key,
        "SESSION_COOKIE_HTTPONLY": True,
        "SESSION_COOKIE_SAMESITE": "Lax",
        "REMEMBER_COOKIE_HTTPONLY": True,
        "REMEMBER_COOKIE_SAMESITE": "Lax",
        "REMEMBER_COOKIE_DURATION": timedelta(days=14),
        "PERMANENT_SESSION_LIFETIME": timedelta(hours=session_hours),
        "MAX_CONTENT_LENGTH": 1 * 1024 * 1024,  # 1 MB default cap on unrelated routes.
        "WTF_CSRF_TIME_LIMIT": 3600,
        "ALLOW_PUBLIC_REGISTRATION": os.environ.get(
            "ALLOW_PUBLIC_REGISTRATION", "true"
        ).strip().lower()
        in {"1", "true", "yes", "on"},
        "MAIL_BACKEND": os.environ.get(
            "MAIL_BACKEND",
            "resend" if os.environ.get("RESEND_API_KEY") else "none",
        )
        .strip()
        .lower(),
        "MAIL_FROM": os.environ.get("MAIL_FROM", "").strip(),
        "RESEND_API_KEY": os.environ.get("RESEND_API_KEY", "").strip(),
        "SMTP_HOST": os.environ.get("SMTP_HOST", "").strip(),
        "SMTP_PORT": int(os.environ.get("SMTP_PORT", "587") or 587),
        "SMTP_USERNAME": os.environ.get("SMTP_USERNAME", "").strip(),
        "SMTP_PASSWORD": os.environ.get("SMTP_PASSWORD", ""),
        "SMTP_USE_TLS": os.environ.get("SMTP_USE_TLS", "true").strip().lower()
        in {"1", "true", "yes", "on"},
        "APP_BASE_URL": os.environ.get("APP_BASE_URL", "").strip().rstrip("/"),
        "IS_PRODUCTION": production,
    }
    if production:
        config["SESSION_COOKIE_SECURE"] = True
        config["REMEMBER_COOKIE_SECURE"] = True
        config["PREFERRED_URL_SCHEME"] = "https"

    return config
