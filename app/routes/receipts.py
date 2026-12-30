"""Phase 11 routes: Local Receipt Scanner and OCR API & pages."""

import io

from flask import (
    Blueprint,
    abort,
    jsonify,
    render_template,
    request,
    send_file,
    url_for,
)
from flask_login import current_user, login_required
from sqlalchemy import func

from app.utils.database import db
from app.models import CATEGORIES, CURRENCIES, ReceiptScan
from app.receipts.config import load_receipt_config
from app.receipts.ocr_engine import get_ocr_status
from app.receipts.service import (
    ALLOWED_PAYMENT_METHODS,
    ReceiptServiceError,
    confirm_receipt_scan,
    delete_receipt_scan,
    discard_receipt_scan,
    list_user_scans,
    rescan_receipt,
    scan_receipt_upload,
    serialize_scan,
)
from app.receipts.storage import read_receipt_file
from app.utils.security import is_rate_limited, record_rate_limit_failure

bp = Blueprint("receipts", __name__, url_prefix="/receipts")

_SCAN_RATE_SCOPE = "receipt_scan"


def _get_owned_scan(scan_id: int) -> ReceiptScan:
    scan = ReceiptScan.query.filter_by(id=scan_id, user_id=current_user.id).first()
    if scan is None:
        abort(404)
    return scan


def _json_error(message: str, status: int = 400, code: str = "receipt_error", **extra):
    body = {"ok": False, "error": message, "code": code}
    body.update(extra)
    return jsonify(body), status


def _check_scan_rate_limit(cfg):
    key = f"user:{current_user.id}"
    limited, retry_after = is_rate_limited(_SCAN_RATE_SCOPE, key)
    if limited:
        response = jsonify(
            {
                "ok": False,
                "error": f"Too many receipt scans in a short window. Try again in {retry_after}s.",
                "code": "rate_limited",
                "retry_after": retry_after,
            }
        )
        response.status_code = 429
        response.headers["Retry-After"] = str(retry_after)
        return response
    record_rate_limit_failure(
        _SCAN_RATE_SCOPE,
        key,
        max_attempts=cfg.rate_limit_scans,
        window_minutes=cfg.rate_limit_window_minutes,
        lock_minutes=1,
    )
    return None


@bp.route("", methods=["GET"])
@bp.route("/<int:scan_id>", methods=["GET"])
@login_required
def receipts_page(scan_id=None):
    cfg = load_receipt_config()
    ocr_status = get_ocr_status(cfg)
    initial_scan = None
    if scan_id is not None:
        scan = _get_owned_scan(scan_id)
        initial_scan = serialize_scan(scan, include_raw_text=True)

    recent_scans = [
        serialize_scan(item, include_raw_text=False)
        for item in list_user_scans(current_user.id, limit=25)
    ]

    status_counts = dict(
        db.session.query(ReceiptScan.status, func.count(ReceiptScan.id))
        .filter(ReceiptScan.user_id == current_user.id)
        .group_by(ReceiptScan.status)
        .all()
    )

    bootstrap = {
        "ocrStatus": ocr_status,
        "initialScan": initial_scan,
        "recentScans": recent_scans,
        "categories": list(CATEGORIES),
        "currencies": list(CURRENCIES.keys()),
        "currencySymbols": dict(CURRENCIES),
        "defaultCurrency": current_user.currency or "INR",
        "paymentMethods": list(ALLOWED_PAYMENT_METHODS),
        "statusCounts": {
            "all": sum(status_counts.values()),
            "parsed": status_counts.get("parsed", 0),
            "confirmed": status_counts.get("confirmed", 0),
            "discarded": status_counts.get("discarded", 0),
        },
        "maxUploadMb": cfg.max_upload_mb,
        "maxImageMb": cfg.max_upload_mb,
        "maxPdfMb": cfg.max_pdf_mb,
        "persistFiles": cfg.persist_files,
        "expensesUrl": url_for("expenses_page"),
    }

    return render_template(
        "receipts.html",
        active_page="receipts",
        ocr_status=ocr_status,
        bootstrap=bootstrap,
        max_upload_mb=cfg.max_upload_mb,
        max_pdf_mb=cfg.max_pdf_mb,
        persist_files=cfg.persist_files,
    )


@bp.route("/<int:scan_id>/file", methods=["GET"])
@login_required
def serve_receipt_file(scan_id: int):
    scan = _get_owned_scan(scan_id)
    if not scan.stored_filename:
        abort(404)
    cfg = load_receipt_config()
    raw = read_receipt_file(cfg, current_user.id, scan.stored_filename)
    if raw is None:
        abort(404)
    response = send_file(
        io.BytesIO(raw),
        mimetype=scan.content_type or "application/octet-stream",
        as_attachment=(scan.content_type == "application/pdf" and request.args.get("download") == "1"),
        download_name=scan.original_filename or f"receipt-{scan.id}",
    )
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["Cache-Control"] = "no-store"
    # Sandbox served user-uploaded files so no active script can execute in origin.
    response.headers["Content-Security-Policy"] = "sandbox; default-src 'none'; img-src 'self' data: blob:"
    return response


