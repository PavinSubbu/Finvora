# Production Dockerfile for Cloud Expense Tracker (with English + Tamil Tesseract OCR)
# Local dev uses Python 3.14 (.python-version); all pinned dependencies support
# Python >=3.12 and parse cleanly under Python 3.12 grammar.
FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    APP_ENV=production \
    FLASK_DEBUG=false \
    AI_CLOUD_ENABLED=false \
    AI_CLOUD_FALLBACK=false \
    AI_CLOUD_OPT_IN=false \
    RECEIPT_STORAGE_DIR=/var/data/receipts

# Install system Tesseract OCR (English + Tamil) and minimal runtime libraries.
RUN apt-get update && apt-get install -y --no-install-recommends \
    tesseract-ocr \
    tesseract-ocr-eng \
    tesseract-ocr-tam \
    libglib2.0-0 \
    libgomp1 \
    curl \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app

# Install Python dependencies (core + OCR packages).
COPY requirements.txt requirements-ocr.txt ./
RUN pip install --no-cache-dir --upgrade pip \
    && pip install --no-cache-dir -r requirements.txt -r requirements-ocr.txt

# Copy application code.
COPY . .

# Create non-root user and private receipt directory (0700).
RUN useradd --create-home --shell /usr/sbin/nologin appuser \
    && mkdir -p /var/data/receipts \
    && chown -R appuser:appuser /app /var/data/receipts \
    && chmod 700 /var/data/receipts

USER appuser

EXPOSE 5000

HEALTHCHECK --interval=30s --timeout=5s --start-period=15s --retries=3 \
    CMD curl -fsS http://127.0.0.1:${PORT:-5000}/healthz || exit 1

CMD ["gunicorn", "-c", "config/gunicorn.conf.py", "wsgi:app"]
