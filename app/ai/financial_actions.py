"""Server-side validation and atomic execution of ASTRA financial actions.

Nothing in this module commits the session. Callers run all items inside one
transaction and commit only after every item succeeds, rolling back on any
failure. AI model output is never trusted to mutate the database directly:
only explicitly confirmed, server-validated preview items reach this module.
"""

import re
from datetime import date, datetime
from decimal import Decimal

from app.ai.category_engine import normalize_keyword, record_category_correction
from app.ai.financial_context import dec, format_inr
from app.ai.language_parser import today_ist
from app.ai.validators import validate_transaction_amount
from app.utils.database import db
from app.models import (
    CATEGORIES,
    DEBT_PAYMENT_TYPES,
    INCOME_CATEGORIES,
    INCOME_PAYMENT_METHODS,
    INCOME_STATUSES,
    REMINDER_FREQUENCIES,
    REMINDER_TYPES,
    Debt,
    DebtPayment,
    Expense,
    Income,
    Reminder,
    SavingsGoal,
    SavingsTransaction,
    utcnow,
)
from app.services.planning import (
    ZERO,
    add_months,
    calculate_payment_breakdown,
    debt_metrics,
    parse_money,
    q2,
)

EXPENSE_PAYMENT_METHODS = (
    "Cash",
    "UPI",
    "Card",
    "Debit Card",
    "Credit Card",
    "Net Banking",
    "Bank Transfer",
    "Wallet",
    "Other",
)

PREVIEW_TTL_MINUTES = 15
MAX_PREVIEW_ITEMS = 25


class PreviewActionError(Exception):
    """A user-facing validation or domain error during preview/confirm."""


def normalize_payment_method(value, income=False):
    raw = (value or "").strip()
    allowed = INCOME_PAYMENT_METHODS if income else EXPENSE_PAYMENT_METHODS
    if raw in allowed:
        return raw
    aliases = {
        "gpay": "UPI",
        "google pay": "UPI",
        "phonepe": "UPI",
        "paytm": "UPI",
        "credit": "Credit Card",
        "debit": "Debit Card",
        "netbanking": "Net Banking",
        "bank": "Bank Transfer",
        "bank transfer": "Bank Transfer",
        "cash": "Cash",
        "wallet": "Wallet",
    }
    mapped = aliases.get(raw.lower())
    if mapped in allowed:
        return mapped
    if income and raw == "Card":
        return "Debit Card"
    return "Cash" if not income else "Bank Transfer"


def parse_date_text(raw, default=None):
    if isinstance(raw, date) and not isinstance(raw, datetime):
        return raw, None
    if isinstance(raw, datetime):
        return raw.date(), None
    text = (raw or "").strip()
    if not text:
        return (default or today_ist()), None
    try:
        return date.fromisoformat(text[:10]), None
    except ValueError:
        return None, "Please enter a valid date (YYYY-MM-DD)."


def parse_amount(raw):
    amount, error = parse_money(str(raw) if raw is not None else "")
    if error:
        return None, error
    validated, amount_error = validate_transaction_amount(str(amount))
    if amount_error:
        return None, amount_error
    return q2(validated), None


def _text(raw, label, max_length, required=True):
    value = re.sub(r"\s+", " ", str(raw or "")).strip()
    if required and not value:
        return None, f"{label} is required."
    if len(value) > max_length:
        return None, f"{label} must be {max_length} characters or fewer."
    return value, None


def match_savings_goals(user_id, text):
    goals = (
        SavingsGoal.query.filter(SavingsGoal.user_id == user_id)
        .filter(SavingsGoal.status != "archived")
        .all()
    )
    return _match_entities(goals, text, name_attr="goal_name")


def match_debts(user_id, text):
    debts = Debt.query.filter_by(user_id=user_id, status="active").all()
    return _match_entities(debts, text, name_attr="lender_name", extra_attr="loan_type")


