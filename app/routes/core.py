"""Core application routes, hooks, template filters, and error handlers.

Routes are registered directly on the Flask app via `register_core_routes(app)`
so every existing endpoint name (e.g. `home`, `login`, `expenses_page`,
`budget_page`, `reports_page`, `healthz`, `readyz`) remains unchanged.
"""

import gzip
import math
import os
from datetime import date, datetime, timedelta
from decimal import Decimal, InvalidOperation

from flask import (
    Response,
    flash,
    g,
    jsonify,
    redirect,
    render_template,
    request,
    session,
    url_for,
)
from flask_login import (
    current_user,
    login_required,
    login_user,
    logout_user,
)
from flask_wtf.csrf import CSRFError
from sqlalchemy import case, func, text
from sqlalchemy.exc import IntegrityError, SQLAlchemyError

from app.extensions import db
from app.models import (
    CATEGORIES,
    CURRENCIES,
    THEMES,
    Budget,
    Expense,
    PasswordResetToken,
    RateLimit,
    User,
    utcnow,
)
from app.services.analytics import (
    MONTH_CHOICES,
    build_reports_data,
    generate_expenses_csv,
    get_available_years,
    parse_report_filters,
)
from app.services.finance import (
    MAX_BUDGET_AMOUNT,
    budget_form_rows,
    budget_status,
    format_money,
    month_date_range,
    parse_decimal_amount,
    to_decimal,
    upsert_budget,
)
from app.utils.database import _shift_month
from app.utils.security import (
    EMAIL_RATE_LIMIT_ATTEMPTS,
    EMAIL_RATE_LIMIT_LOCK_MINUTES,
    EMAIL_RATE_LIMIT_WINDOW_MINUTES,
    LOGIN_RATE_LIMIT_ATTEMPTS,
    LOGIN_RATE_LIMIT_LOCK_MINUTES,
    LOGIN_RATE_LIMIT_WINDOW_MINUTES,
    RESET_TOKEN_TTL_MINUTES,
    clear_rate_limit,
    consume_reset_token,
    create_password_reset_token,
    find_valid_reset_token,
    get_client_ip,
    get_safe_next_url,
    is_rate_limited,
    is_safe_redirect_url,
    normalize_email,
    record_rate_limit_failure,
    send_password_reset_email,
    validate_email,
    validate_full_name,
    validate_login_email,
    validate_password,
)
from config.settings import is_production


def _current_month_spending(user_id):
    """Return (category_spending dict, total Decimal) for the current month."""
    today = date.today()
    start, end = month_date_range(today.year, today.month)
    rows = (
        db.session.query(
            Expense.category,
            func.coalesce(func.sum(Expense.amount), 0.0),
        )
        .filter(
            Expense.user_id == user_id,
            Expense.date >= start,
            Expense.date <= end,
        )
        .group_by(Expense.category)
        .all()
    )
    category_spending = {
        cat: to_decimal(total) for cat, total in rows
    }
    total = sum(category_spending.values(), Decimal("0.00"))
    return category_spending, total.quantize(Decimal("0.01"))


def build_dashboard_data():
    """Build user-scoped KPI cards, charts, budgets, and recent rows."""
    user_id = current_user.id
    today = date.today()
    month_start = date(today.year, today.month, 1)
    next_year, next_month = _shift_month(today.year, today.month, 1)
    next_month_start = date(next_year, next_month, 1)

    # One aggregate query replaces several separate SUM/COUNT queries.
    total_raw, this_month_raw, today_raw, transaction_count = (
        db.session.query(
            func.coalesce(func.sum(Expense.amount), 0.0),
            func.coalesce(
                func.sum(
                    case(
                        (
                            (Expense.date >= month_start)
                            & (Expense.date < next_month_start),
                            Expense.amount,
                        ),
                        else_=0.0,
                    )
                ),
                0.0,
            ),
            func.coalesce(
                func.sum(case((Expense.date == today, Expense.amount), else_=0.0)),
                0.0,
            ),
            func.count(Expense.id),
        )
        .filter(Expense.user_id == user_id)
        .one()
    )

    summary = {
        "total_expenses": float(to_decimal(total_raw)),
        "this_month": float(to_decimal(this_month_raw)),
        "today": float(to_decimal(today_raw)),
        "transaction_count": int(transaction_count or 0),
    }

    # Last 6 calendar month buckets + window rows in one grouped query.
    start_year, start_month = _shift_month(today.year, today.month, -5)
    window_start = date(start_year, start_month, 1)

    month_buckets = {}
    labels = []
    month_keys = []
    for offset in range(-5, 1):
        year, month = _shift_month(today.year, today.month, offset)
        key = (year, month)
        month_keys.append(key)
        month_buckets[key] = 0.0
        labels.append(datetime(year, month, 1).strftime("%b %Y"))

    window_rows = (
        db.session.query(
            func.extract("year", Expense.date),
            func.extract("month", Expense.date),
            func.coalesce(func.sum(Expense.amount), 0.0),
        )
        .filter(
            Expense.user_id == user_id,
            Expense.date >= window_start,
            Expense.date < next_month_start,
        )
        .group_by(
            func.extract("year", Expense.date),
            func.extract("month", Expense.date),
        )
        .all()
    )

    for year_value, month_value, month_total in window_rows:
        key = (int(year_value), int(month_value))
        if key in month_buckets:
            month_buckets[key] += float(to_decimal(month_total))

    monthly_trend = {
        "labels": labels,
        "totals": [round(month_buckets[key], 2) for key in month_keys],
    }

    # Previous month comparison (second-to-last bucket in the 6-month window).
    previous_month_total = to_decimal(monthly_trend["totals"][-2] if len(monthly_trend["totals"]) >= 2 else 0)
    current_month_total = to_decimal(summary["this_month"])
    if previous_month_total > 0:
        previous_month_change = (
            (current_month_total - previous_month_total)
            / previous_month_total
            * Decimal("100")
        ).quantize(Decimal("0.1"))
    else:
        previous_month_change = None
    previous_month = {
        "previous_total": previous_month_total,
        "current_total": current_month_total,
        "change_percent": previous_month_change,
    }

    # Category spending and daily spending for the current month.
    category_spending, total_spent_decimal = _current_month_spending(user_id)
    category_chart = {
        "labels": [cat for cat in CATEGORIES if category_spending.get(cat, 0) > 0],
        "totals": [
            float(category_spending[cat])
            for cat in CATEGORIES
            if category_spending.get(cat, 0) > 0
        ],
    }
    daily_rows = (
        db.session.query(
            Expense.date,
            func.coalesce(func.sum(Expense.amount), 0.0),
        )
        .filter(
            Expense.user_id == user_id,
            Expense.date >= month_start,
            Expense.date < next_month_start,
        )
        .group_by(Expense.date)
        .order_by(Expense.date.asc())
        .all()
    )
    daily_chart = {
        "labels": [day.strftime("%d %b") for day, _ in daily_rows],
        "totals": [float(to_decimal(total)) for _, total in daily_rows],
    }

    # Current month budgets (overall + categories) and budget status.
    overall_status, category_budgets = budget_form_rows(
        user_id, today.year, today.month, category_spending
    )
    summary["monthly_budget"] = overall_status["monthly_budget"]
    summary["remaining_budget"] = overall_status["remaining"]
    budget_vs_actual = {
        "labels": [row["category"] for row in category_budgets],
        "budget": [float(row["budget"]) for row in category_budgets],
        "actual": [float(row["spent"]) for row in category_budgets],
    }

    recent_transactions = (
        Expense.query.filter(Expense.user_id == user_id)
        .order_by(Expense.date.desc(), Expense.id.desc())
        .limit(6)
        .all()
    )
    # Phase 9 metrics (income, savings, debts, reminders). The recorded monthly
    # expense total is passed in so the dashboard stays within its query budget.
    from app.services.portfolio import build_phase9_dashboard

    phase9 = build_phase9_dashboard(
        user_id,
        today=today,
        recorded_month_expenses=to_decimal(summary["this_month"]),
    )
    summary.update(phase9)

    charts = {
        "monthly": monthly_trend,
        "category": category_chart,
        "daily": daily_chart,
        "budget_vs_actual": budget_vs_actual,
    }
    return (
        summary,
        monthly_trend,
        recent_transactions,
        overall_status,
        previous_month,
        charts,
    )




