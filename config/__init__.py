"""Centralized configuration for AstraFinance-AI."""

from config.settings import (
    DEFAULT_SQLITE_PATH,
    PROJECT_ROOT,
    WEAK_SECRET_KEYS,
    is_production,
    load_flask_config,
)

__all__ = [
    "PROJECT_ROOT",
    "DEFAULT_SQLITE_PATH",
    "WEAK_SECRET_KEYS",
    "is_production",
    "load_flask_config",
]