_STOP_TOKENS = {
    "paid", "pay", "pannaen", "pannirukken", "pannu", "the", "for", "from", "to",
    "towards", "and", "my", "on", "in", "of", "ku", "la", "save", "saved",
    "add", "added", "emi", "loan", "debt", "credit", "card", "bill", "payment",
    "month", "this", "last", "today", "yesterday", "rupees", "rs", "inr",
}


def _match_entities(rows, text, name_attr, extra_attr=None):
    normalized = normalize_keyword(text)
    tokens = [
        token
        for token in normalized.split()
        if len(token) >= 2 and token not in _STOP_TOKENS and not token.isdigit()
    ]
    scored = []
    for row in rows:
        name = normalize_keyword(getattr(row, name_attr, "") or "")
        extra = normalize_keyword(getattr(row, extra_attr, "") or "") if extra_attr else ""
        haystack = f"{name} {extra}"
        score = 0
        if name and name in normalized:
            score += 5
        if extra and extra in normalized:
            score += 3
        for token in tokens:
            if token in name:
                score += 2
            elif token in extra:
                score += 1
        if score > 0:
            scored.append((score, row.id, row))
    scored.sort(key=lambda item: (-item[0], item[1]))
    if not scored:
        return []
    top_score = scored[0][0]
    # Return all entities tied for the best match so the user can choose.
    return [row for score, _id, row in scored if score == top_score]