def register_core_routes(app):
    """Attach core hooks, error handlers, filters, and routes to `app`."""
    DB_CONNECTION_ERROR_MSG = (
        "Unable to connect to the database. Please check your configuration and try again."
    )

    # Validation limits shared by the form and the template.
    MAX_EXPENSE_AMOUNT = 1_000_000_000.00
    MAX_SEARCH_LENGTH = 100

    PUBLIC_ENDPOINTS = {
        "healthz",
        "readyz",
        "offline_page",
        "service_worker",
        "static",
        "login",
        "register",
        "forgot_password",
        "reset_password",
        "demo.start_demo",
        "demo.convert_demo",
    }

    GUEST_BLOCKED_ENDPOINTS = {
        "change_password",
        "logout_all",
        "forgot_password",
        "reset_password",
    }


    @app.before_request
    def allow_receipt_upload_size():
        """Generate per-response CSP nonce and scope upload caps to scan endpoints."""
        import secrets as _secrets

        g.csp_nonce = _secrets.token_urlsafe(16)
        if request.method == "POST" and request.path in {
            "/receipts/api/scan",
            "/statements/api/upload",
        }:
            from app.receipts.config import load_receipt_config

            request.max_content_length = load_receipt_config().max_request_bytes


    @app.before_request
    def validate_active_session():
        """Invalidate cookies from older sessions, expire guests, and isolate demo mode."""
        from app.services.demo import cleanup_expired_guests, delete_guest_user

        if request.endpoint not in {"healthz", "readyz", "static", "service_worker"}:
            cleanup_expired_guests()

        if not current_user.is_authenticated:
            return None

        # Enforce 30-minute expiration on EVERY guest request.
        if current_user.is_guest and current_user.is_demo_expired:
            expired_guest = current_user._get_current_object()
            logout_user()
            session.clear()
            delete_guest_user(expired_guest)
            if "/api/" in request.path or request.accept_mimetypes.best == "application/json":
                return (
                    jsonify(
                        {
                            "ok": False,
                            "error": "Your 30-minute demo session has expired. Start a new demo or create a free account.",
                            "code": "demo_expired",
                        }
                    ),
                    401,
                )
            flash("Your 30-minute demo session expired and temporary data was deleted.", "warning")
            return redirect(url_for("login"))

        expected_version = session.get("auth_version")
        if expected_version != current_user.session_version:
            logout_user()
            session.pop("auth_version", None)
            if request.endpoint in PUBLIC_ENDPOINTS:
                return None
            flash("Your session expired. Please sign in again.", "warning")
            return redirect(url_for("login", next=request.full_path.rstrip("?")))

        if current_user.is_guest and request.endpoint in GUEST_BLOCKED_ENDPOINTS:
            flash("Create a free account to manage passwords and account security.", "info")
            return redirect(url_for("demo.convert_demo"))

        if request.endpoint in PUBLIC_ENDPOINTS:
            return None
        return None


    @app.context_processor
    def inject_app_context():
        """Expose safe database status, currency helpers, current year, and reminders."""
        notification_summary = {
            "unread_count": 0,
            "upcoming_count": 0,
            "upcoming_total": Decimal("0.00"),
            "items": [],
            "today": date.today(),
        }
        if current_user.is_authenticated:
            try:
                from app.services.portfolio import get_notification_summary

                notification_summary = get_notification_summary()
            except Exception:
                try:
                    db.session.rollback()
                except Exception:
                    pass
        from config.branding import AI_NAME, APP_NAME, APP_TAGLINE
        from app.utils.security import is_mail_configured

        is_guest_demo = bool(current_user.is_authenticated and current_user.is_guest)
        from app.utils.orb_events import consume_orb_events as _consume_orb_events
        demo_remaining_seconds = (
            current_user.demo_remaining_seconds if is_guest_demo else 0
        )
        if not is_guest_demo:
            demo_remaining_label = "00:00"
        elif demo_remaining_seconds <= 0:
            demo_remaining_label = "00:00 (Expired)"
        else:
            _dm, _ds = divmod(int(demo_remaining_seconds), 60)
            demo_remaining_label = f"{_dm:02d}:{_ds:02d}"
        demo_expires_iso = (
            current_user.demo_expires_at.isoformat() + "Z"
            if is_guest_demo and current_user.demo_expires_at
            else None
        )

        return {
            "csp_nonce": getattr(g, "csp_nonce", ""),
            "brand_name": APP_NAME,
            "ai_name": AI_NAME,
            "brand_tagline": APP_TAGLINE,
            "db_backend_label": app.config.get("DB_BACKEND_LABEL", "SQLite (Local)"),
            "db_init_error": app.config.get("DB_INIT_ERROR", False),
            "current_year": date.today().year,
            "currency_symbols": CURRENCIES,
            "categories": CATEGORIES,
            "notification_summary": notification_summary,
            "mail_configured": is_mail_configured(app),
            "is_guest_demo": is_guest_demo,
            "demo_remaining_seconds": demo_remaining_seconds,
            "demo_remaining_label": demo_remaining_label,
            "demo_expires_iso": demo_expires_iso,
            "consume_orb_events": _consume_orb_events,
        }


    @app.template_filter("money")
    def money_filter(value, currency=None):
        if currency is None:
            currency = current_user.currency if current_user.is_authenticated else "INR"
        return format_money(value, currency)


    @app.errorhandler(SQLAlchemyError)
    def handle_database_error(_error):
        """Safely handle unexpected database errors without exposing credentials."""
        db.session.rollback()
        flash(DB_CONNECTION_ERROR_MSG, "danger")
        if current_user.is_authenticated:
            return redirect(url_for("home"))
        return redirect(url_for("login"))


    def _render_error_page(error_code, error_title, error_message):
        """Render a friendly, consistent error page without leaking internals."""
        return (
            render_template(
                "error.html",
                active_page="",
                error_code=error_code,
                error_title=error_title,
                error_message=error_message,
            ),
            error_code,
        )


    @app.errorhandler(CSRFError)
    def handle_csrf_error(_error):
        """Handle expired/missing CSRF tokens with a friendly retry message."""
        db.session.rollback()
        if request.path.startswith(("/astra/api/", "/receipts/api/", "/statements/api/", "/recurring/api/")):
            return (
                jsonify(
                    {
                        "ok": False,
                        "error": "Your session expired or the request was invalid. Please refresh and try again.",
                        "code": "csrf_failed",
                    }
                ),
                400,
            )
        flash(
            "Your form session expired or the request was invalid. Please try again.",
            "warning",
        )
        if request.endpoint in {"login", "register", "forgot_password", "reset_password"}:
            return redirect(request.path)
        return redirect(url_for("home"))


    @app.errorhandler(404)
    def page_not_found(_error):
        """Show a friendly page when a route or expense does not exist."""
        if current_user.is_authenticated:
            return _render_error_page(
                404,
                "Page not found",
                "The page or expense you are looking for does not exist or may have been removed.",
            )
        return _render_error_page(
            404,
            "Page not found",
            "The page you are looking for does not exist.",
        )


    @app.errorhandler(405)
    def method_not_allowed(_error):
        """Explain that the requested HTTP method is not supported."""
        return _render_error_page(
            405,
            "Action not allowed",
            "That action is not available on this page. Return to the dashboard and try again.",
        )


    @app.errorhandler(413)
    def request_too_large(_error):
        """Reject oversized requests with a clear message."""
        if request.path.startswith(("/astra/api/", "/receipts/api/", "/statements/api/", "/recurring/api/")):
            return (
                jsonify(
                    {
                        "ok": False,
                        "error": "Uploaded file is too large. Please upload a smaller file.",
                        "code": "payload_too_large",
                    }
                ),
                413,
            )
        return _render_error_page(
            413,
            "Request too large",
            "The information you submitted is too large. Please shorten the form and try again.",
        )


    @app.errorhandler(500)
    def internal_server_error(_error):
        """Log unexpected failures and show a generic recovery page."""
        db.session.rollback()
        app.logger.exception("Unhandled application error")
        return _render_error_page(
            500,
            "Something went wrong",
            "We could not complete that request. Your data is safe; please try again in a moment.",
        )


    @app.after_request
    def add_security_headers(response):
        """Add low-risk hardening and cache headers without breaking CDN assets."""
        response.headers.setdefault("X-Content-Type-Options", "nosniff")
        response.headers.setdefault("X-Frame-Options", "SAMEORIGIN")
        response.headers.setdefault("Referrer-Policy", "strict-origin-when-cross-origin")
        if request.path.startswith("/receipts") and not request.path.endswith("/file"):
            response.headers["Permissions-Policy"] = (
                "camera=(self), microphone=(self), geolocation=()"
            )
        else:
            response.headers.setdefault(
                "Permissions-Policy", "camera=(), microphone=(self), geolocation=()"
            )
        if app.config.get("IS_PRODUCTION", is_production()):
            response.headers.setdefault(
                "Strict-Transport-Security", "max-age=31536000; includeSubDomains"
            )
        if response.mimetype == "text/html":
            # Avoid showing stale KPI/report data after a create, update, or delete.
            response.headers.setdefault("Cache-Control", "no-store")
            nonce = getattr(g, "csp_nonce", "")
            script_src = (
                f"'self' 'nonce-{nonce}'" if nonce else "'self'"
            )
            response.headers.setdefault(
                "Content-Security-Policy",
                "; ".join(
                    [
                        "default-src 'self'",
                        f"script-src {script_src}",
                        "style-src 'self' 'unsafe-inline' https://fonts.googleapis.com",
                        "font-src 'self' https://fonts.gstatic.com data:",
                        "img-src 'self' data: blob:",
                        "connect-src 'self'",
                        "worker-src 'self'",
                        "manifest-src 'self'",
                        "object-src 'none'",
                        "base-uri 'self'",
                        "form-action 'self'",
                        "frame-ancestors 'self'",
                    ]
                ),
            )
        # Safe static-only gzip compression (never compresses HTML/CSRF or private APIs -> zero BREACH risk)
        if (
            request.path.startswith("/static/")
            and response.status_code == 200
            and "Content-Encoding" not in response.headers
            and response.mimetype
            in (
                "text/css",
                "application/javascript",
                "text/javascript",
                "image/svg+xml",
                "application/manifest+json",
            )
            and "gzip" in (request.headers.get("Accept-Encoding") or "").lower()
        ):
            response.direct_passthrough = False
            raw = response.get_data()
            if len(raw) >= 1024:
                compressed = gzip.compress(raw, compresslevel=6)
                response.set_data(compressed)
                response.headers["Content-Encoding"] = "gzip"
                response.headers["Content-Length"] = str(len(compressed))
                vary = response.headers.get("Vary", "")
                if "accept-encoding" not in vary.lower():
                    response.headers["Vary"] = (
                        f"{vary}, Accept-Encoding" if vary else "Accept-Encoding"
                    )
        if request.path.startswith(("/static/vendor/", "/static/icons/")) and response.status_code == 200:
            response.headers.setdefault("Cache-Control", "public, max-age=604800")
        return response


    @app.route("/robots.txt")
    def robots_txt():
        """Block crawlers from private authenticated routes while allowing public auth pages."""
        body = "\n".join(
            [
                "User-agent: *",
                "Allow: /login",
                "Allow: /register",
                "Disallow: /dashboard",
                "Disallow: /expenses",
                "Disallow: /income",
                "Disallow: /budget",
                "Disallow: /savings",
                "Disallow: /debts",
                "Disallow: /analytics",
                "Disallow: /reports",
                "Disallow: /receipts",
                "Disallow: /statements",
                "Disallow: /recurring",
                "Disallow: /calendar",
                "Disallow: /astra",
                "Disallow: /finvora",
                "Disallow: /profile",
                "Disallow: /settings",
                "Disallow: /demo",
                "Disallow: /onboarding",
                "Disallow: /api/",
                "",
            ]
        )
        return Response(body, mimetype="text/plain; charset=utf-8")


    @app.route("/healthz")
    def healthz():
        """Render health check: confirm the app is running and the database is reachable."""
        try:
            db.session.execute(text("SELECT 1")).scalar()
            database_ok = True
        except SQLAlchemyError:
            db.session.rollback()
            app.logger.warning("Health check database connectivity query failed.")
            database_ok = False

        payload = {
            "status": "ok" if database_ok else "error",
            "database": app.config.get("DB_BACKEND_LABEL", "unknown"),
            "connection": "healthy" if database_ok else "unhealthy",
        }
        response = jsonify(payload)
        response.headers["Cache-Control"] = "no-store"
        return response, 200 if database_ok else 503


    @app.route("/readyz")
    def readyz():
        """Readiness probe: checks DB connectivity, schema presence, and local OCR."""
        db_ok = False
        schema_ok = False
        try:
            db.session.execute(text("SELECT 1")).scalar()
            db_ok = True
            rev = db.session.execute(text("SELECT version_num FROM alembic_version LIMIT 1")).scalar()
            schema_ok = bool(rev)
        except SQLAlchemyError:
            db.session.rollback()
            schema_ok = not app.config.get("IS_PRODUCTION", is_production()) and db_ok

        ocr_available = False
        receipt_persist_files = False
        try:
            from app.receipts.config import load_receipt_config
            from app.receipts.ocr_engine import get_ocr_status

            receipt_cfg = load_receipt_config()
            receipt_persist_files = bool(receipt_cfg.persist_files)
            ocr_available = bool(get_ocr_status(receipt_cfg).get("available"))
        except Exception:
            ocr_available = False

        ready = db_ok and (schema_ok or not app.config.get("IS_PRODUCTION", is_production()))
        payload = {
            "ready": ready,
            "database": "healthy" if db_ok else "unhealthy",
            "schema": "ready" if schema_ok else "uninitialized",
            "ocr_local_available": ocr_available,
            "receipt_persist_files": receipt_persist_files,
            "cloud_ocr": False,
        }
        response = jsonify(payload)
        response.headers["Cache-Control"] = "no-store"
        return response, 200 if ready else 503


    @app.route("/offline")
    def offline_page():
        """Public offline fallback page cached by the PWA service worker."""
        return render_template("offline.html")


    @app.route("/sw.js")
    def service_worker():
        """Serve the PWA service worker from root scope with no-store header."""
        sw_path = os.path.join(app.static_folder, "sw.js")
        with open(sw_path, "r", encoding="utf-8") as handle:
            js = handle.read()
        return Response(
            js,
            mimetype="application/javascript; charset=utf-8",
            headers={
                "Cache-Control": "no-store",
                "Service-Worker-Allowed": "/",
            },
        )


    # ---------------------------------------------------------------------------
    # Authentication: registration, login, logout, password reset
    # ---------------------------------------------------------------------------


    @app.route("/register", methods=["GET", "POST"])
    def register():
        if current_user.is_authenticated:
            if current_user.is_guest:
                return redirect(url_for("demo.convert_demo"))
            return redirect(url_for("home"))
        if not app.config.get("ALLOW_PUBLIC_REGISTRATION", True):
            flash("Public registration is currently disabled.", "warning")
            return redirect(url_for("login"))

        errors = {}
        form_data = {"full_name": "", "email": ""}
        if request.method == "POST":
            form_data["full_name"] = request.form.get("full_name", "")
            form_data["email"] = request.form.get("email", "")
            full_name, name_error = validate_full_name(form_data["full_name"])
            email, email_error = validate_email(form_data["email"])
            password = request.form.get("password", "")
            confirm_password = request.form.get("confirm_password", "")

            if name_error:
                errors["full_name"] = name_error
            if email_error:
                errors["email"] = email_error
            password_error = validate_password(password, confirm_password)
            if password_error:
                errors["password"] = password_error

            if email and not email_error:
                existing = User.query.filter_by(email=email).first()
                if existing is not None:
                    errors["email"] = "An account with this email already exists."

            if not errors:
                user = User(
                    full_name=full_name,
                    email=email,
                    email_verified=False,
                    is_active=True,
                    currency="INR",
                    theme="light",
                    is_guest=False,
                    demo_expires_at=None,
                    onboarding_completed=False,
                )
                user.set_password(password)
                try:
                    db.session.add(user)
                    db.session.commit()
                except IntegrityError:
                    db.session.rollback()
                    errors["email"] = "An account with this email already exists."
                else:
                    flash(
                        "Account created successfully. Please sign in to continue.",
                        "success",
                    )
                    return redirect(url_for("login"))

            form_data["full_name"] = full_name or form_data["full_name"]
            form_data["email"] = email or form_data["email"]

        return (
            render_template(
                "auth/register.html",
                errors=errors,
                form_data=form_data,
                active_page="register",
            ),
            400 if errors else 200,
        )


    @app.route("/login", methods=["GET", "POST"])
    def login():
        if current_user.is_authenticated:
            return redirect(url_for("home"))

        errors = {}
        email_value = ""
        next_url = request.args.get("next", "")
        if request.method == "POST":
            email_value = request.form.get("email", "")
            password = request.form.get("password", "")
            remember = request.form.get("remember") == "on"
            normalized_email = validate_login_email(email_value)
            ip = get_client_ip()
            limit_key = f"{ip}|{normalized_email}"
            next_url = request.form.get("next") or request.args.get("next", "")

            limited, retry_after = is_rate_limited("login", limit_key)
            if limited:
                flash(
                    "Too many login attempts. Please wait a few minutes and try again.",
                    "danger",
                )
                response = app.make_response(
                    render_template(
                        "auth/login.html",
                        errors=errors,
                        form_data={"email": email_value},
                        next_url=next_url,
                        active_page="login",
                    )
                )
                response.status_code = 429
                response.headers["Retry-After"] = str(max(1, retry_after))
                return response

            user = None
            if normalized_email and normalized_email != "" and len(normalized_email) <= 255 and password:
                user = User.query.filter_by(email=normalized_email).first()

            valid = bool(
                user is not None
                and user.is_active
                and not user.is_guest
                and user.check_password(password)
            )
            if not valid:
                record_rate_limit_failure(
                    "login",
                    limit_key,
                    LOGIN_RATE_LIMIT_ATTEMPTS,
                    LOGIN_RATE_LIMIT_WINDOW_MINUTES,
                    LOGIN_RATE_LIMIT_LOCK_MINUTES,
                )
                errors["credentials"] = "Invalid email or password."
                flash("Invalid email or password.", "danger")
                return (
                    render_template(
                        "auth/login.html",
                        errors=errors,
                        form_data={"email": email_value},
                        next_url=next_url,
                        active_page="login",
                    ),
                    401,
                )

            clear_rate_limit("login", limit_key)
            user.last_login = utcnow()
            user.last_login_ip = ip
            user.last_login_user_agent = (request.user_agent.string or "")[:255] or None
            db.session.commit()
            login_user(user, remember=remember)
            session["auth_version"] = user.session_version
            session.permanent = True
            flash(f"Welcome back, {user.full_name}.", "success")
            if is_safe_redirect_url(next_url):
                return redirect(next_url)
            return redirect(url_for("home"))

        return render_template(
            "auth/login.html",
            errors=errors,
            form_data={"email": email_value},
            next_url=next_url,
            active_page="login",
        )


    @app.route("/logout", methods=["POST"])
    @login_required
    def logout():
        guest_to_delete = (
            current_user._get_current_object() if current_user.is_guest else None
        )
        logout_user()
        session.clear()
        if guest_to_delete is not None:
            from app.services.demo import delete_guest_user

            delete_guest_user(guest_to_delete)
            flash("Demo session ended and all temporary data was deleted.", "info")
        else:
            flash("You have been signed out.", "info")
        return redirect(url_for("login"))


    @app.route("/forgot-password", methods=["GET", "POST"])
    def forgot_password():
        if current_user.is_authenticated:
            if current_user.is_guest:
                return redirect(url_for("demo.convert_demo"))
            return redirect(url_for("home"))
        from app.utils.security import is_mail_configured

        mail_available = is_mail_configured(app)
        if not mail_available:
            return (
                render_template(
                    "auth/forgot_password.html",
                    errors={},
                    form_data={"email": ""},
                    mail_available=False,
                    active_page="forgot_password",
                ),
                503 if request.method == "POST" else 200,
            )
        errors = {}
        email_value = ""
        if request.method == "POST":
            email_value = request.form.get("email", "")
            email, email_error = validate_email(email_value)
            if email_error:
                errors["email"] = email_error
                return (
                    render_template(
                        "auth/forgot_password.html",
                        errors=errors,
                        form_data={"email": email_value},
                        active_page="forgot_password",
                    ),
                    400,
                )

            ip = get_client_ip()
            limit_key = f"{ip}|{email}"
            limited, _ = is_rate_limited("forgot_password", limit_key)
            if not limited:
                record_rate_limit_failure(
                    "forgot_password",
                    limit_key,
                    EMAIL_RATE_LIMIT_ATTEMPTS,
                    EMAIL_RATE_LIMIT_WINDOW_MINUTES,
                    EMAIL_RATE_LIMIT_LOCK_MINUTES,
                )
                user = User.query.filter_by(email=email, is_active=True).first()
                if user is not None:
                    try:
                        token = create_password_reset_token(user, request_ip=ip)
                        base_url = app.config.get("APP_BASE_URL", "")
                        if base_url:
                            reset_url = f"{base_url}{url_for('reset_password', token=token)}"
                        else:
                            reset_url = url_for(
                                "reset_password", token=token, _external=True
                            )
                        send_password_reset_email(app, user, reset_url)
                    except SQLAlchemyError:
                        db.session.rollback()
                        app.logger.warning(
                            "Could not create password reset token due to a database error."
                        )

            # Same response for existing and non-existing accounts (no enumeration).
            return render_template(
                "auth/forgot_password_sent.html",
                email=email,
                active_page="forgot_password",
            )

        return render_template(
            "auth/forgot_password.html",
            errors=errors,
            form_data={"email": email_value},
            active_page="forgot_password",
        )


    @app.route("/reset-password/<token>", methods=["GET", "POST"])
    def reset_password(token):
        ip = get_client_ip()
        limited, _ = is_rate_limited("reset_password", ip)
        entry = None if limited else find_valid_reset_token(token)

        if limited:
            flash("Too many reset attempts. Please wait and try again.", "danger")
            return (
                render_template(
                    "auth/reset_password.html",
                    valid=False,
                    token=token,
                    errors={},
                    active_page="reset_password",
                ),
                429,
            )
        if entry is None:
            record_rate_limit_failure(
                "reset_password", ip, 10, 15, 15
            )
            return (
                render_template(
                    "auth/reset_password.html",
                    valid=False,
                    token=token,
                    errors={},
                    active_page="reset_password",
                ),
                400,
            )

        errors = {}
        if request.method == "POST":
            password = request.form.get("password", "")
            confirm_password = request.form.get("confirm_password", "")
            password_error = validate_password(password, confirm_password)
            if password_error:
                errors["password"] = password_error
            if not errors:
                try:
                    consume_reset_token(entry, password)
                except SQLAlchemyError:
                    db.session.rollback()
                    flash("Could not reset your password. Please try again.", "danger")
                    return (
                        render_template(
                            "auth/reset_password.html",
                            valid=True,
                            token=token,
                            errors={},
                            active_page="reset_password",
                        ),
                        500,
                    )
                clear_rate_limit("reset_password", ip)
                logout_user()
                session.clear()
                flash(
                    "Your password has been reset. Please sign in with your new password.",
                    "success",
                )
                return redirect(url_for("login"))

        return (
            render_template(
                "auth/reset_password.html",
                valid=True,
                token=token,
                errors=errors,
                active_page="reset_password",
            ),
            400 if errors else 200,
        )


    # ---------------------------------------------------------------------------
    # Expense validation and ownership-scoped queries
    # ---------------------------------------------------------------------------


    def escape_like(value):
        """Escape SQL LIKE wildcards so user search text is matched literally."""
        return value.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")


    def validate_expense_form(form_data):
        """Validate add/edit expense form inputs and return (cleaned_data, errors)."""
        title = form_data.get("title", "").strip()
        amount_raw = form_data.get("amount", "").strip()
        category = form_data.get("category", "").strip()
        date_raw = form_data.get("date", "").strip()
        description = form_data.get("description", "").strip()

        errors = {}
        parsed_amount = None
        parsed_date = None

        if not title:
            errors["title"] = "Expense title is required."
        elif len(title) > 120:
            errors["title"] = "Expense title must be 120 characters or fewer."
        elif any(ord(char) < 32 for char in title):
            errors["title"] = "Expense title cannot contain control characters."

        if not amount_raw:
            errors["amount"] = "Amount is required."
        elif len(amount_raw) > 20:
            errors["amount"] = "Amount is too large. Enter a value below 1,000,000,000."
        else:
            try:
                parsed_float = float(amount_raw)
            except ValueError:
                errors["amount"] = "Please enter a valid numeric amount."
            else:
                if not math.isfinite(parsed_float) or parsed_float <= 0:
                    errors["amount"] = "Amount must be greater than zero."
                elif parsed_float > MAX_EXPENSE_AMOUNT:
                    errors["amount"] = "Amount must be 1,000,000,000 or less."
                else:
                    try:
                        parsed_decimal = Decimal(amount_raw)
                    except InvalidOperation:
                        errors["amount"] = "Please enter a valid numeric amount."
                    else:
                        if not parsed_decimal.is_finite():
                            errors["amount"] = "Amount must be greater than zero."
                        elif parsed_decimal > Decimal(str(MAX_EXPENSE_AMOUNT)):
                            errors["amount"] = "Amount must be 1,000,000,000 or less."
                        elif parsed_decimal.as_tuple().exponent < -2:
                            errors["amount"] = "Amount can have at most two decimal places."
                        else:
                            parsed_amount = float(
                                parsed_decimal.quantize(Decimal("0.01"))
                            )

        if not category:
            errors["category"] = "Please select a category."
        elif category not in CATEGORIES:
            errors["category"] = "Selected category is invalid."

        if not date_raw:
            errors["date"] = "Date is required."
        elif len(date_raw) > 10:
            errors["date"] = "Please enter a valid date (YYYY-MM-DD)."
        else:
            try:
                parsed_date = date.fromisoformat(date_raw)
            except ValueError:
                errors["date"] = "Please enter a valid date (YYYY-MM-DD)."

        if len(description) > 300:
            errors["description"] = "Description must be 300 characters or fewer."
        elif "\x00" in description:
            errors["description"] = "Description contains an invalid character."

        cleaned_data = {
            "title": title,
            "amount": parsed_amount if parsed_amount is not None else amount_raw,
            "category": category,
            "date": parsed_date if parsed_date is not None else date_raw,
            "description": description,
        }
        return cleaned_data, errors


    def flash_validation_errors(errors):
        """Flash each validation error so the user gets clear top-of-page feedback."""
        for message in errors.values():
            flash(message, "danger")


    def _render_expense_form(
        form_title,
        form_subtitle,
        form_action,
        submit_label,
        form_data,
        errors=None,
        status_code=200,
    ):
        """Render the shared Add/Edit expense form template."""
        return (
            render_template(
                "expense_form.html",
                active_page="expenses",
                form_title=form_title,
                form_subtitle=form_subtitle,
                form_action=form_action,
                submit_label=submit_label,
                categories=CATEGORIES,
                form_data=form_data,
                errors=errors or {},
                max_expense_amount=MAX_EXPENSE_AMOUNT,
            ),
            status_code,
        )


    @app.route("/")
    @app.route("/dashboard")
    @login_required
    def home():
        """Render the authenticated user's dashboard only."""
        try:
            (
                summary,
                monthly_trend,
                recent_transactions,
                overall_budget,
                previous_month,
                dashboard_charts,
            ) = build_dashboard_data()
        except SQLAlchemyError:
            db.session.rollback()
            flash(DB_CONNECTION_ERROR_MSG, "danger")
            summary = {
                "total_expenses": 0.0,
                "this_month": 0.0,
                "today": 0.0,
                "transaction_count": 0,
                "monthly_budget": Decimal("0.00"),
                "remaining_budget": None,
                "monthly_income": Decimal("0.00"),
                "expected_income": Decimal("0.00"),
                "recorded_month_expenses": Decimal("0.00"),
                "monthly_interest_paid": Decimal("0.00"),
                "monthly_principal_paid": Decimal("0.00"),
                "total_monthly_expenses": Decimal("0.00"),
                "monthly_savings_contributions": Decimal("0.00"),
                "monthly_savings_withdrawals": Decimal("0.00"),
                "net_savings": Decimal("0.00"),
                "total_outstanding_debt": Decimal("0.00"),
                "monthly_emi_obligations": Decimal("0.00"),
                "monthly_debt_obligations": Decimal("0.00"),
                "available_cash_flow": Decimal("0.00"),
                "savings_rate": None,
                "debt_to_income_ratio": None,
                "upcoming_payments_count": 0,
                "upcoming_payments_total": Decimal("0.00"),
                "upcoming_payments": [],
                "active_debts": 0,
                "overdue_debts": 0,
                "monthly_debt_paid": Decimal("0.00"),
                "savings_goals_count": 0,
                "active_savings_goals_count": 0,
                "completed_savings_goals_count": 0,
                "savings_goals_total_target": Decimal("0.00"),
                "savings_goals_total_saved": Decimal("0.00"),
                "savings_goals_progress_pct": None,
            }
            monthly_trend = {"labels": [], "totals": []}
            recent_transactions = []
            overall_budget = budget_status(None, 0)
            previous_month = {
                "previous_total": Decimal("0.00"),
                "current_total": Decimal("0.00"),
                "change_percent": None,
            }
            dashboard_charts = {
                "monthly": monthly_trend,
                "category": {"labels": [], "totals": []},
                "daily": {"labels": [], "totals": []},
                "budget_vs_actual": {
                    "labels": list(CATEGORIES),
                    "budget": [0.0] * len(CATEGORIES),
                    "actual": [0.0] * len(CATEGORIES),
                },
            }

        return render_template(
            "dashboard.html",
            active_page="dashboard",
            summary=summary,
            monthly_trend=monthly_trend,
            recent_transactions=recent_transactions,
            overall_budget=overall_budget,
            previous_month=previous_month,
            dashboard_charts=dashboard_charts,
        )


    @app.route("/expenses")
    @login_required
    def expenses_page():
        """Display the signed-in user's expenses with DB filtering, sorting & pagination."""
        from sqlalchemy.orm import load_only

        search_query = request.args.get("q", "").strip()
        selected_category = request.args.get("category", "").strip()
        selected_date = request.args.get("date", "").strip()
        sort_mode = request.args.get("sort", "date-desc").strip().lower()
        valid_sorts = {
            "date-desc": (Expense.date.desc(), Expense.id.desc()),
            "date-asc": (Expense.date.asc(), Expense.id.asc()),
            "amount-desc": (Expense.amount.desc(), Expense.id.desc()),
            "amount-asc": (Expense.amount.asc(), Expense.id.asc()),
        }
        if sort_mode not in valid_sorts:
            sort_mode = "date-desc"

        allowed_per_page = (25, 50, 100)
        try:
            per_page = int(request.args.get("per_page", "25"))
        except (TypeError, ValueError):
            per_page = 25
        if per_page not in allowed_per_page:
            per_page = 25

        try:
            page = int(request.args.get("page", "1"))
        except (TypeError, ValueError):
            page = 1
        if page < 1:
            page = 1

        if len(search_query) > MAX_SEARCH_LENGTH:
            flash(
                f"Search text was shortened to {MAX_SEARCH_LENGTH} characters.",
                "warning",
            )
            search_query = search_query[:MAX_SEARCH_LENGTH]

        if selected_category and selected_category not in CATEGORIES:
            flash("Invalid category filter ignored.", "warning")
            selected_category = ""

        parsed_filter_date = None
        if selected_date:
            if len(selected_date) > 10:
                flash("Invalid date filter ignored. Use YYYY-MM-DD format.", "warning")
                selected_date = ""
            else:
                try:
                    parsed_filter_date = date.fromisoformat(selected_date)
                except ValueError:
                    flash(
                        "Invalid date filter ignored. Use YYYY-MM-DD format.",
                        "warning",
                    )
                    selected_date = ""

        conditions = [Expense.user_id == current_user.id]
        if search_query:
            conditions.append(
                Expense.title.ilike(f"%{escape_like(search_query)}%", escape="\\")
            )
        if selected_category:
            conditions.append(Expense.category == selected_category)
        if parsed_filter_date is not None:
            conditions.append(Expense.date == parsed_filter_date)

        expenses = []
        total_count = 0
        filtered_total = 0.0
        avg_spend = 0.0
        top_category = "—"
        top_category_total = 0.0
        total_pages = 1
        page_start = 0
        page_end = 0
        page_window = [1]

        try:
            # Single GROUP BY aggregation across ALL matching rows (not just current page)
            cat_rows = (
                db.session.query(
                    Expense.category,
                    func.count(Expense.id),
                    func.coalesce(func.sum(Expense.amount), 0.0),
                )
                .filter(*conditions)
                .group_by(Expense.category)
                .all()
            )
            total_decimal = Decimal("0.00")
            top_cat_dec = Decimal("0.00")
            for cat_name, cat_cnt, cat_sum in cat_rows:
                total_count += int(cat_cnt or 0)
                cat_dec = to_decimal(cat_sum or 0)
                total_decimal += cat_dec
                if cat_dec > top_cat_dec:
                    top_cat_dec = cat_dec
                    top_category = cat_name or "Others"

            filtered_total = float(total_decimal)
            top_category_total = float(top_cat_dec)
            if total_count > 0:
                avg_spend = float(total_decimal / Decimal(total_count))
                total_pages = max(1, math.ceil(total_count / per_page))
                if page > total_pages:
                    page = total_pages
                offset = (page - 1) * per_page
                expenses = (
                    Expense.query.options(
                        load_only(
                            Expense.id,
                            Expense.title,
                            Expense.description,
                            Expense.category,
                            Expense.date,
                            Expense.amount,
                        )
                    )
                    .filter(*conditions)
                    .order_by(*valid_sorts[sort_mode])
                    .limit(per_page)
                    .offset(offset)
                    .all()
                )
                page_start = offset + 1 if expenses else 0
                page_end = offset + len(expenses)
                win_start = max(1, page - 2)
                win_end = min(total_pages, win_start + 4)
                win_start = max(1, win_end - 4)
                page_window = list(range(win_start, win_end + 1))
            else:
                page = 1
        except SQLAlchemyError:
            db.session.rollback()
            flash(DB_CONNECTION_ERROR_MSG, "danger")

        return render_template(
            "expenses.html",
            active_page="expenses",
            expenses=expenses,
            categories=CATEGORIES,
            search_query=search_query,
            selected_category=selected_category,
            selected_date=selected_date,
            sort_mode=sort_mode,
            per_page=per_page,
            allowed_per_page=allowed_per_page,
            page=page,
            total_pages=total_pages,
            total_count=total_count,
            page_start=page_start,
            page_end=page_end,
            page_window=page_window,
            filtered_total=filtered_total,
            avg_spend=avg_spend,
            top_category=top_category,
            top_category_total=top_category_total,
        )


    @app.route("/expenses/add", methods=["GET", "POST"])
    @login_required
    def add_expense():
        """Render the Add Expense form (GET) or validate and insert for current_user (POST)."""
        if request.method == "POST":
            cleaned_data, errors = validate_expense_form(request.form)
            if errors:
                flash_validation_errors(errors)
                return _render_expense_form(
                    form_title="Add Expense",
                    form_subtitle="Record a new daily expense.",
                    form_action=url_for("add_expense"),
                    submit_label="Save Expense",
                    form_data=request.form,
                    errors=errors,
                    status_code=400,
                )

            # Ownership is always derived from the authenticated session, never a form field.
            new_expense = Expense(
                user_id=current_user.id,
                title=cleaned_data["title"],
                amount=cleaned_data["amount"],
                category=cleaned_data["category"],
                date=cleaned_data["date"],
                description=cleaned_data["description"],
            )

            try:
                db.session.add(new_expense)
                db.session.commit()
            except SQLAlchemyError:
                db.session.rollback()
                flash("Could not save expense due to a database error.", "danger")
                return _render_expense_form(
                    form_title="Add Expense",
                    form_subtitle="Record a new daily expense.",
                    form_action=url_for("add_expense"),
                    submit_label="Save Expense",
                    form_data=request.form,
                    errors={},
                    status_code=500,
                )

            from app.services.finance import get_budget as _get_budget
            from app.utils.orb_events import queue_orb_event

            queue_orb_event("finvora:expense-added", label="Expense recorded")
            try:
                _cat_spend, _month_total = _current_month_spending(current_user.id)
                _budget_row = _get_budget(
                    current_user.id, date.today().year, date.today().month, ""
                )
                _overall_budget = budget_status(
                    _budget_row.amount if _budget_row else None,
                    _month_total,
                )
                if _overall_budget["has_budget"] and _overall_budget["overspent"]:
                    queue_orb_event("finvora:budget-warning", label="Monthly budget exceeded", level="exceeded")
                elif _overall_budget["has_budget"] and _overall_budget["utilization"] >= Decimal("90"):
                    queue_orb_event("finvora:budget-warning", label="Approaching budget limit", level="warning")
            except SQLAlchemyError:
                db.session.rollback()

            flash(f'Added expense "{new_expense.title}".', "success")
            return redirect(url_for("expenses_page"))

        return _render_expense_form(
            form_title="Add Expense",
            form_subtitle="Record a new daily expense.",
            form_action=url_for("add_expense"),
            submit_label="Save Expense",
            form_data={"date": date.today().isoformat()},
        )


    def _get_owned_expense(expense_id):
        return Expense.query.filter_by(
            id=expense_id, user_id=current_user.id
        ).first()


    @app.route("/expenses/<int:expense_id>/edit", methods=["GET", "POST"])
    @login_required
    def edit_expense(expense_id):
        """Edit only an expense owned by the signed-in user."""
        try:
            expense = _get_owned_expense(expense_id)
        except SQLAlchemyError:
            db.session.rollback()
            flash(DB_CONNECTION_ERROR_MSG, "danger")
            return redirect(url_for("expenses_page"))

        if expense is None:
            flash("Expense not found.", "warning")
            return redirect(url_for("expenses_page"))

        if request.method == "POST":
            cleaned_data, errors = validate_expense_form(request.form)
            if errors:
                flash_validation_errors(errors)
                return _render_expense_form(
                    form_title="Edit Expense",
                    form_subtitle="Update your expense details.",
                    form_action=url_for("edit_expense", expense_id=expense_id),
                    submit_label="Update Expense",
                    form_data=request.form,
                    errors=errors,
                    status_code=400,
                )

            expense.title = cleaned_data["title"]
            expense.amount = cleaned_data["amount"]
            expense.category = cleaned_data["category"]
            expense.date = cleaned_data["date"]
            expense.description = cleaned_data["description"]
            # Ensure ownership cannot be changed through the form.
            expense.user_id = current_user.id

            try:
                db.session.commit()
            except SQLAlchemyError:
                db.session.rollback()
                flash("Could not update expense due to a database error.", "danger")
                return _render_expense_form(
                    form_title="Edit Expense",
                    form_subtitle="Update your expense details.",
                    form_action=url_for("edit_expense", expense_id=expense_id),
                    submit_label="Update Expense",
                    form_data=request.form,
                    errors={},
                    status_code=500,
                )

            flash(f'Updated expense "{expense.title}".', "success")
            return redirect(url_for("expenses_page"))

        form_data = {
            "title": expense.title,
            "amount": f"{expense.amount:.2f}",
            "category": expense.category,
            "date": expense.date.isoformat(),
            "description": expense.description,
        }
        return _render_expense_form(
            form_title="Edit Expense",
            form_subtitle="Update your expense details.",
            form_action=url_for("edit_expense", expense_id=expense_id),
            submit_label="Update Expense",
            form_data=form_data,
        )


    @app.route("/expenses/<int:expense_id>/delete", methods=["POST"])
    @login_required
    def delete_expense(expense_id):
        """Permanently delete only an expense owned by the signed-in user."""
        try:
            expense = _get_owned_expense(expense_id)
        except SQLAlchemyError:
            db.session.rollback()
            flash(DB_CONNECTION_ERROR_MSG, "danger")
            return redirect(url_for("expenses_page"))

        if expense is None:
            flash("Expense not found or already deleted.", "warning")
            return redirect(url_for("expenses_page"))

        deleted_title = expense.title
        try:
            db.session.delete(expense)
            db.session.commit()
        except SQLAlchemyError:
            db.session.rollback()
            flash("Could not delete expense due to a database error.", "danger")
            return redirect(url_for("expenses_page"))

        flash(f'Deleted expense "{deleted_title}".', "success")
        return redirect(url_for("expenses_page"))


    @app.route("/reports")
    @login_required
    def reports_page():
        """Render user-scoped analytics, Chart.js visualizations, and filters."""
        filters, warnings = parse_report_filters(request.args)
        for warning_msg in warnings:
            flash(warning_msg, "warning")

        try:
            report_data = build_reports_data(filters, current_user.id)
            available_years = get_available_years(current_user.id)
        except SQLAlchemyError:
            db.session.rollback()
            flash("Could not load report analytics due to a database error.", "danger")
            report_data = {
                "financial_summary": {
                    "total_spending": 0.0,
                    "transaction_count": 0,
                    "highest_expense": None,
                    "lowest_expense": None,
                },
                "monthly_analytics": {
                    "active_months_count": 0,
                    "current_month_total": 0.0,
                    "highest_month": None,
                    "average_monthly": 0.0,
                    "rows": [],
                },
                "category_breakdown": [],
                "chart_payload": {
                    "monthly": {"labels": [], "totals": []},
                    "category": {"labels": [], "totals": [], "percentages": []},
                    "daily": {"labels": [], "totals": []},
                },
            }
            available_years = [date.today().year]

        from app.services.reporting import REPORT_TYPES

        return render_template(
            "reports.html",
            active_page="reports",
            filters=filters,
            categories=CATEGORIES,
            month_choices=MONTH_CHOICES,
            available_years=available_years,
            report_types=REPORT_TYPES,
            **report_data,
        )


    @app.route("/reports/export")
    @login_required
    def export_reports_csv():
        """Download the signed-in user's filtered expenses as a CSV file."""
        filters, _ = parse_report_filters(request.args)
        try:
            csv_content = generate_expenses_csv(filters, current_user.id)
        except SQLAlchemyError:
            db.session.rollback()
            flash("Could not export CSV report due to a database error.", "danger")
            return redirect(url_for("reports_page"))

        filename = f"expense_report_{date.today().isoformat()}.csv"
        return Response(
            csv_content,
            mimetype="text/csv; charset=utf-8",
            headers={
                "Content-Disposition": f'attachment; filename="{filename}"',
                "Cache-Control": "no-store",
            },
        )


    # ---------------------------------------------------------------------------
    # Monthly budgets
    # ---------------------------------------------------------------------------


    def _parse_budget_period(default_today=True):
        today = date.today()
        query_year = request.args.get("year", request.form.get("year", ""))
        query_month = request.args.get("month", request.form.get("month", ""))
        try:
            year = int(query_year) if query_year else today.year
        except ValueError:
            year = today.year
        try:
            month = int(query_month) if query_month else today.month
        except ValueError:
            month = today.month
        if not (1900 <= year <= 2100):
            year = today.year
        if not (1 <= month <= 12):
            month = today.month
        return year, month


    @app.route("/budget", methods=["GET", "POST"])
    @login_required
    def budget_page():
        """Set, edit, and review monthly overall and category budgets."""
        year, month = _parse_budget_period()
        errors = {}

        if request.method == "POST":
            category = request.form.get("category", "").strip()
            if category and category not in CATEGORIES:
                errors["category"] = "Selected category is invalid."
            amount, amount_error = parse_decimal_amount(
                request.form.get("amount", ""), allow_zero=True
            )
            if amount_error:
                errors["amount"] = amount_error
            if errors:
                for message in errors.values():
                    flash(message, "danger")
            else:
                try:
                    upsert_budget(current_user.id, year, month, category, amount)
                except SQLAlchemyError:
                    db.session.rollback()
                    flash("Could not save the budget due to a database error.", "danger")
                else:
                    from app.utils.orb_events import queue_orb_event

                    if not category:
                        try:
                            _, _m_total = _current_month_spending(current_user.id)
                            _b_status = budget_status(amount, _m_total)
                            if _b_status["has_budget"] and _b_status["overspent"]:
                                queue_orb_event("finvora:budget-warning", label="Monthly budget exceeded", level="exceeded")
                            elif _b_status["has_budget"] and _b_status["utilization"] >= Decimal("90"):
                                queue_orb_event("finvora:budget-warning", label="Approaching budget limit", level="warning")
                            else:
                                queue_orb_event("finvora:financial-data-updated", label="Budget updated")
                        except SQLAlchemyError:
                            db.session.rollback()
                    label = category or "Overall monthly"
                    flash(f"{label} budget saved for {month:02d}/{year}.", "success")
                    return redirect(url_for("budget_page", year=year, month=month))

        try:
            start, end = month_date_range(year, month)
            spending_rows = (
                db.session.query(
                    Expense.category,
                    func.coalesce(func.sum(Expense.amount), 0.0),
                )
                .filter(
                    Expense.user_id == current_user.id,
                    Expense.date >= start,
                    Expense.date <= end,
                )
                .group_by(Expense.category)
                .all()
            )
            category_spending = {cat: to_decimal(total) for cat, total in spending_rows}
            overall_status, category_budgets = budget_form_rows(
                current_user.id, year, month, category_spending
            )

            # Six-month budget history (newest first).
            history = []
            for offset in range(0, -6, -1):
                h_year, h_month = _shift_month(year, month, offset)
                h_start, h_end = month_date_range(h_year, h_month)
                spent_raw = (
                    db.session.query(func.coalesce(func.sum(Expense.amount), 0.0))
                    .filter(
                        Expense.user_id == current_user.id,
                        Expense.date >= h_start,
                        Expense.date <= h_end,
                    )
                    .scalar()
                )
                h_spent = to_decimal(spent_raw)
                h_overall_row = Budget.query.filter_by(
                    user_id=current_user.id, year=h_year, month=h_month, category=""
                ).first()
                h_status = budget_status(
                    h_overall_row.amount if h_overall_row else None, h_spent
                )
                history.append(
                    {
                        "year": h_year,
                        "month": h_month,
                        "label": datetime(h_year, h_month, 1).strftime("%B %Y"),
                        "budget": h_status["monthly_budget"],
                        "spent": h_spent,
                        "status": h_status,
                    }
                )
        except SQLAlchemyError:
            db.session.rollback()
            flash("Could not load budgets due to a database error.", "danger")
            category_spending = {}
            overall_status, category_budgets = budget_form_rows(
                current_user.id, year, month, {}
            )
            history = []

        return render_template(
            "budget.html",
            active_page="budget",
            year=year,
            month=month,
            month_name=datetime(year, month, 1).strftime("%B"),
            categories=CATEGORIES,
            overall_status=overall_status,
            category_budgets=category_budgets,
            history=history,
            errors=errors,
            max_budget_amount=MAX_BUDGET_AMOUNT,
        )


    # ---------------------------------------------------------------------------
    # Profile, settings, and password management
    # ---------------------------------------------------------------------------


    def _profile_context(**extra):
        context = {
            "member_since": current_user.created_at,
            "last_login": current_user.last_login,
            "last_login_ip": current_user.last_login_ip,
            "last_login_user_agent": current_user.last_login_user_agent,
            "currency_options": CURRENCIES,
            "theme_options": THEMES,
            "errors": {},
        }
        context.update(extra)
        return context


    @app.route("/profile", methods=["GET", "POST"])
    @login_required
    def profile_page():
        errors = {}
        if request.method == "POST":
            if current_user.is_guest:
                flash("Profile edits are disabled in Guest Demo Mode. Create a free account to save your profile.", "info")
                return redirect(url_for("demo.convert_demo"))
            full_name, name_error = validate_full_name(request.form.get("full_name", ""))
            currency = request.form.get("currency", "INR").strip().upper()
            theme = request.form.get("theme", "light").strip().lower()
            if name_error:
                errors["full_name"] = name_error
            if currency not in CURRENCIES:
                errors["currency"] = "Please choose a supported currency."
            if theme not in THEMES:
                errors["theme"] = "Please choose a valid theme."
            if not errors:
                try:
                    current_user.full_name = full_name
                    current_user.currency = currency
                    current_user.theme = theme
                    current_user.updated_at = utcnow()
                    db.session.commit()
                except SQLAlchemyError:
                    db.session.rollback()
                    flash("Could not update your profile. Please try again.", "danger")
                else:
                    flash("Profile updated successfully.", "success")
                    return redirect(url_for("profile_page"))
            else:
                for message in errors.values():
                    flash(message, "danger")

        return render_template(
            "profile.html",
            **_profile_context(errors=errors),
            active_page="profile",
        )


    @app.route("/settings")
    @login_required
    def settings_page():
        """Render account settings and preferences."""
        return render_template(
            "settings.html",
            **_profile_context(),
            active_page="settings",
        )


    @app.route("/change-password", methods=["GET", "POST"])
    @login_required
    def change_password():
        errors = {}
        user = current_user._get_current_object()
        if request.method == "POST":
            current_password = request.form.get("current_password", "")
            new_password = request.form.get("new_password", "")
            confirm_password = request.form.get("confirm_password", "")
            if not user.check_password(current_password):
                errors["current_password"] = "Current password is incorrect."
            new_error = validate_password(new_password, confirm_password)
            if new_error:
                errors["new_password"] = new_error
            elif new_password == current_password:
                errors["new_password"] = "New password must be different from the current password."

            if not errors:
                try:
                    user.set_password(new_password)
                    user.session_version = (user.session_version or 1) + 1
                    user.updated_at = utcnow()
                    db.session.commit()
                    # Keep this device signed in while invalidating other sessions.
                    login_user(user)
                    session["auth_version"] = user.session_version
                    session.permanent = True
                except SQLAlchemyError:
                    db.session.rollback()
                    flash("Could not change your password. Please try again.", "danger")
                else:
                    flash(
                        "Password changed successfully. Other devices have been signed out.",
                        "success",
                    )
                    return redirect(url_for("profile_page"))
            else:
                for message in errors.values():
                    flash(message, "danger")

        return (
            render_template(
                "change_password.html",
                errors=errors,
                active_page="profile",
            ),
            400 if errors else 200,
        )


    @app.route("/logout-all", methods=["POST"])
    @login_required
    def logout_all():
        try:
            current_user.session_version = (current_user.session_version or 1) + 1
            current_user.updated_at = utcnow()
            db.session.commit()
        except SQLAlchemyError:
            db.session.rollback()
            flash("Could not sign out other devices. Please try again.", "danger")
            return redirect(url_for("profile_page"))
        logout_user()
        session.clear()
        flash("You have been signed out from all devices.", "info")
        return redirect(url_for("login"))


    @app.route("/profile/theme", methods=["POST"])
    @login_required
    def update_theme():
        payload = request.get_json(silent=True) or request.form
        theme = (payload.get("theme", "") or "").strip().lower()
        if theme not in THEMES:
            return jsonify({"ok": False, "error": "Invalid theme"}), 400
        try:
            current_user.theme = theme
            current_user.updated_at = utcnow()
            db.session.commit()
        except SQLAlchemyError:
            db.session.rollback()
            return jsonify({"ok": False, "error": "Database error"}), 500
        return jsonify({"ok": True, "theme": theme})


