"""Centralized configuration for Finvora."""

from config.branding import AI_NAME, APP_NAME, APP_SLUG, APP_TAGLINE, REPO_NAME
from config.settings import (
    DEFAULT_SQLITE_PATH,
    PROJECT_ROOT,
    WEAK_SECRET_KEYS,
    is_production,
    load_flask_config,
)

__all__ = [
    "APP_NAME",
    "AI_NAME",
    "APP_TAGLINE",
    "APP_SLUG",
    "REPO_NAME",
    "PROJECT_ROOT",
    "DEFAULT_SQLITE_PATH",
    "WEAK_SECRET_KEYS",
    "is_production",
    "load_flask_config",
]