def normalize_item(user_id, action_type, raw):
    """Validate/sanitize one preview item. Returns (cleaned, errors)."""

    errors = {}
    item = raw if isinstance(raw, dict) else {}

    if action_type == "expense":
        title, err = _text(item.get("title"), "Title", 120)
        if err:
            errors["title"] = err
        amount, err = parse_amount(item.get("amount"))
        if err:
            errors["amount"] = err
        category = (item.get("category") or "").strip()
        if category not in CATEGORIES:
            errors["category"] = "Please choose a valid category."
        when, err = parse_date_text(item.get("date"))
        if err:
            errors["date"] = err
        payment_method = normalize_payment_method(item.get("payment_method"))
        description, err = _text(item.get("description", ""), "Description", 500, required=False)
        if err:
            errors["description"] = err
        if errors:
            return None, errors
        return {
            "title": title,
            "amount": f"{amount:.2f}",
            "category": category,
            "date": when.isoformat(),
            "payment_method": payment_method,
            "description": description or "",
            "original_category": item.get("original_category") or category,
            "raw_text": str(item.get("raw_text") or "")[:200],
        }, {}

    if action_type == "income":
        title, err = _text(item.get("title"), "Title", 120)
        if err:
            errors["title"] = err
        amount, err = parse_amount(item.get("amount"))
        if err:
            errors["amount"] = err
        category = (item.get("category") or "").strip()
        if category not in INCOME_CATEGORIES:
            errors["category"] = "Please choose a valid income category."
        when, err = parse_date_text(item.get("income_date") or item.get("date"))
        if err:
            errors["income_date"] = err
        payment_method = normalize_payment_method(item.get("payment_method"), income=True)
        status = (item.get("income_status") or item.get("expected") or "received")
        if isinstance(status, bool):
            status = "expected" if status else "received"
        status = str(status).strip().lower()
        if status not in INCOME_STATUSES:
            errors["income_status"] = "Choose received or expected."
        description, err = _text(item.get("description", ""), "Description", 500, required=False)
        if err:
            errors["description"] = err
        if errors:
            return None, errors
        return {
            "title": title,
            "amount": f"{amount:.2f}",
            "category": category,
            "income_date": when.isoformat(),
            "payment_method": payment_method,
            "description": description or "",
            "income_status": status,
            "is_expected": status == "expected",
            "raw_text": str(item.get("raw_text") or "")[:200],
        }, {}

    if action_type == "savings_contribution":
        goal_id = item.get("goal_id")
        try:
            goal_id = int(goal_id)
        except (TypeError, ValueError):
            errors["goal_id"] = "Please select a savings goal."
            goal_id = None
        goal = None
        if goal_id is not None:
            goal = SavingsGoal.query.filter_by(user_id=user_id, id=goal_id).first()
            if goal is None or goal.status == "archived":
                errors["goal_id"] = "Savings goal not found."
        amount, err = parse_amount(item.get("amount"))
        if err:
            errors["amount"] = err
        when, err = parse_date_text(item.get("transaction_date") or item.get("date"))
        if err:
            errors["transaction_date"] = err
        notes, err = _text(item.get("notes", ""), "Notes", 300, required=False)
        if err:
            errors["notes"] = err
        if errors:
            return None, errors
        return {
            "goal_id": goal.id,
            "goal_name": goal.goal_name,
            "amount": f"{amount:.2f}",
            "transaction_type": "contribution",
            "transaction_date": when.isoformat(),
            "notes": notes or "",
        }, {}

    if action_type == "debt_payment":
        debt_id = item.get("debt_id")
        try:
            debt_id = int(debt_id)
        except (TypeError, ValueError):
            errors["debt_id"] = "Please select a debt."
            debt_id = None
        debt = None
        if debt_id is not None:
            debt = Debt.query.filter_by(user_id=user_id, id=debt_id).first()
            if debt is None or debt.status != "active":
                errors["debt_id"] = "Active debt not found."
        amount, err = parse_amount(item.get("amount"))
        if err:
            errors["amount"] = err
        payment_type = (item.get("payment_type") or "emi").strip().lower()
        if payment_type not in DEBT_PAYMENT_TYPES:
            errors["payment_type"] = "Choose a valid repayment type."
        when, err = parse_date_text(item.get("payment_date") or item.get("date"))
        if err:
            errors["payment_date"] = err
        notes, err = _text(item.get("notes", ""), "Notes", 300, required=False)
        if err:
            errors["notes"] = err
        principal_component = None
        interest_component = None
        outstanding = None
        if not errors and debt is not None and amount is not None:
            payments = DebtPayment.query.filter_by(
                user_id=user_id, debt_id=debt.id
            ).all()
            metrics = debt_metrics(debt, payments, today=today_ist())
            outstanding = metrics["outstanding"]
            duplicate = any(
                payment.payment_date == when
                and payment.payment_type == payment_type
                and q2(payment.amount) == amount
                for payment in payments
            )
            if duplicate:
                errors["duplicate"] = (
                    "An identical repayment already exists for this date and type."
                )
            else:
                try:
                    principal_component, interest_component = calculate_payment_breakdown(
                        debt, amount, payment_type, outstanding
                    )
                except ValueError as exc:
                    errors["amount"] = str(exc)
        if errors:
            return None, errors
        return {
            "debt_id": debt.id,
            "lender_name": debt.lender_name,
            "loan_type": debt.loan_type,
            "amount": f"{amount:.2f}",
            "principal_component": f"{principal_component:.2f}",
            "interest_component": f"{interest_component:.2f}",
            "outstanding": f"{outstanding:.2f}",
            "payment_type": payment_type,
            "payment_date": when.isoformat(),
            "notes": notes or "",
        }, {}

    if action_type == "reminder":
        title, err = _text(item.get("title"), "Title", 120)
        if err:
            errors["title"] = err
        due_date, err = parse_date_text(item.get("due_date") or item.get("date"))
        if err:
            errors["due_date"] = err
        reminder_type = (item.get("reminder_type") or "custom").strip().lower()
        if reminder_type not in REMINDER_TYPES:
            reminder_type = "other"
        amount = None
        raw_amount = item.get("amount")
        if raw_amount not in (None, ""):
            amount, err = parse_amount(raw_amount)
            if err:
                errors["amount"] = err
        notes, err = _text(item.get("notes", ""), "Notes", 500, required=False)
        if err:
            errors["notes"] = err
        is_recurring = bool(item.get("is_recurring"))
        frequency = (item.get("frequency") or "none").strip().lower()
        if frequency not in REMINDER_FREQUENCIES:
            frequency = "none"
        if not is_recurring:
            frequency = "none"
        if errors:
            return None, errors
        return {
            "title": title,
            "due_date": due_date.isoformat(),
            "reminder_type": reminder_type,
            "amount": f"{amount:.2f}" if amount is not None else "",
            "notes": notes or "",
            "is_recurring": is_recurring,
            "frequency": frequency,
        }, {}

    return None, {"action": "Unsupported action type."}


