"""Production Gunicorn configuration tuned for free-tier low-memory hosting."""

import os

bind = f"0.0.0.0:{os.environ.get('PORT', '5000')}"
# Single worker with threads keeps memory footprint well under 512 MB (Render free tier).
workers = int(os.environ.get("WEB_CONCURRENCY", "1"))
threads = int(os.environ.get("GUNICORN_THREADS", "4"))
worker_class = "gthread"
timeout = int(os.environ.get("GUNICORN_TIMEOUT", "120"))
graceful_timeout = 30
keepalive = 5
max_requests = 500
max_requests_jitter = 50
preload_app = False
accesslog = "-"
errorlog = "-"
loglevel = os.environ.get("LOG_LEVEL", "info")
limit_request_line = 4094
limit_request_fields = 100
limit_request_field_size = 8190
