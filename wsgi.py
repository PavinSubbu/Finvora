"""Production WSGI entry point for Gunicorn on Render and local execution.

Production:  gunicorn -c config/gunicorn.conf.py wsgi:app
Local dev:   python3 wsgi.py  (or: flask --app wsgi:app run)

Production never auto-creates or auto-migrates the database schema; run
Alembic migrations explicitly with `flask --app wsgi:app db upgrade head`.
"""

import os

from app import create_app

app = create_app()
application = app

if __name__ == "__main__":
    port = int(os.environ.get("PORT", 5000))
    debug_mode = (
        not app.config.get("IS_PRODUCTION", False)
        and os.environ.get("FLASK_DEBUG", "false").strip().lower() == "true"
    )
    app.run(host="127.0.0.1", port=port, debug=debug_mode)
