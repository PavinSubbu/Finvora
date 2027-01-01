"""Database configuration, Neon PostgreSQL support, and initial data setup."""

import os
import time
from datetime import date
from urllib.parse import parse_qs, urlparse
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError

from app.extensions import db
from config.settings import DEFAULT_SQLITE_PATH


def _shift_month(year, month, offset):
    """Return (year, month) shifted by `offset` months."""
    total_months = year * 12 + (month - 1) + offset
    new_year, zero_based_month = divmod(total_months, 12)
    return new_year, zero_based_month + 1


def normalize_database_url(raw_url):
    """Return a SQLAlchemy-compatible database URI from `raw_url` or local SQLite.

    - Converts legacy `postgres://` prefix to `postgresql://` for SQLAlchemy 2.x.
    - Ensures `sslmode=require` is set for Neon cloud PostgreSQL URLs.
    """
    cleaned = (raw_url or "").strip()
    if not cleaned:
        return f"sqlite:///{DEFAULT_SQLITE_PATH}"

    if cleaned.startswith("postgres://"):
        cleaned = "postgresql://" + cleaned[len("postgres://") :]

    if cleaned.startswith(("postgresql://", "postgresql+")):
        parsed = urlparse(cleaned)
        query_params = parse_qs(parsed.query)
        if parsed.hostname and "neon.tech" in parsed.hostname and "sslmode" not in query_params:
            separator = "&" if parsed.query else "?"
            cleaned = f"{cleaned}{separator}sslmode=require"

    return cleaned


def get_database_backend_label(db_uri):
    """Return a safe, credential-free label describing the active database engine."""
    if db_uri.startswith(("postgresql://", "postgresql+")):
        hostname = (urlparse(db_uri).hostname or "").lower()
        if "neon.tech" in hostname:
            return "PostgreSQL (Neon)"
        return "PostgreSQL"
    return "SQLite (Local)"


def _is_production():
    """Return True when running in a production deployment (e.g. Render)."""
    app_env = os.environ.get("APP_ENV", "development").strip().lower()
    return app_env == "production" or os.environ.get("RENDER", "").lower() == "true"


def configure_database(app):
    """Configure SQLAlchemy for either local SQLite or Neon PostgreSQL."""
    raw_url = os.environ.get("DATABASE_URL", "").strip()

    # Never let a production deploy start on ephemeral SQLite. Render's filesystem
    # is temporary, so data would disappear on the next restart or redeploy.
    if _is_production():
        if not raw_url:
            raise RuntimeError(
                "DATABASE_URL is required in production. Add your Neon PostgreSQL "
                "connection string in the Render Dashboard under Environment."
            )
        if not raw_url.startswith(("postgres://", "postgresql://", "postgresql+")):
            raise RuntimeError(
                "DATABASE_URL must be a PostgreSQL connection string in production."
            )

    db_uri = normalize_database_url(raw_url)
    app.config["SQLALCHEMY_DATABASE_URI"] = db_uri
    app.config["SQLALCHEMY_TRACK_MODIFICATIONS"] = False
    app.config["DB_BACKEND_LABEL"] = get_database_backend_label(db_uri)
    app.config["DB_INIT_ERROR"] = False

    if db_uri.startswith(("postgresql://", "postgresql+")):
        # Neon free-tier compute scales to zero when idle; pool_pre_ping recovers cleanly.
        # Connection and pool timeouts keep requests from hanging on an unreachable DB.
        app.config["SQLALCHEMY_ENGINE_OPTIONS"] = {
            "pool_pre_ping": True,
            "pool_recycle": 300,
            "pool_timeout": 30,
            "connect_args": {"connect_timeout": 10},
        }

    db.init_app(app)


def _migrate_initial_sample_expenses():
    """Migrate temporary Phase 3 sample expenses when creating a fresh database."""
    from app.models import Expense

    today = date.today()
    prev_year, prev_month = _shift_month(today.year, today.month, -1)

    sample_expenses = [
        Expense(
            title="Morning Coffee & Breakfast",
            amount=12.50,
            category="Food",
            date=today,
            description="Latte and bagel before work",
        ),
        Expense(
            title="Metro & Commute Pass",
            amount=18.00,
            category="Travel",
            date=today,
            description="Daily city transit pass",
        ),
        Expense(
            title="Monthly Internet Bill",
            amount=55.00,
            category="Bills",
            date=date(today.year, today.month, min(today.day, 8) if today.day < 8 else 8),
            description="Home fiber internet plan",
        ),
        Expense(
            title="Notebook & Office Supplies",
            amount=34.25,
            category="Shopping",
            date=date(today.year, today.month, min(today.day, 5) if today.day < 5 else 5),
            description="Pens and desk organizer",
        ),
        Expense(
            title="Grocery Market Run",
            amount=68.40,
            category="Food",
            date=date(today.year, today.month, min(today.day, 2) if today.day < 2 else 2),
            description="Weekly fresh produce and staples",
        ),
        Expense(
            title="Cloud Storage Plan",
            amount=9.99,
            category="Others",
            date=date(prev_year, prev_month, 20),
            description="Monthly backup subscription",
        ),
    ]

    db.session.add_all(sample_expenses)
    db.session.commit()


def _ensure_indexes(app, expense_model):
    """Create missing indexes on existing tables without touching any rows.

    `db.create_all()` skips tables that already exist, so indexes declared on the
    model are not added to an older database. Creating them explicitly with
    checkfirst keeps existing SQLite/PostgreSQL records intact.
    """
    for index in expense_model.__table__.indexes:
        try:
            index.create(db.engine, checkfirst=True)
        except SQLAlchemyError:
            app.logger.warning(
                "Could not ensure index %s. The app will continue without it.",
                index.name,
            )


def init_database(app):
    """Verify connectivity and (in development) create missing tables/indexes.

    Production schema changes are managed explicitly through Flask-Migrate so a
    deployment can never silently mutate the live database on boot.
    """
    from app.models import Expense  # noqa: F401 - register all models

    db_uri = app.config["SQLALCHEMY_DATABASE_URI"]
    is_production = _is_production()

    # Neon can be asleep when a free-tier service wakes up. Retry a couple of
    # times for cloud databases; SQLite connections do not need retries.
    max_attempts = 3 if db_uri.startswith(("postgresql://", "postgresql+")) else 1
    auto_create = (
        not is_production
        and os.environ.get("DB_AUTO_CREATE", "true").strip().lower()
        not in {"0", "false", "no", "off"}
    )

    for attempt in range(1, max_attempts + 1):
        try:
            with app.app_context():
                if is_production or not auto_create:
                    # Production (and explicit maintenance commands) must use
                    # `flask db upgrade` instead of implicit create_all().
                    db.session.execute(text("SELECT 1")).scalar()
                else:
                    db.create_all()
                    _ensure_indexes(app, Expense)
                    if os.environ.get("SEED_DEMO_DATA", "").lower() == "true":
                        from scripts.dev_seed import seed_demo_data

                        seed_demo_data(app)
            app.config["DB_INIT_ERROR"] = False
            return True
        except SQLAlchemyError:
            if attempt < max_attempts:
                app.logger.warning(
                    "Database connection attempt %d/%d failed; retrying in 1 second.",
                    attempt,
                    max_attempts,
                )
                time.sleep(1)

    app.config["DB_INIT_ERROR"] = True
    app.logger.error(
        "Unable to connect to the configured database during startup. "
        "Check DATABASE_URL and network/SSL settings."
    )
    return False
