"""Guest Demo Mode routes: passwordless /demo, reset, conversion, and onboarding."""

from flask import (
    Blueprint,
    current_app,
    flash,
    redirect,
    render_template,
    request,
    session,
    url_for,
)
from flask_login import current_user, login_required, login_user, logout_user
from sqlalchemy.exc import IntegrityError, SQLAlchemyError

from app.extensions import db
from app.models import User, utcnow
from app.services.demo import (
    DEMO_CREATE_RATE_LIMIT,
    DEMO_RESET_RATE_LIMIT,
    cleanup_expired_guests,
    convert_guest_to_registered,
    count_visitor_created_transactions,
    create_guest_user,
    delete_guest_user,
    reset_guest_demo,
)
from app.utils.security import (
    get_client_ip,
    is_rate_limited,
    record_rate_limit_failure,
    validate_email,
    validate_full_name,
    validate_password,
)

bp = Blueprint("demo", __name__)


@bp.route("/demo", methods=["GET", "POST"])
def start_demo():
    """Start (or resume) an isolated 30-minute passwordless guest demo session."""
    cleanup_expired_guests()

    if current_user.is_authenticated:
        if current_user.is_guest and not current_user.is_demo_expired:
            return redirect(url_for("home"))
        if not current_user.is_guest:
            flash("You are already signed in to your registered account.", "info")
            return redirect(url_for("home"))
        # Expired guest session
        expired = current_user._get_current_object()
        logout_user()
        session.clear()
        delete_guest_user(expired)

    ip = get_client_ip()
    limit_key = f"ip:{ip}"
    limited, retry_after = is_rate_limited("demo_create", limit_key)
    if limited:
        flash(
            f"Too many demo sessions started recently. Please wait {retry_after}s and try again.",
            "warning",
        )
        return redirect(url_for("login")), 429

    max_attempts, window_min, lock_min = DEMO_CREATE_RATE_LIMIT
    record_rate_limit_failure("demo_create", limit_key, max_attempts, window_min, lock_min)

    try:
        guest = create_guest_user()
    except SQLAlchemyError:
        db.session.rollback()
        flash("Could not start demo mode right now. Please try again.", "danger")
        return redirect(url_for("login"))

    session.clear()
    login_user(guest, remember=False)
    session.permanent = False
    session["auth_version"] = guest.session_version or 1
    session["is_guest_demo"] = True
    flash(
        "Welcome to Live Demo Mode! Explore 3 months of sample Indian finances (30-minute private session).",
        "info",
    )
    return redirect(url_for("home"))


@bp.route("/demo/reset", methods=["POST"])
@login_required
def reset_demo():
    """Reset the active guest visitor's demo data to the clean 3-month sample set."""
    if not current_user.is_guest:
        flash("Demo reset is only available in Guest Demo Mode.", "warning")
        return redirect(url_for("home"))

    key = f"guest:{current_user.id}"
    limited, retry_after = is_rate_limited("demo_reset", key)
    if limited:
        flash(f"Please wait {retry_after}s before resetting the demo again.", "warning")
        return redirect(url_for("home"))
    max_attempts, window_min, lock_min = DEMO_RESET_RATE_LIMIT
    record_rate_limit_failure("demo_reset", key, max_attempts, window_min, lock_min)

    try:
        reset_guest_demo(current_user._get_current_object())
        flash("Demo workspace reset to fresh 3-month sample data (30 minutes remaining).", "success")
    except (SQLAlchemyError, ValueError):
        db.session.rollback()
        flash("Could not reset the demo workspace right now.", "danger")
    return redirect(url_for("home"))


@bp.route("/demo/exit", methods=["POST"])
@login_required
def exit_demo():
    """End the guest session and immediately delete all temporary demo records."""
    if not current_user.is_guest:
        return redirect(url_for("home"))
    guest = current_user._get_current_object()
    logout_user()
    session.clear()
    delete_guest_user(guest)
    flash("Demo session ended and all temporary data was deleted.", "info")
    return redirect(url_for("login"))


