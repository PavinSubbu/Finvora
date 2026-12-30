"""Security helpers: validation, tokens, rate limiting, and reset emails."""

import hashlib
import json
import os
import re
import secrets
import smtplib
import ssl
import urllib.error
import urllib.request
from datetime import timedelta
from email.message import EmailMessage
from urllib.parse import urlsplit

from app.models import PasswordResetToken, RateLimit, User, utcnow

EMAIL_RE = re.compile(r"^[A-Za-z0-9._%+\-]+@[A-Za-z0-9.\-]+\.[A-Za-z]{2,}$")
PASSWORD_MIN_LENGTH = 8
RESET_TOKEN_TTL_MINUTES = 15

LOGIN_RATE_LIMIT_ATTEMPTS = 5
LOGIN_RATE_LIMIT_WINDOW_MINUTES = 15
LOGIN_RATE_LIMIT_LOCK_MINUTES = 15
EMAIL_RATE_LIMIT_ATTEMPTS = 5
EMAIL_RATE_LIMIT_WINDOW_MINUTES = 60
EMAIL_RATE_LIMIT_LOCK_MINUTES = 15


def normalize_email(raw_email):
    """Trim and lowercase an email address for storage and lookup."""
    return (raw_email or "").strip().lower()


def validate_email(raw_email):
    normalized = normalize_email(raw_email)
    if not normalized:
        return None, "Email address is required."
    if len(normalized) > 255:
        return None, "Email address must be 255 characters or fewer."
    if not EMAIL_RE.fullmatch(normalized):
        return None, "Please enter a valid email address."
    return normalized, None


def validate_full_name(raw_name):
    name = " ".join((raw_name or "").split())
    if not name:
        return None, "Full name is required."
    if len(name) > 120:
        return None, "Full name must be 120 characters or fewer."
    if any(ord(char) < 32 for char in name):
        return None, "Full name contains invalid characters."
    if len(name) < 2:
        return None, "Full name must be at least 2 characters."
    return name, None


def password_strength_score(password):
    """Return a 0-4 heuristic score used by the UI strength meter."""
    if not password:
        return 0
    score = 0
    if len(password) >= 8:
        score += 1
    if len(password) >= 12:
        score += 1
    if re.search(r"[a-z]", password) and re.search(r"[A-Z]", password):
        score += 1
    if re.search(r"\d", password) and re.search(r"[^A-Za-z0-9]", password):
        score += 1
    return min(score, 4)


def validate_password(password, confirm_password=None, min_length=PASSWORD_MIN_LENGTH):
    if not password:
        return "Password is required."
    if len(password) < min_length:
        return f"Password must be at least {min_length} characters."
    if len(password) > 128:
        return "Password must be 128 characters or fewer."
    if not re.search(r"[A-Za-z]", password) or not re.search(r"\d", password):
        return "Password must include at least one letter and one number."
    if any(ord(char) < 32 for char in password):
        return "Password contains invalid characters."
    if confirm_password is not None and password != confirm_password:
        return "Passwords do not match."
    return None


def validate_login_email(raw_email):
    """Login validation keeps errors generic; only reject clearly malformed input."""
    normalized = normalize_email(raw_email)
    if len(normalized) > 255:
        return normalized[:255]
    return normalized


def generate_reset_token():
    """Return a high-entropy opaque token (only sent by email, never stored)."""
    return secrets.token_urlsafe(32)


def hash_reset_token(token):
    return hashlib.sha256((token or "").encode("utf-8")).hexdigest()


def create_password_reset_token(user, request_ip=None):
    """Create a single-use 15-minute reset token and return the raw token."""
    now = utcnow()
    # Invalidate earlier unused tokens for this user.
    PasswordResetToken.query.filter_by(user_id=user.id, used_at=None).update(
        {"used_at": now}, synchronize_session=False
    )
    token = generate_reset_token()
    entry = PasswordResetToken(
        user_id=user.id,
        token_hash=hash_reset_token(token),
        expires_at=now + timedelta(minutes=RESET_TOKEN_TTL_MINUTES),
        request_ip=(request_ip or "")[:45] or None,
    )
    from app.utils.database import db

    db.session.add(entry)
    db.session.commit()
    return token