@bp.route("/api/status", methods=["GET"])
@login_required
def api_status():
    cfg = load_receipt_config()
    return jsonify({"ok": True, "status": get_ocr_status(cfg), "config": cfg.safe_summary()})


@bp.route("/api/scans", methods=["GET"])
@login_required
def api_list_scans():
    status = (request.args.get("status") or "").strip().lower() or None
    search = request.args.get("q") or ""
    try:
        limit = int(request.args.get("limit") or 50)
    except ValueError:
        limit = 50
    scans = list_user_scans(current_user.id, status=status, search=search, limit=limit)
    return jsonify(
        {
            "ok": True,
            "scans": [serialize_scan(s, include_raw_text=False) for s in scans],
        }
    )


@bp.route("/api/scans/<int:scan_id>", methods=["GET"])
@login_required
def api_get_scan(scan_id: int):
    scan = _get_owned_scan(scan_id)
    return jsonify({"ok": True, "scan": serialize_scan(scan, include_raw_text=True)})


@bp.route("/api/scan", methods=["POST"])
@login_required
def api_scan_receipt():
    if current_user.is_guest:
        return _json_error(
            "Real receipt uploads are disabled in Guest Demo Mode. Explore the preloaded sample receipts or create a free account.",
            403,
            "guest_upload_disabled",
        )
    cfg = load_receipt_config()
    limited = _check_scan_rate_limit(cfg)
    if limited is not None:
        return limited

    uploaded = request.files.get("receipt") or request.files.get("file")
    language = request.form.get("language") or cfg.default_lang
    profile = request.form.get("profile") or "auto"
    store_raw = str(request.form.get("store_image", "true")).strip().lower()
    store_image = cfg.persist_files and (store_raw not in {"0", "false", "no", "off"})

    try:
        scan = scan_receipt_upload(
            current_user,
            uploaded,
            language=language,
            profile=profile,
            store_image=store_image,
            config=cfg,
        )
    except ReceiptServiceError as exc:
        return _json_error(exc.message, exc.status_code, exc.code)

    return jsonify({"ok": True, "scan": serialize_scan(scan, include_raw_text=True)}), 201


@bp.route("/api/scans/<int:scan_id>/rescan", methods=["POST"])
@login_required
def api_rescan_receipt(scan_id: int):
    if current_user.is_guest:
        return _json_error(
            "Receipt rescanning is disabled in Guest Demo Mode. Create a free account to scan your own receipts.",
            403,
            "guest_upload_disabled",
        )
    scan = _get_owned_scan(scan_id)
    cfg = load_receipt_config()
    limited = _check_scan_rate_limit(cfg)
    if limited is not None:
        return limited

    payload = request.get_json(silent=True) or request.form or {}
    language = payload.get("language") or scan.ocr_language
    profile = payload.get("profile") or scan.preprocessing_profile
    try:
        updated = rescan_receipt(
            current_user, scan, language=language, profile=profile, config=cfg
        )
    except ReceiptServiceError as exc:
        return _json_error(exc.message, exc.status_code, exc.code)
    return jsonify({"ok": True, "scan": serialize_scan(updated, include_raw_text=True)})


@bp.route("/api/scans/<int:scan_id>/confirm", methods=["POST"])
@login_required
def api_confirm_receipt(scan_id: int):
    scan = _get_owned_scan(scan_id)
    payload = request.get_json(silent=True)
    if payload is None:
        payload = request.form.to_dict() if request.form else {}
    try:
        expense = confirm_receipt_scan(current_user, scan, payload)
    except ReceiptServiceError as exc:
        field_errors = getattr(exc, "field_errors", None)
        extra = {"field_errors": field_errors} if field_errors else {}
        return _json_error(exc.message, exc.status_code, exc.code, **extra)

    return jsonify(
        {
            "ok": True,
            "scan": serialize_scan(scan, include_raw_text=True),
            "expense": {
                "id": expense.id,
                "title": expense.title,
                "amount": f"{expense.amount:.2f}",
                "category": expense.category,
                "date": expense.date.isoformat(),
                "payment_method": expense.payment_method,
                "description": expense.description,
                "edit_url": url_for("edit_expense", expense_id=expense.id),
            },
        }
    )


@bp.route("/api/scans/<int:scan_id>/discard", methods=["POST"])
@login_required
def api_discard_receipt(scan_id: int):
    scan = _get_owned_scan(scan_id)
    try:
        updated = discard_receipt_scan(scan)
    except ReceiptServiceError as exc:
        return _json_error(exc.message, exc.status_code, exc.code)
    return jsonify({"ok": True, "scan": serialize_scan(updated, include_raw_text=False)})


@bp.route("/api/scans/<int:scan_id>", methods=["DELETE"])
@login_required
def api_delete_receipt(scan_id: int):
    scan = _get_owned_scan(scan_id)
    cfg = load_receipt_config()
    try:
        delete_receipt_scan(current_user.id, scan, config=cfg)
    except ReceiptServiceError as exc:
        return _json_error(exc.message, exc.status_code, exc.code)
    return jsonify({"ok": True, "deleted_id": scan_id})
