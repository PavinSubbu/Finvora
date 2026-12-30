"""AstraFinance-AI Flask application factory."""

import os

from dotenv import load_dotenv
from flask import Flask
from sqlalchemy.exc import SQLAlchemyError
from werkzeug.middleware.proxy_fix import ProxyFix

from app.extensions import csrf, db, login_manager, migrate
from app.utils.database import configure_database, init_database
from config.settings import is_production, load_flask_config

# Preserve compatibility with modules importing IS_PRODUCTION / APP_ENV.
APP_ENV = os.environ.get("APP_ENV", "development").strip().lower()
IS_PRODUCTION = is_production()


def create_app(config_overrides: dict | None = None) -> Flask:
    """Create and configure a Flask application instance."""
    load_dotenv()

    app = Flask(
        __name__,
        template_folder="templates",
        static_folder="static",
    )

    flask_config = load_flask_config()
    if config_overrides:
        flask_config.update(config_overrides)

    secret_key = flask_config.pop("SECRET_KEY")
    production = flask_config.get("IS_PRODUCTION", is_production())
    app.secret_key = secret_key
    app.config.update(flask_config)

    if production:
        app.wsgi_app = ProxyFix(app.wsgi_app, x_for=1, x_proto=1, x_host=1)

    # Database & migrations
    configure_database(app)
    migrate.init_app(app, db, render_as_batch=True, compare_type=True)
    init_database(app)

    # Auth & CSRF
    login_manager.init_app(app)
    csrf.init_app(app)

    @login_manager.user_loader
    def load_user(user_id):
        from app.models import User

        raw_id = str(user_id or "")
        version = None
        if ":" in raw_id:
            raw_id, _, version_text = raw_id.partition(":")
            try:
                version = int(version_text)
            except ValueError:
                return None
        try:
            user = db.session.get(User, int(raw_id))
        except (TypeError, ValueError, SQLAlchemyError):
            return None
        if user is None or not user.is_active:
            return None
        if version is not None and version != (user.session_version or 1):
            return None
        return user

    # Routes, blueprints, hooks, filters, error handlers
    from app.routes import register_routes

    register_routes(app)

    return app