def find_valid_reset_token(token):
    """Return an unused, unexpired PasswordResetToken for raw token or None."""
    if not token or len(token) > 256:
        return None
    entry = PasswordResetToken.query.filter_by(
        token_hash=hash_reset_token(token), used_at=None
    ).first()
    if entry is None:
        return None
    if entry.expires_at <= utcnow():
        return None
    return entry


def consume_reset_token(entry, new_password):
    """Set new password, invalidate all sessions/tokens, and commit atomically."""
    from app.utils.database import db

    now = utcnow()
    user = entry.user
    user.set_password(new_password)
    user.session_version = (user.session_version or 1) + 1
    user.updated_at = now
    entry.used_at = now
    PasswordResetToken.query.filter_by(user_id=user.id, used_at=None).update(
        {"used_at": now}, synchronize_session=False
    )
    db.session.commit()
    return user


def is_safe_redirect_url(target):
    """Allow only local absolute-path redirects (no open redirects)."""
    if not target:
        return False
    target = target.strip()
    if not target.startswith("/") or target.startswith("//"):
        return False
    if "\\" in target or any(ord(c) < 32 for c in target):
        return False
    parsed = urlsplit(target)
    if parsed.scheme or parsed.netloc:
        return False
    return True


def get_safe_next_url(default_endpoint="dashboard"):
    from flask import request, url_for

    candidate = request.args.get("next") or request.form.get("next")
    if is_safe_redirect_url(candidate):
        return candidate
    return url_for(default_endpoint)


def _rate_limit_bucket(scope, key):
    bucket = RateLimit.query.filter_by(scope=scope, key=key).first()
    now = utcnow()
    if bucket is not None:
        if bucket.locked_until and bucket.locked_until <= now:
            bucket.locked_until = None
        if bucket.locked_until is None:
            window_end = bucket.window_started_at + timedelta(
                minutes=LOGIN_RATE_LIMIT_WINDOW_MINUTES
            )
            if bucket.scope == "forgot_password":
                window_end = bucket.window_started_at + timedelta(
                    minutes=EMAIL_RATE_LIMIT_WINDOW_MINUTES
                )
            if bucket.window_started_at > now or window_end <= now:
                bucket.attempts = 0
                bucket.window_started_at = now
    return bucket


def is_rate_limited(scope, key):
    """Return (limited, retry_after_seconds) for a scope/key pair."""
    bucket = _rate_limit_bucket(scope, key)
    if bucket is None or bucket.locked_until is None:
        return False, 0
    remaining = (bucket.locked_until - utcnow()).total_seconds()
    if remaining > 0:
        return True, int(remaining + 0.999)
    return False, 0


def record_rate_limit_failure(scope, key, max_attempts, window_minutes, lock_minutes):
    """Increment a DB-backed failure counter and lock when the limit is reached."""
    from app.utils.database import db

    now = utcnow()
    bucket = RateLimit.query.filter_by(scope=scope, key=key).first()
    if bucket is None:
        bucket = RateLimit(
            scope=scope,
            key=key,
            attempts=0,
            window_started_at=now,
        )
        db.session.add(bucket)
    else:
        window_end = bucket.window_started_at + timedelta(minutes=window_minutes)
        if bucket.window_started_at > now or window_end <= now:
            bucket.attempts = 0
            bucket.window_started_at = now
            bucket.locked_until = None

    bucket.attempts = (bucket.attempts or 0) + 1
    bucket.updated_at = now
    if bucket.attempts >= max_attempts:
        bucket.locked_until = now + timedelta(minutes=lock_minutes)
        bucket.attempts = 0
    db.session.commit()
    return bucket.locked_until is not None


def clear_rate_limit(scope, key):
    from app.utils.database import db

    bucket = RateLimit.query.filter_by(scope=scope, key=key).first()
    if bucket is not None:
        db.session.delete(bucket)
        db.session.commit()


