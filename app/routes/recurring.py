"""Phase 12 routes: Recurring expense & subscription detection and confirmation."""

from datetime import date
from decimal import Decimal

from flask import Blueprint, jsonify, render_template, request
from flask_login import current_user, login_required

from app.ai.pattern_engine import detect_recurring_patterns, normalize_title
from app.utils.database import db
from app.models import Expense, RecurringDecision, Reminder, utcnow
from app.services.planning import add_months

bp = Blueprint("recurring", __name__, url_prefix="/recurring")


def build_user_recurring_report(user_id: int):
    rows = [
        {
            "title": e.title,
            "amount": e.amount,
            "date": e.date,
            "category": e.category,
        }
        for e in Expense.query.filter_by(user_id=user_id).order_by(Expense.date.asc()).all()
    ]
    detected = detect_recurring_patterns(rows, min_occurrences=2)
    decisions = {
        d.pattern_key: d
        for d in RecurringDecision.query.filter_by(user_id=user_id).all()
    }
    today = date.today()
    items = []
    for p in detected:
        key = normalize_title(p.get("title") or p.get("key") or "")[:120]
        if not key:
            continue
        dec = decisions.get(key)
        last_date = p.get("last_date") or today
        next_due = dec.next_due_date if (dec and dec.next_due_date) else add_months(last_date, 1)
        items.append(
            {
                "pattern_key": key,
                "title": (dec.title if dec and dec.title else p.get("title") or key.title()),
                "category": (dec.category if dec and dec.category else p.get("category") or "Bills"),
                "average_amount": f"{Decimal(str(p.get('average_amount') or p.get('amount') or 0)):.2f}",
                "occurrences": int(p.get("occurrences") or p.get("count") or 0),
                "frequency": dec.frequency if dec else "monthly",
                "next_due_date": next_due.isoformat() if isinstance(next_due, date) else str(next_due),
                "status": dec.status if dec else "detected",
                "reminder_id": dec.reminder_id if dec else None,
            }
        )
    return items


@bp.route("", methods=["GET"])
@login_required
def recurring_page():
    items = build_user_recurring_report(current_user.id)
    return render_template("recurring.html", active_page="recurring", items=items)


@bp.route("/api/list", methods=["GET"])
@login_required
def api_list_recurring():
    return jsonify({"ok": True, "items": build_user_recurring_report(current_user.id)})


@bp.route("/api/decide", methods=["POST"])
@login_required
def api_decide_recurring():
    payload = request.get_json(silent=True) or request.form or {}
    pattern_key = normalize_title(payload.get("pattern_key") or "")[:120]
    action = (payload.get("status") or "").strip().lower()
    if not pattern_key or action not in {"confirmed", "dismissed"}:
        return jsonify({"ok": False, "error": "Invalid recurring pattern or status."}), 400

    title = " ".join(str(payload.get("title") or pattern_key.title()).split())[:160]
    category = str(payload.get("category") or "Bills").strip()[:50]
    try:
        amount = Decimal(str(payload.get("amount") or "0")).quantize(Decimal("0.01"))
        if not amount.is_finite() or amount < 0 or amount > Decimal("1000000000.00"):
            amount = Decimal("0.00")
    except Exception:
        amount = Decimal("0.00")
    raw_due = str(payload.get("next_due_date") or "").strip()
    try:
        next_due = date.fromisoformat(raw_due) if raw_due else add_months(date.today(), 1)
    except ValueError:
        next_due = add_months(date.today(), 1)

    rec = RecurringDecision.query.filter_by(user_id=current_user.id, pattern_key=pattern_key).first()
    if rec is None:
        rec = RecurringDecision(user_id=current_user.id, pattern_key=pattern_key)
        db.session.add(rec)

    rec.title = title
    rec.status = action
    rec.amount = amount if amount >= 0 else Decimal("0.00")
    rec.category = category
    rec.frequency = "monthly"
    rec.next_due_date = next_due
    rec.updated_at = utcnow()

    # Duplicate-safe reminder creation on confirm when requested.
    if action == "confirmed" and bool(payload.get("create_reminder", True)) and rec.reminder_id is None:
        existing_rem = Reminder.query.filter_by(user_id=current_user.id, title=title, status="pending").first()
        if existing_rem is None:
            rem = Reminder(
                user_id=current_user.id,
                title=title,
                reminder_type="subscription",
                amount=rec.amount,
                due_date=next_due,
                is_recurring=True,
                frequency="monthly",
                status="pending",
            )
            db.session.add(rem)
            db.session.flush()
            rec.reminder_id = rem.id
        else:
            rec.reminder_id = existing_rem.id

    db.session.commit()
    return jsonify(
        {
            "ok": True,
            "pattern_key": rec.pattern_key,
            "status": rec.status,
            "reminder_id": rec.reminder_id,
        }
    )
