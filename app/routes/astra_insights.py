"""Phase 10D routes: ASTRA insights dashboard, alerts, summaries and exports."""

import json
import time
from datetime import date
from decimal import Decimal, InvalidOperation

from flask import (
    Blueprint,
    Response,
    jsonify,
    render_template,
    request,
)
from flask_login import current_user, login_required
from sqlalchemy.exc import SQLAlchemyError

from app.ai.alerts_engine import (
    get_or_create_preferences,
    list_alerts,
    mark_alert_read,
    mark_all_read,
    dismiss_alert,
    preferences_payload,
    refresh_alerts,
    snooze_alert,
    update_preferences,
)
from app.ai.anomaly_engine import (
    restore_anomaly_decision,
    set_anomaly_decision,
)
from app.ai.debt_intelligence import debt_intelligence
from app.ai.insights_service import (
    get_insights_data,
    insights_csv,
    insights_pdf,
    persist_insights_snapshots,
)
from app.ai.language_parser import today_ist
from app.ai.monthly_summary import (
    generate_monthly_summary,
    monthly_summary_csv,
    monthly_summary_pdf,
)
from app.utils.database import db

bp = Blueprint("astra_insights", __name__, url_prefix="/astra/insights")


def _wants_json_error(message, status=400):
    return jsonify({"ok": False, "error": message}), status


def _bool_arg(name, default=False):
    raw = request.args.get(name)
    if raw is None:
        return default
    return str(raw).strip().lower() in {"1", "true", "yes", "on"}


def _parse_iso_date(raw, label):
    if not raw:
        return None, None
    try:
        return date.fromisoformat(str(raw).strip()), None
    except ValueError:
        return None, f"{label} must be a valid date (YYYY-MM-DD)."


def _filter_args():
    preset = (request.args.get("preset") or "current_month").strip()
    start_date, error = _parse_iso_date(request.args.get("start_date"), "start_date")
    if error:
        return None, error
    end_date, error = _parse_iso_date(request.args.get("end_date"), "end_date")
    if error:
        return None, error
    return {"preset": preset, "start_date": start_date, "end_date": end_date}, None


def _parse_non_negative_decimal(raw, label):
    if raw is None or str(raw).strip() == "":
        return None, None
    try:
        value = Decimal(str(raw).strip())
    except (InvalidOperation, ValueError):
        return None, f"{label} must be a valid number."
    if not value.is_finite() or value < 0:
        return None, f"{label} must be zero or greater."
    if value > Decimal("100000000"):
        return None, f"{label} is too large."
    return value, None


@bp.route("", methods=["GET"])
@login_required
def insights_page():
    user_id = current_user.id
    bootstrap = {
        "initial": None,
        "preferences": None,
        "userId": user_id,
        "displayName": current_user.full_name or "User",
        "currencySymbol": current_user.display_currency_symbol
        if hasattr(current_user, "display_currency_symbol")
        else "₹",
        "alertsError": None,
    }
    try:
        refresh_alerts(user_id)
        data = get_insights_data(user_id, preset="current_month")
        persist_insights_snapshots(user_id, data)
        bootstrap["preferences"] = preferences_payload(user_id)
        bootstrap["initial"] = data
    except SQLAlchemyError:
        db.session.rollback()
    except Exception:
        db.session.rollback()
        from flask import current_app
        current_app.logger.exception("Failed to bootstrap Finvora Insights page.")
    return render_template(
        "astra_insights.html",
        active_page="astra_insights",
        insights_bootstrap=bootstrap,
    )


@bp.route("/api/overview", methods=["GET"])
@login_required
def insights_overview():
    started = time.perf_counter()
    filters, error = _filter_args()
    if error:
        return _wants_json_error(error, 400)
    try:
        data = get_insights_data(
            current_user.id,
            preset=filters["preset"],
            start_date=filters["start_date"],
            end_date=filters["end_date"],
            force=_bool_arg("refresh"),
        )
        if _bool_arg("persist"):
            persist_insights_snapshots(current_user.id, data)
    except ValueError as exc:
        return _wants_json_error(str(exc), 400)
    except SQLAlchemyError:
        db.session.rollback()
        return _wants_json_error("Could not load insights.", 500)
    elapsed = round((time.perf_counter() - started) * 1000.0, 2)
    response = jsonify(
        {
            "ok": True,
            "data": data,
            "timing_ms": elapsed,
        }
    )
    response.headers["X-Response-Time-Ms"] = str(elapsed)
    response.headers["Cache-Control"] = "no-store"
    return response