def get_client_ip():
    from flask import request

    # ProxyFix is enabled in production, so remote_addr already trusts one proxy.
    return (request.remote_addr or "unknown")[:45]


def is_mail_configured(app) -> bool:
    """Return True only when an outgoing email backend is actively configured."""
    backend = (app.config.get("MAIL_BACKEND") or "none").strip().lower()
    if backend == "test":
        return True
    mail_from = (app.config.get("MAIL_FROM") or "").strip()
    if not mail_from:
        return False
    if backend == "resend":
        return bool((app.config.get("RESEND_API_KEY") or "").strip())
    if backend == "smtp":
        return bool((app.config.get("SMTP_HOST") or "").strip())
    return False


def send_password_reset_email(app, user, reset_url):
    """Send a reset email through Resend (HTTPS) or SMTP.

    Returns True if handed to a provider, False if email is not configured.
    Never logs the reset URL or token. Tests can configure MAIL_BACKEND='test'
    and inspect app.config['MAIL_OUTBOX'] in memory.
    """
    from config.branding import APP_NAME
    subject = f"Reset your {APP_NAME} password"
    body = (
        f"Hello {user.full_name},\n\n"
        "We received a request to reset your Finvora password.\n"
        f"Use this link within {RESET_TOKEN_TTL_MINUTES} minutes:\n\n"
        f"{reset_url}\n\n"
        "This link can be used only once. If you did not request a reset, "
        "you can safely ignore this email.\n"
    )
    backend = (app.config.get("MAIL_BACKEND") or "none").strip().lower()

    if backend == "test":
        outbox = app.config.setdefault("MAIL_OUTBOX", [])
        outbox.append({"to": user.email, "subject": subject, "body": body})
        return True

    mail_from = app.config.get("MAIL_FROM", "").strip()
    if backend == "resend":
        api_key = app.config.get("RESEND_API_KEY", "").strip()
        if not api_key or not mail_from:
            app.logger.warning(
                "Password reset email not sent: RESEND_API_KEY/MAIL_FROM "
                "is not configured."
            )
            return False
        payload = json.dumps(
            {
                "from": mail_from,
                "to": [user.email],
                "subject": subject,
                "text": body,
            }
        ).encode("utf-8")
        req = urllib.request.Request(
            "https://api.resend.com/emails",
            data=payload,
            method="POST",
            headers={
                "Authorization": f"Bearer {api_key}",
                "Content-Type": "application/json",
                "User-Agent": "CloudExpenseTracker/1.0",
            },
        )
        try:
            with urllib.request.urlopen(req, timeout=10) as response:
                response.read()
            return True
        except (urllib.error.URLError, TimeoutError, OSError) as exc:
            app.logger.warning(
                "Password reset email delivery failed via Resend (%s).",
                exc.__class__.__name__,
            )
            return False

    if backend == "smtp":
        host = app.config.get("SMTP_HOST", "").strip()
        port = app.config.get("SMTP_PORT", 587)
        username = app.config.get("SMTP_USERNAME", "").strip()
        password = app.config.get("SMTP_PASSWORD", "")
        if not host or not mail_from:
            app.logger.warning(
                "Password reset email not sent: SMTP_HOST/MAIL_FROM is not configured."
            )
            return False
        message = EmailMessage()
        message["Subject"] = subject
        message["From"] = mail_from
        message["To"] = user.email
        message.set_content(body)
        try:
            context = ssl.create_default_context()
            with smtplib.SMTP(host, port, timeout=10) as smtp:
                if app.config.get("SMTP_USE_TLS", True):
                    smtp.starttls(context=context)
                if username:
                    smtp.login(username, password)
                smtp.send_message(message)
            return True
        except (smtplib.SMTPException, OSError) as exc:
            app.logger.warning(
                "Password reset email delivery failed via SMTP (%s).",
                exc.__class__.__name__,
            )
            return False

    app.logger.warning(
        "Password reset email not sent: no email provider configured "
        "(set MAIL_BACKEND, MAIL_FROM, and provider credentials)."
    )
    return False