def normalize_items(user_id, action_type, items):
    if not isinstance(items, list) or not items:
        return None, ["At least one item is required."]
    if len(items) > MAX_PREVIEW_ITEMS:
        return None, [f"At most {MAX_PREVIEW_ITEMS} items are allowed per preview."]
    cleaned = []
    errors = []
    for index, raw in enumerate(items):
        item, item_errors = normalize_item(user_id, action_type, raw)
        if item_errors:
            for message in item_errors.values():
                errors.append(f"Item {index + 1}: {message}")
        else:
            cleaned.append(item)
    if errors:
        return None, errors
    return cleaned, []


def _exprd_iso(moment):
    return moment.isoformat() + "Z" if moment else None


def execute_action_items(user_id, action_type, items):
    """Persist confirmed preview items in the current session (no commit)."""

    results = []
    today = today_ist()
    for raw in items:
        item, errors = normalize_item(user_id, action_type, raw)
        if errors:
            raise PreviewActionError(next(iter(errors.values())))
        if action_type == "expense":
            record = Expense(
                user_id=user_id,
                title=item["title"],
                amount=float(Decimal(item["amount"])),
                category=item["category"],
                date=date.fromisoformat(item["date"]),
                payment_method=item["payment_method"],
                description=item["description"],
            )
            db.session.add(record)
            db.session.flush()
            if item.get("original_category") and item["original_category"] != item["category"]:
                record_category_correction(user_id, item["title"], item["category"])
            results.append(
                {
                    "type": "expense",
                    "id": record.id,
                    "title": record.title,
                    "amount": item["amount"],
                    "category": record.category,
                    "date": item["date"],
                    "payment_method": record.payment_method,
                }
            )
        elif action_type == "income":
            record = Income(
                user_id=user_id,
                title=item["title"],
                amount=Decimal(item["amount"]),
                category=item["category"],
                income_date=date.fromisoformat(item["income_date"]),
                payment_method=item["payment_method"],
                description=item["description"],
                income_status=item["income_status"],
                is_recurring=False,
            )
            db.session.add(record)
            db.session.flush()
            results.append(
                {
                    "type": "income",
                    "id": record.id,
                    "title": record.title,
                    "amount": item["amount"],
                    "category": record.category,
                    "date": item["income_date"],
                    "income_status": record.income_status,
                    "payment_method": record.payment_method,
                }
            )
        elif action_type == "savings_contribution":
            goal = SavingsGoal.query.filter_by(
                user_id=user_id, id=item["goal_id"]
            ).first()
            if goal is None or goal.status == "archived":
                raise PreviewActionError("Savings goal is no longer available.")
            amount = Decimal(item["amount"])
            tx = SavingsTransaction(
                user_id=user_id,
                goal_id=goal.id,
                amount=amount,
                transaction_type="contribution",
                transaction_date=date.fromisoformat(item["transaction_date"]),
                notes=item["notes"],
            )
            existing = SavingsTransaction.query.filter_by(
                user_id=user_id, goal_id=goal.id
            ).all()
            current_saved = q2(
                sum(
                    (
                        q2(row.amount)
                        if row.transaction_type == "contribution"
                        else -q2(row.amount)
                        for row in existing
                    ),
                    ZERO,
                )
            )
            new_saved = q2(current_saved + amount)
            if new_saved >= q2(goal.target_amount):
                goal.status = "completed"
            goal.updated_at = utcnow()
            db.session.add(tx)
            db.session.flush()
            results.append(
                {
                    "type": "savings_contribution",
                    "id": tx.id,
                    "goal_id": goal.id,
                    "goal_name": goal.goal_name,
                    "amount": item["amount"],
                    "date": item["transaction_date"],
                    "saved": f"{new_saved:.2f}",
                }
            )
        elif action_type == "debt_payment":
            debt = Debt.query.filter_by(user_id=user_id, id=item["debt_id"]).first()
            if debt is None or debt.status != "active":
                raise PreviewActionError("Active debt is no longer available.")
            amount = Decimal(item["amount"])
            payment_type = item["payment_type"]
            payment_date = date.fromisoformat(item["payment_date"])
            existing = DebtPayment.query.filter_by(
                user_id=user_id, debt_id=debt.id
            ).all()
            if any(
                row.payment_date == payment_date
                and row.payment_type == payment_type
                and q2(row.amount) == q2(amount)
                for row in existing
            ):
                raise PreviewActionError(
                    "Duplicate payment detected: an identical repayment already exists."
                )
            metrics = debt_metrics(debt, existing, today=today)
            try:
                principal_component, interest_component = calculate_payment_breakdown(
                    debt, amount, payment_type, metrics["outstanding"]
                )
            except ValueError as exc:
                raise PreviewActionError(str(exc)) from exc
            payment = DebtPayment(
                user_id=user_id,
                debt_id=debt.id,
                amount=q2(principal_component + interest_component),
                principal_component=principal_component,
                interest_component=interest_component,
                payment_type=payment_type,
                payment_date=payment_date,
                notes=item["notes"],
            )
            db.session.add(payment)
            db.session.flush()
            new_outstanding = q2(metrics["outstanding"] - principal_component)
            old_due = debt.due_date
            if new_outstanding <= 0:
                debt.status = "closed"
                for reminder in Reminder.query.filter_by(
                    user_id=user_id, source_debt_id=debt.id, status="pending"
                ).all():
                    reminder.status = "paid"
                    reminder.is_read = True
                    reminder.paid_at = utcnow()
            elif payment_type == "emi" and debt.interest_method != "revolving":
                debt.due_date = add_months(debt.due_date, 1)
                for reminder in Reminder.query.filter_by(
                    user_id=user_id, source_debt_id=debt.id, status="pending"
                ).all():
                    if reminder.due_date == old_due:
                        reminder.status = "paid"
                        reminder.is_read = True
                        reminder.paid_at = utcnow()
                from app.services.portfolio import ensure_debt_reminder

                ensure_debt_reminder(debt)
            debt.updated_at = utcnow()
            results.append(
                {
                    "type": "debt_payment",
                    "id": payment.id,
                    "debt_id": debt.id,
                    "lender_name": debt.lender_name,
                    "amount": f"{q2(principal_component + interest_component):.2f}",
                    "principal_component": f"{principal_component:.2f}",
                    "interest_component": f"{interest_component:.2f}",
                    "outstanding_after": f"{new_outstanding:.2f}",
                    "date": item["payment_date"],
                    "payment_type": payment_type,
                    "debt_status": debt.status,
                }
            )
        elif action_type == "reminder":
            due_date = date.fromisoformat(item["due_date"])
            existing = Reminder.query.filter_by(
                user_id=user_id,
                reminder_type=item["reminder_type"],
                title=item["title"],
                due_date=due_date,
            ).first()
            if existing is not None:
                raise PreviewActionError("A matching reminder already exists for that date.")
            reminder = Reminder(
                user_id=user_id,
                title=item["title"],
                reminder_type=item["reminder_type"],
                due_date=due_date,
                amount=Decimal(item["amount"]) if item["amount"] else None,
                notes=item["notes"],
                status="pending",
                is_recurring=item["is_recurring"],
                frequency=item["frequency"],
                is_read=False,
            )
            db.session.add(reminder)
            db.session.flush()
            results.append(
                {
                    "type": "reminder",
                    "id": reminder.id,
                    "title": reminder.title,
                    "due_date": item["due_date"],
                    "amount": item["amount"],
                }
            )
        else:
            raise PreviewActionError("Unsupported action type.")
    return results