@bp.route("/api/alerts", methods=["GET"])
@login_required
def alerts_list():
    if _bool_arg("refresh"):
        try:
            refresh_alerts(current_user.id)
        except SQLAlchemyError:
            db.session.rollback()
            return _wants_json_error("Could not refresh alerts.", 500)
    status = (request.args.get("status") or "").strip() or None
    category = (request.args.get("category") or "").strip() or None
    include_history = not _bool_arg("hide_history")
    payload = list_alerts(
        current_user.id,
        status=status,
        category=category,
        include_history=include_history,
    )
    response = jsonify({"ok": True, "data": payload})
    response.headers["Cache-Control"] = "no-store"
    return response


@bp.route("/api/alerts/refresh", methods=["POST"])
@login_required
def alerts_refresh():
    try:
        result = refresh_alerts(current_user.id)
        payload = list_alerts(current_user.id)
    except SQLAlchemyError:
        db.session.rollback()
        return _wants_json_error("Could not refresh alerts.", 500)
    return jsonify({"ok": True, "data": {**payload, "refresh": result}})


@bp.route("/api/alerts/<int:alert_id>/read", methods=["POST"])
@login_required
def alert_read(alert_id):
    try:
        row = mark_alert_read(current_user.id, alert_id)
    except SQLAlchemyError:
        db.session.rollback()
        return _wants_json_error("Could not update alert.", 500)
    if row is None:
        return _wants_json_error("Alert not found.", 404)
    return jsonify({"ok": True, "alert": row})


@bp.route("/api/alerts/<int:alert_id>/dismiss", methods=["POST"])
@login_required
def alert_dismiss(alert_id):
    try:
        row = dismiss_alert(current_user.id, alert_id)
    except SQLAlchemyError:
        db.session.rollback()
        return _wants_json_error("Could not update alert.", 500)
    if row is None:
        return _wants_json_error("Alert not found.", 404)
    return jsonify({"ok": True, "alert": row})


@bp.route("/api/alerts/<int:alert_id>/snooze", methods=["POST"])
@login_required
def alert_snooze(alert_id):
    payload = request.get_json(silent=True) or request.form or {}
    hours = payload.get("hours")
    try:
        row = snooze_alert(current_user.id, alert_id, hours)
    except ValueError as exc:
        return _wants_json_error(str(exc), 400)
    except SQLAlchemyError:
        db.session.rollback()
        return _wants_json_error("Could not update alert.", 500)
    if row is None:
        return _wants_json_error("Alert not found.", 404)
    return jsonify({"ok": True, "alert": row})


@bp.route("/api/alerts/read-all", methods=["POST"])
@login_required
def alerts_read_all():
    try:
        updated = mark_all_read(current_user.id)
    except SQLAlchemyError:
        db.session.rollback()
        return _wants_json_error("Could not update alerts.", 500)
    return jsonify({"ok": True, "updated": updated})


@bp.route("/api/alerts/preferences", methods=["GET"])
@login_required
def alerts_preferences_get():
    try:
        pref = get_or_create_preferences(current_user.id)
        payload = preferences_payload(current_user.id)
    except SQLAlchemyError:
        db.session.rollback()
        return _wants_json_error("Could not load alert preferences.", 500)
    return jsonify({"ok": True, "preferences": payload, "timezone": pref.timezone})


@bp.route("/api/alerts/preferences", methods=["PATCH", "POST"])
@login_required
def alerts_preferences_update():
    payload = request.get_json(silent=True)
    if not isinstance(payload, dict):
        payload = request.form.to_dict(flat=True)
    try:
        _pref, errors = update_preferences(current_user.id, payload)
    except SQLAlchemyError:
        db.session.rollback()
        return _wants_json_error("Could not save alert preferences.", 500)
    if errors:
        return jsonify({"ok": False, "errors": errors}), 400
    return jsonify({"ok": True, "preferences": preferences_payload(current_user.id)})


@bp.route("/api/anomalies/<string:fingerprint>/decision", methods=["POST"])
@login_required
def anomaly_decision(fingerprint):
    payload = request.get_json(silent=True) or request.form.to_dict() or {}
    decision = str(payload.get("decision") or "").strip().lower()
    note = str(payload.get("note") or "")[:500]
    if decision not in {"expected", "dismissed", "restore"}:
        return _wants_json_error("Decision must be expected, dismissed or restore.", 400)
    if not fingerprint or len(fingerprint) > 80:
        return _wants_json_error("Invalid anomaly fingerprint.", 400)
    try:
        if decision == "restore":
            restore_anomaly_decision(current_user.id, fingerprint)
        else:
            set_anomaly_decision(current_user.id, fingerprint, decision, note)
    except ValueError as exc:
        return _wants_json_error(str(exc), 400)
    except SQLAlchemyError:
        db.session.rollback()
        return _wants_json_error("Could not save anomaly decision.", 500)
    return jsonify({"ok": True, "fingerprint": fingerprint, "decision": decision})


