"""Phase 12 routes: Bank Statement CSV/PDF Import."""

from flask import Blueprint, abort, jsonify, render_template, request
from flask_login import current_user, login_required

from app.utils.database import db
from app.models import CATEGORIES, INCOME_CATEGORIES, StatementImport, utcnow
from app.utils.security import is_rate_limited, record_rate_limit_failure
from app.statements.service import (
    StatementServiceError,
    confirm_statement_import,
    create_statement_preview,
    serialize_import,
)

bp = Blueprint("statements", __name__, url_prefix="/statements")


def _owned_import(import_id: int) -> StatementImport:
    imp = StatementImport.query.filter_by(id=import_id, user_id=current_user.id).first()
    if imp is None:
        abort(404)
    return imp


@bp.route("", methods=["GET"])
@login_required
def statements_page():
    recent = (
        StatementImport.query.filter_by(user_id=current_user.id)
        .order_by(StatementImport.created_at.desc())
        .limit(20)
        .all()
    )
    return render_template(
        "statements.html",
        active_page="statements",
        bootstrap={
            "recentImports": [serialize_import(i, include_rows=False) for i in recent],
            "expenseCategories": list(CATEGORIES),
            "incomeCategories": list(INCOME_CATEGORIES),
        },
    )


@bp.route("/api/imports", methods=["GET"])
@login_required
def api_list_imports():
    rows = (
        StatementImport.query.filter_by(user_id=current_user.id)
        .order_by(StatementImport.created_at.desc())
        .limit(30)
        .all()
    )
    return jsonify({"ok": True, "imports": [serialize_import(i) for i in rows]})


@bp.route("/api/imports/<int:import_id>", methods=["GET"])
@login_required
def api_get_import(import_id: int):
    imp = _owned_import(import_id)
    return jsonify({"ok": True, "statement": serialize_import(imp, include_rows=True)})


@bp.route("/api/upload", methods=["POST"])
@login_required
def api_upload_statement():
    if current_user.is_guest:
        return (
            jsonify(
                {
                    "ok": False,
                    "error": "Bank statement uploads are disabled in Guest Demo Mode. Create a free account to import statements.",
                    "code": "guest_upload_disabled",
                }
            ),
            403,
        )
    key = f"user:{current_user.id}"
    limited, retry = is_rate_limited("statement_import", key)
    if limited:
        resp = jsonify({"ok": False, "error": f"Too many imports. Retry in {retry}s."})
        resp.status_code = 429
        resp.headers["Retry-After"] = str(retry)
        return resp
    record_rate_limit_failure("statement_import", key, max_attempts=15, window_minutes=5, lock_minutes=1)

    uploaded = request.files.get("statement") or request.files.get("file")
    try:
        imp = create_statement_preview(current_user.id, uploaded)
    except StatementServiceError as exc:
        return jsonify({"ok": False, "error": exc.message}), exc.status_code
    return jsonify({"ok": True, "statement": serialize_import(imp, include_rows=True)}), 201


@bp.route("/api/imports/<int:import_id>/confirm", methods=["POST"])
@login_required
def api_confirm_import(import_id: int):
    if current_user.is_guest:
        return (
            jsonify(
                {
                    "ok": False,
                    "error": "Statement imports are disabled in Guest Demo Mode. Create a free account to import statements.",
                    "code": "guest_upload_disabled",
                }
            ),
            403,
        )
    imp = _owned_import(import_id)
    payload = request.get_json(silent=True) or {}
    try:
        updated = confirm_statement_import(current_user.id, imp, edits=payload.get("transactions"))
    except StatementServiceError as exc:
        return jsonify({"ok": False, "error": exc.message}), exc.status_code
    return jsonify({"ok": True, "statement": serialize_import(updated, include_rows=True)})


@bp.route("/api/imports/<int:import_id>/discard", methods=["POST"])
@login_required
def api_discard_import(import_id: int):
    imp = _owned_import(import_id)
    if imp.status == "imported":
        return jsonify({"ok": False, "error": "Cannot discard an already imported statement."}), 409
    imp.status = "discarded"
    imp.imported_at = utcnow()
    db.session.commit()
    return jsonify({"ok": True, "statement": serialize_import(imp)})


@bp.route("/api/imports/<int:import_id>", methods=["DELETE"])
@login_required
def api_delete_import(import_id: int):
    imp = _owned_import(import_id)
    db.session.delete(imp)
    db.session.commit()
    return jsonify({"ok": True, "deleted_id": import_id})