@bp.route("/demo/convert", methods=["GET", "POST"])
def convert_demo():
    """Convert an active guest demo into a permanent registered account."""
    if not current_app.config.get("ALLOW_PUBLIC_REGISTRATION", True):
        flash("Public registration is currently disabled.", "warning")
        return redirect(url_for("login"))

    if not current_user.is_authenticated or not current_user.is_guest:
        return redirect(url_for("register"))

    if current_user.is_demo_expired:
        expired = current_user._get_current_object()
        logout_user()
        session.clear()
        delete_guest_user(expired)
        flash("Your demo session expired. Create a free account or start a new demo.", "warning")
        return redirect(url_for("register"))

    visitor_expenses, visitor_incomes = count_visitor_created_transactions(current_user.id)
    visitor_total = visitor_expenses + visitor_incomes
    errors = {}
    form_data = {"full_name": "", "email": "", "keep_demo_data": False}

    if request.method == "POST":
        form_data["full_name"] = request.form.get("full_name", "")
        form_data["email"] = request.form.get("email", "")
        keep_demo_data = request.form.get("keep_demo_data") in {"1", "true", "on", "yes"}
        form_data["keep_demo_data"] = keep_demo_data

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
            if User.query.filter_by(email=email).first() is not None:
                errors["email"] = "An account with this email already exists."

        if not errors:
            guest = current_user._get_current_object()
            try:
                new_user, moved_exp, moved_inc = convert_guest_to_registered(
                    guest_user=guest,
                    full_name=full_name,
                    email=email,
                    password=password,
                    keep_visitor_data=keep_demo_data,
                )
            except IntegrityError:
                db.session.rollback()
                errors["email"] = "An account with this email already exists."
            except ValueError as exc:
                db.session.rollback()
                logout_user()
                session.clear()
                flash(str(exc), "warning")
                return redirect(url_for("register"))
            except SQLAlchemyError:
                db.session.rollback()
                flash("Could not create your account right now. Please try again.", "danger")
                return (
                    render_template(
                        "auth/convert_demo.html",
                        errors=errors,
                        form_data=form_data,
                        visitor_expenses=visitor_expenses,
                        visitor_incomes=visitor_incomes,
                        visitor_total=visitor_total,
                        active_page="register",
                    ),
                    500,
                )
            else:
                # Invalidate guest session and sign in to permanent account.
                logout_user()
                session.clear()
                login_user(new_user, remember=False)
                session.permanent = True
                session["auth_version"] = new_user.session_version or 1
                new_user.last_login = utcnow()
                new_user.last_login_ip = get_client_ip()
                new_user.last_login_user_agent = (request.headers.get("User-Agent") or "")[:255] or None
                db.session.commit()

                if keep_demo_data and (moved_exp or moved_inc):
                    flash(
                        f"Account created! Kept {moved_exp} expense(s) and {moved_inc} income(s) you added during the demo. Sample data was excluded.",
                        "success",
                    )
                else:
                    flash("Welcome to Finvora! Your permanent account is ready with a clean slate.", "success")
                return redirect(url_for("home"))

        form_data["full_name"] = full_name or form_data["full_name"]
        form_data["email"] = email or form_data["email"]

    return (
        render_template(
            "auth/convert_demo.html",
            errors=errors,
            form_data=form_data,
            visitor_expenses=visitor_expenses,
            visitor_incomes=visitor_incomes,
            visitor_total=visitor_total,
            active_page="register",
        ),
        400 if errors else 200,
    )


@bp.route("/onboarding/dismiss", methods=["POST"])
@login_required
def dismiss_onboarding():
    """Persist dismissal of the new registered user onboarding checklist."""
    if not current_user.is_guest:
        try:
            current_user.onboarding_completed = True
            current_user.updated_at = utcnow()
            db.session.commit()
        except SQLAlchemyError:
            db.session.rollback()
    return redirect(url_for("home"))