@bp.route("/api/debt/scenario", methods=["POST"])
@login_required
def debt_scenario():
    payload = request.get_json(silent=True) or request.form.to_dict() or {}
    extra, error = _parse_non_negative_decimal(payload.get("extra_monthly"), "extra_monthly")
    if error:
        return _wants_json_error(error, 400)
    custom, error = _parse_non_negative_decimal(
        payload.get("custom_extra_monthly"), "custom_extra_monthly"
    )
    if error:
        return _wants_json_error(error, 400)
    penalty, error = _parse_non_negative_decimal(
        payload.get("prepayment_penalty"), "prepayment_penalty"
    )
    if error:
        return _wants_json_error(error, 400)
    try:
        data = debt_intelligence(
            current_user.id,
            extra_monthly=extra,
            custom_extra_monthly=custom,
            prepayment_penalty=penalty if penalty is not None else Decimal("0"),
            include_savings=True,
        )
    except ValueError as exc:
        return _wants_json_error(str(exc), 400)
    except SQLAlchemyError:
        db.session.rollback()
        return _wants_json_error("Could not simulate debt scenarios.", 500)
    return jsonify({"ok": True, "data": data})


def _summary_parameters():
    year = request.args.get("year")
    month = request.args.get("month")
    try:
        year = int(year) if year not in (None, "") else None
        month = int(month) if month not in (None, "") else None
    except (TypeError, ValueError):
        return None, "Year and month must be numbers."
    if month is not None and not 1 <= month <= 12:
        return None, "Month must be between 1 and 12."
    if year is not None and not 1990 <= year <= 2100:
        return None, "Year is out of range."
    if (year is None) != (month is None):
        return None, "Provide both year and month, or neither."
    return (year, month), None


@bp.route("/api/monthly-summary", methods=["GET"])
@login_required
def monthly_summary():
    params, error = _summary_parameters()
    if error:
        return _wants_json_error(error, 400)
    year, month = params
    language = (request.args.get("language") or "en").strip().lower()
    use_local_ai = _bool_arg("use_local_ai")
    try:
        summary = generate_monthly_summary(
            current_user.id,
            year=year,
            month=month,
            language=language,
            use_local_ai=use_local_ai,
            persist=True,
            allow_rewrite=use_local_ai,
            user_name=current_user.full_name or "",
        )
    except ValueError as exc:
        return _wants_json_error(str(exc), 400)
    except SQLAlchemyError:
        db.session.rollback()
        return _wants_json_error("Could not generate monthly summary.", 500)
    return jsonify({"ok": True, "summary": summary})


@bp.route("/api/monthly-summary/<string:export_format>", methods=["GET"])
@login_required
def monthly_summary_export(export_format):
    if export_format not in {"csv", "pdf"}:
        return _wants_json_error("Unsupported export format.", 404)
    params, error = _summary_parameters()
    if error:
        return _wants_json_error(error, 400)
    year, month = params
    try:
        summary = generate_monthly_summary(
            current_user.id,
            year=year,
            month=month,
            language="en",
            use_local_ai=False,
            persist=False,
            allow_rewrite=False,
            user_name=current_user.full_name or "",
        )
        if export_format == "pdf":
            content = monthly_summary_pdf(summary, current_user.full_name or "User")
            mimetype = "application/pdf"
        else:
            content = monthly_summary_csv(summary, current_user.full_name or "User")
            mimetype = "text/csv; charset=utf-8"
    except ValueError as exc:
        return _wants_json_error(str(exc), 400)
    except SQLAlchemyError:
        db.session.rollback()
        return _wants_json_error("Could not export monthly summary.", 500)
    filename = f"monthly_summary_{summary['year']}_{summary['month']:02d}.{export_format}"
    return Response(
        content,
        mimetype=mimetype,
        headers={
            "Content-Disposition": f'attachment; filename="{filename}"',
            "Cache-Control": "no-store",
        },
    )


@bp.route("/api/export/<string:export_format>", methods=["GET"])
@login_required
def insights_export(export_format):
    if export_format not in {"csv", "pdf"}:
        return _wants_json_error("Unsupported export format.", 404)
    filters, error = _filter_args()
    if error:
        return _wants_json_error(error, 400)
    try:
        data = get_insights_data(
            current_user.id,
            preset=filters["preset"],
            start_date=filters["start_date"],
            end_date=filters["end_date"],
        )
        if export_format == "pdf":
            content = insights_pdf(data, current_user.full_name or "User")
            mimetype = "application/pdf"
        else:
            content = insights_csv(data, current_user.full_name or "User")
            mimetype = "text/csv; charset=utf-8"
    except ValueError as exc:
        return _wants_json_error(str(exc), 400)
    except SQLAlchemyError:
        db.session.rollback()
        return _wants_json_error("Could not export insights.", 500)
    filename = f"astra_insights_{data['as_of_date']}.{export_format}"
    return Response(
        content,
        mimetype=mimetype,
        headers={
            "Content-Disposition": f'attachment; filename="{filename}"',
            "Cache-Control": "no-store",
        },
    )
