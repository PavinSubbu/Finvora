"""Server-side short-lived transaction preview lifecycle for ASTRA.

Previews are owned by one authenticated user, expire quickly, are editable
only while pending, and are committed atomically on explicit confirmation.
"""

import json
import secrets
from datetime import timedelta
from decimal import Decimal

from app.ai.financial_actions import (
    PREVIEW_TTL_MINUTES,
    PreviewActionError,
    execute_action_items,
    normalize_items,
)
from app.ai.financial_context import format_inr
from app.utils.database import db
from app.models import (
    AIActionAudit,
    AITransactionPreview,
    utcnow,
)

VALID_ACTION_TYPES = (
    "expense",
    "income",
    "savings_contribution",
    "debt_payment",
    "reminder",
)


def _load_json(raw, fallback):
    try:
        value = json.loads(raw or "")
        return value if isinstance(value, type(fallback)) else fallback
    except Exception:
        return fallback


def _preview_total(items):
    total = Decimal("0.00")
    for item in items:
        raw = item.get("amount") if isinstance(item, dict) else None
        if raw in (None, ""):
            continue
        try:
            total += Decimal(str(raw))
        except Exception:
            continue
    return total.quantize(Decimal("0.01"))


def log_audit(user_id, action_type, outcome, item_count):
    db.session.add(
        AIActionAudit(
            user_id=user_id,
            action_type=action_type,
            outcome=outcome,
            item_count=max(0, int(item_count or 0)),
            created_at=utcnow(),
        )
    )


def expire_preview_if_needed(preview):
    if preview.status == "pending" and preview.expires_at <= utcnow():
        preview.status = "expired"
        preview.updated_at = utcnow()
        return True
    return False


def expire_old_previews(user_id):
    now = utcnow()
    rows = (
        AITransactionPreview.query.filter_by(user_id=user_id, status="pending")
        .filter(AITransactionPreview.expires_at <= now)
        .all()
    )
    for row in rows:
        row.status = "expired"
        row.updated_at = now
    return len(rows)


def serialize_preview(preview):
    items = _load_json(preview.items_json, [])
    result = _load_json(preview.result_json, {}) if preview.result_json else None
    total = _preview_total(items)
    now = utcnow()
    expired = preview.status == "pending" and preview.expires_at <= now
    status = "expired" if expired else preview.status
    return {
        "token": preview.token,
        "action_type": preview.action_type,
        "conversation_id": preview.conversation_id,
        "status": status,
        "editable": status == "pending",
        "items": items,
        "item_count": len(items),
        "total": f"{total:.2f}",
        "total_formatted": format_inr(total),
        "result": result,
        "expires_at": preview.expires_at.isoformat() + "Z" if preview.expires_at else None,
        "created_at": preview.created_at.isoformat() + "Z" if preview.created_at else None,
        "confirmed_at": preview.confirmed_at.isoformat() + "Z" if preview.confirmed_at else None,
    }


def preview_card_payload(preview):
    return {
        "type": "transaction_preview",
        "action_type": preview.action_type,
        "preview": serialize_preview(preview),
    }


def create_preview(
    user_id,
    action_type,
    items,
    conversation_id=None,
    source_text="",
):
    if action_type not in VALID_ACTION_TYPES:
        raise PreviewActionError("Unsupported action type.")
    cleaned, errors = normalize_items(user_id, action_type, items)
    if errors:
        raise PreviewActionError(errors[0])
    now = utcnow()
    expire_old_previews(user_id)
    preview = AITransactionPreview(
        token=secrets.token_urlsafe(24),
        user_id=user_id,
        conversation_id=conversation_id,
        action_type=action_type,
        items_json=json.dumps(cleaned, ensure_ascii=False),
        status="pending",
        expires_at=now + timedelta(minutes=PREVIEW_TTL_MINUTES),
        created_at=now,
        updated_at=now,
    )
    db.session.add(preview)
    db.session.flush()
    log_audit(user_id, action_type, "previewed", len(cleaned))
    return preview


def get_owned_preview(user_id, token):
    if not isinstance(token, str) or not token or len(token) > 80:
        return None
    return AITransactionPreview.query.filter_by(
        token=token, user_id=user_id
    ).first()


def update_preview_items(preview, user_id, items):
    if preview is None:
        raise PreviewActionError("Preview not found.")
    if expire_preview_if_needed(preview):
        raise PreviewActionError("This preview has expired. Please ask Finvora AI again.")
    if preview.status != "pending":
        raise PreviewActionError("Only pending previews can be edited.")
    old_items = _load_json(preview.items_json, [])
    prepared = []
    if isinstance(items, list):
        for index, raw in enumerate(items):
            if isinstance(raw, dict) and index < len(old_items) and isinstance(old_items[index], dict):
                merged = dict(raw)
                if not merged.get("original_category"):
                    previous = old_items[index]
                    merged["original_category"] = (
                        previous.get("original_category")
                        or previous.get("category")
                        or merged.get("category")
                    )
                prepared.append(merged)
            else:
                prepared.append(raw)
    else:
        prepared = items
    cleaned, errors = normalize_items(user_id, preview.action_type, prepared)
    if errors:
        raise PreviewActionError(errors[0])
    preview.items_json = json.dumps(cleaned, ensure_ascii=False)
    preview.updated_at = utcnow()
    log_audit(user_id, preview.action_type, "edited", len(cleaned))
    return preview


def cancel_preview(preview, user_id):
    if preview is None:
        raise PreviewActionError("Preview not found.")
    if expire_preview_if_needed(preview):
        # Persist the expiry state through the caller transaction.
        log_audit(user_id, preview.action_type, "expired", 0)
        return preview
    if preview.status == "confirmed":
        raise PreviewActionError("Confirmed previews cannot be cancelled.")
    if preview.status == "pending":
        preview.status = "cancelled"
        preview.updated_at = utcnow()
        log_audit(user_id, preview.action_type, "cancelled", 0)
    return preview


def confirm_preview(preview, user_id):
    """Execute preview items atomically in the current session (no commit)."""

    if preview is None:
        raise PreviewActionError("Preview not found.")
    if preview.status == "confirmed":
        result = _load_json(preview.result_json, {})
        return {
            "already_confirmed": True,
            "result": result,
            "preview": serialize_preview(preview),
        }
    if expire_preview_if_needed(preview):
        log_audit(user_id, preview.action_type, "expired", 0)
        raise PreviewActionError("This preview has expired. Please ask Finvora AI again.")
    if preview.status != "pending":
        raise PreviewActionError("This preview is no longer pending.")
    items = _load_json(preview.items_json, [])
    cleaned, errors = normalize_items(user_id, preview.action_type, items)
    if errors:
        raise PreviewActionError(errors[0])
    try:
        results = execute_action_items(user_id, preview.action_type, cleaned)
    except PreviewActionError:
        raise
    except Exception as exc:
        raise PreviewActionError(
            "Could not save these items. No changes were made."
        ) from exc
    total = _preview_total(cleaned)
    result = {
        "items": results,
        "item_count": len(results),
        "total": f"{total:.2f}",
        "total_formatted": format_inr(total),
        "action_type": preview.action_type,
    }
    preview.status = "confirmed"
    preview.confirmed_at = utcnow()
    preview.updated_at = utcnow()
    preview.items_json = json.dumps(cleaned, ensure_ascii=False)
    preview.result_json = json.dumps(result, ensure_ascii=False)
    log_audit(user_id, preview.action_type, "confirmed", len(cleaned))
    return {
        "already_confirmed": False,
        "result": result,
        "preview": serialize_preview(preview),
    }
