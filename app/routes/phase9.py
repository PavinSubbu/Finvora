"""Phase 9 routes: income, savings, debt/EMI, planner, reminders, analytics, reports."""

import calendar
import csv
import io
from collections import defaultdict
from datetime import date, datetime, timedelta
from decimal import Decimal, InvalidOperation

from flask import (
    Blueprint,
    Response,
    flash,
    redirect,
    render_template,
    request,
    url_for,
)
from flask_login import current_user, login_required
from sqlalchemy import func
from sqlalchemy.exc import IntegrityError, SQLAlchemyError

from app.utils.database import db
from app.models import (
    CATEGORIES,
    DEBT_PAYMENT_TYPES,
    DEBT_STATUSES,
    INCOME_CATEGORIES,
    INCOME_PAYMENT_METHODS,
    INCOME_STATUSES,
    INTEREST_METHODS,
    LOAN_TYPES,
    RECURRING_FREQUENCIES,
    REMINDER_FREQUENCIES,
    REMINDER_TYPES,
    SAVINGS_PRIORITIES,
    SAVINGS_STATUSES,
    SAVINGS_TRANSACTION_TYPES,
    Debt,
    DebtPayment,
    Expense,
    Income,
    RecurringIncome,
    Reminder,
    SavingsGoal,
    SavingsTransaction,
    utcnow,
)
from app.services.planning import (
    ZERO,
    add_months,
    build_repayment_plan,
    calculate_emi,
    calculate_payment_breakdown,
    debt_metrics,
    iter_recurring_dates,
    parse_analytics_filters,
    parse_money,
    parse_rate,
    q2,
    reminder_interval_label,
    savings_goal_metrics,
    shift_month,
)
from app.services.portfolio import (
    build_analytics_data,
    ensure_debt_reminder,
    get_notification_summary,
    spawn_next_recurring_reminder,
    sync_due_reminders,
)
from app.services.reporting import (
    REPORT_TYPES,
    SUPPORTED_FORMATS,
    build_report_csv,
    build_report_data,
    build_report_pdf,
    build_report_xlsx,
    parse_phase9_filters,
)

bp = Blueprint("phase9", __name__)


# ---------------------------------------------------------------------------
# Shared validation helpers
# ---------------------------------------------------------------------------


def escape_like(value):
    return value.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")


def _csv_safe(value):
    text = "" if value is None else str(value)
    if text.startswith(("=", "+", "-", "@", "\t", "\r")):
        return "'" + text
    return text


def _flash_errors(errors):
    for message in errors.values():
        flash(message, "danger")


def _validate_text(raw, label, max_length, required=False, multiline=False):
    text = (raw or "").strip()
    if required and not text:
        return None, f"{label} is required."
    if len(text) > max_length:
        return None, f"{label} must be {max_length} characters or fewer."
    allowed_control = {"\n", "\r", "\t"} if multiline else set()
    for char in text:
        if ord(char) < 32 and char not in allowed_control:
            return None, f"{label} contains an invalid control character."
    return text, None


def _parse_date_value(raw, label, required=True):
    text = (raw or "").strip()
    if not text:
        if required:
            return None, f"{label} is required."
        return None, None
    if len(text) > 10:
        return None, f"{label} must be a valid date (YYYY-MM-DD)."
    try:
        return date.fromisoformat(text), None
    except ValueError:
        return None, f"{label} must be a valid date (YYYY-MM-DD)."


def _parse_int_value(raw, label, minimum=None, maximum=None, required=True):
    text = str(raw or "").strip()
    if not text:
        if required:
            return None, f"{label} is required."
        return None, None
    try:
        value = int(text)
    except (TypeError, ValueError):
        return None, f"{label} must be a whole number."
    if minimum is not None and value < minimum:
        return None, f"{label} must be at least {minimum}."
    if maximum is not None and value > maximum:
        return None, f"{label} must be {maximum} or less."
    return value, None


def _owned_or_none(model, row_id):
    return model.query.filter_by(id=row_id, user_id=current_user.id).first()


def _get_owned(model, row_id):
    return model.query.filter_by(id=row_id, user_id=current_user.id).first()


# ---------------------------------------------------------------------------
# Income
# ---------------------------------------------------------------------------


def _validate_income_form(form_data, is_edit=False):
    errors = {}
    cleaned = {}
    title, err = _validate_text(form_data.get("title", ""), "Income title", 120, required=True)
    if err:
        errors["title"] = err
    cleaned["title"] = title
    amount, err = parse_money(form_data.get("amount", ""))
    if err:
        errors["amount"] = err
    cleaned["amount"] = amount
    category = (form_data.get("category", "") or "").strip()
    if category not in INCOME_CATEGORIES:
        errors["category"] = "Please select a valid income category."
    cleaned["category"] = category
    income_date, err = _parse_date_value(form_data.get("income_date", ""), "Income date")
    if err:
        errors["income_date"] = err
    cleaned["income_date"] = income_date
    payment_method = (form_data.get("payment_method", "") or "").strip()
    if payment_method not in INCOME_PAYMENT_METHODS:
        errors["payment_method"] = "Please select a valid payment method."
    cleaned["payment_method"] = payment_method
    description, err = _validate_text(
        form_data.get("description", ""), "Description", 500, multiline=True
    )
    if err:
        errors["description"] = err
    cleaned["description"] = description or ""
    status = (form_data.get("income_status", "received") or "received").strip().lower()
    if status not in INCOME_STATUSES:
        errors["income_status"] = "Please select received or expected income."
    cleaned["income_status"] = status
    is_recurring = form_data.get("is_recurring") in {"on", "true", "1", "yes"}
    cleaned["is_recurring"] = is_recurring
    frequency = (form_data.get("recurring_frequency", "monthly") or "monthly").strip().lower()
    start_date = income_date
    end_date = None
    if is_recurring and not is_edit:
        if frequency not in RECURRING_FREQUENCIES:
            errors["recurring_frequency"] = "Please select a valid recurring frequency."
        raw_start = form_data.get("recurring_start_date", "").strip()
        if raw_start:
            start_date, err = _parse_date_value(raw_start, "Recurring start date")
            if err:
                errors["recurring_start_date"] = err
        if form_data.get("recurring_end_date", "").strip():
            end_date, err = _parse_date_value(
                form_data.get("recurring_end_date", ""), "Recurring end date", required=False
            )
            if err:
                errors["recurring_end_date"] = err
        if start_date and end_date and end_date < start_date:
            errors["recurring_end_date"] = "Recurring end date cannot be before start date."
    cleaned["frequency"] = frequency
    cleaned["recurring_start_date"] = start_date
    cleaned["recurring_end_date"] = end_date
    return cleaned, errors


def _render_income_form(form_title, form_subtitle, form_action, submit_label, form_data, errors=None):
    return (
        render_template(
            "income_form.html",
            active_page="income",
            form_title=form_title,
            form_subtitle=form_subtitle,
            form_action=form_action,
            submit_label=submit_label,
            form_data=form_data,
            errors=errors or {},
            income_categories=INCOME_CATEGORIES,
            payment_methods=INCOME_PAYMENT_METHODS,
            frequencies=RECURRING_FREQUENCIES,
        ),
        400 if errors else 200,
    )


def _income_query_from_args(user_id, args):
    query = Income.query.filter(Income.user_id == user_id)
    warnings = []
    search_query = (args.get("q") or "").strip()
    if len(search_query) > 100:
        search_query = search_query[:100]
        warnings.append("Search text was shortened to 100 characters.")
    category = (args.get("category") or "").strip()
    if category and category not in INCOME_CATEGORIES:
        warnings.append("Invalid income category filter ignored.")
        category = ""
    status = (args.get("status") or "").strip().lower()
    if status and status not in INCOME_STATUSES:
        warnings.append("Invalid income status filter ignored.")
        status = ""
    start_raw = (args.get("start_date") or "").strip()
    end_raw = (args.get("end_date") or "").strip()
    start_date = end_date = None
    if start_raw:
        try:
            start_date = date.fromisoformat(start_raw)
        except ValueError:
            warnings.append("Invalid start date filter ignored.")
            start_raw = ""
    if end_raw:
        try:
            end_date = date.fromisoformat(end_raw)
        except ValueError:
            warnings.append("Invalid end date filter ignored.")
            end_raw = ""
    if start_date and end_date and start_date > end_date:
        warnings.append("Start date cannot be after end date; date filters were cleared.")
        start_date = end_date = None
        start_raw = end_raw = ""

    if search_query:
        query = query.filter(
            Income.title.ilike(f"%{escape_like(search_query)}%", escape="\\")
        )
    if category:
        query = query.filter(Income.category == category)
    if status:
        query = query.filter(Income.income_status == status)
    if start_date:
        query = query.filter(Income.income_date >= start_date)
    if end_date:
        query = query.filter(Income.income_date <= end_date)
    filters = {
        "q": search_query,
        "category": category,
        "status": status,
        "start_date": start_date,
        "end_date": end_date,
        "raw": {
            "q": search_query,
            "category": category,
            "status": status,
            "start_date": start_raw,
            "end_date": end_raw,
        },
    }
    return query, filters, warnings


@bp.route("/income")
@login_required
def income_page():
    query, filters, warnings = _income_query_from_args(current_user.id, request.args)
    for warning in warnings:
        flash(warning, "warning")
    try:
        incomes = query.order_by(Income.income_date.desc(), Income.id.desc()).all()
    except SQLAlchemyError:
        db.session.rollback()
        flash("Could not load income records due to a database error.", "danger")
        incomes = []
    filtered_received = q2(
        sum(
            (q2(row.amount) for row in incomes if row.income_status == "received"),
            ZERO,
        )
    )
    filtered_expected = q2(
        sum(
            (q2(row.amount) for row in incomes if row.income_status == "expected"),
            ZERO,
        )
    )

    today = date.today()
    month_start = date(today.year, today.month, 1)
    next_year, next_month = shift_month(today.year, today.month, 1)
    month_end = date(next_year, next_month, 1) - timedelta(days=1)
    year_start = date(today.year, 1, 1)
    year_end = date(today.year, 12, 31)

    def summary_between(start, end):
        rows = (
            db.session.query(Income.income_status, func.coalesce(func.sum(Income.amount), 0))
            .filter(
                Income.user_id == current_user.id,
                Income.income_date >= start,
                Income.income_date <= end,
            )
            .group_by(Income.income_status)
            .all()
        )
        data = {status: q2(total) for status, total in rows}
        return data.get("received", ZERO), data.get("expected", ZERO)

    try:
        month_received, month_expected = summary_between(month_start, month_end)
        year_received, year_expected = summary_between(year_start, year_end)
        recurring_schedules = (
            RecurringIncome.query.filter_by(user_id=current_user.id)
            .order_by(RecurringIncome.start_date.desc(), RecurringIncome.id.desc())
            .all()
        )
    except SQLAlchemyError:
        db.session.rollback()
        flash("Could not load income summaries due to a database error.", "danger")
        month_received = month_expected = year_received = year_expected = ZERO
        recurring_schedules = []

    return render_template(
        "income.html",
        active_page="income",
        incomes=incomes,
        filters=filters,
        income_categories=INCOME_CATEGORIES,
        income_statuses=INCOME_STATUSES,
        filtered_received=filtered_received,
        filtered_expected=filtered_expected,
        month_received=month_received,
        month_expected=month_expected,
        year_received=year_received,
        year_expected=year_expected,
        recurring_schedules=recurring_schedules,
    )


@bp.route("/income/add", methods=["GET", "POST"])
@login_required
def income_add():
    today = date.today()
    if request.method == "POST":
        cleaned, errors = _validate_income_form(request.form)
        if errors:
            _flash_errors(errors)
            return _render_income_form(
                "Add Income",
                "Record salary, freelance, business, or other income.",
                url_for("phase9.income_add"),
                "Save Income",
                request.form,
                errors,
            )
        try:
            if cleaned["is_recurring"]:
                schedule = RecurringIncome.query.filter_by(
                    user_id=current_user.id,
                    title=cleaned["title"],
                    category=cleaned["category"],
                    amount=cleaned["amount"],
                    frequency=cleaned["frequency"],
                    start_date=cleaned["recurring_start_date"],
                ).first()
                if schedule is not None:
                    errors["recurring"] = (
                        "A matching recurring income schedule already exists. "
                        "Duplicate recurring entries are not allowed."
                    )
                    _flash_errors(errors)
                    return _render_income_form(
                        "Add Income",
                        "Record salary, freelance, business, or other income.",
                        url_for("phase9.income_add"),
                        "Save Income",
                        request.form,
                        errors,
                    )
                schedule = RecurringIncome(
                    user_id=current_user.id,
                    title=cleaned["title"],
                    amount=cleaned["amount"],
                    category=cleaned["category"],
                    payment_method=cleaned["payment_method"],
                    description=cleaned["description"],
                    frequency=cleaned["frequency"],
                    start_date=cleaned["recurring_start_date"],
                    end_date=cleaned["recurring_end_date"],
                    is_active=True,
                )
                db.session.add(schedule)
                db.session.flush()
                horizon = cleaned["recurring_end_date"] or add_months(
                    max(today, cleaned["recurring_start_date"]), 12
                )
                occurrences = list(
                    iter_recurring_dates(
                        cleaned["recurring_start_date"],
                        cleaned["frequency"],
                        cleaned["recurring_end_date"],
                        through_date=horizon,
                        limit=120,
                    )
                )
                for index, occurrence_date in enumerate(occurrences):
                    if index == 0:
                        occurrence_status = cleaned["income_status"]
                    else:
                        occurrence_status = (
                            "received" if occurrence_date <= today else "expected"
                        )
                    db.session.add(
                        Income(
                            user_id=current_user.id,
                            title=cleaned["title"],
                            amount=cleaned["amount"],
                            category=cleaned["category"],
                            income_date=occurrence_date,
                            payment_method=cleaned["payment_method"],
                            description=cleaned["description"],
                            is_recurring=True,
                            recurring_frequency=cleaned["frequency"],
                            recurring_start_date=cleaned["recurring_start_date"],
                            recurring_end_date=cleaned["recurring_end_date"],
                            recurring_income_id=schedule.id,
                            income_status=occurrence_status,
                        )
                    )
            else:
                db.session.add(
                    Income(
                        user_id=current_user.id,
                        title=cleaned["title"],
                        amount=cleaned["amount"],
                        category=cleaned["category"],
                        income_date=cleaned["income_date"],
                        payment_method=cleaned["payment_method"],
                        description=cleaned["description"],
                        is_recurring=False,
                        income_status=cleaned["income_status"],
                    )
                )
            db.session.commit()
        except IntegrityError:
            db.session.rollback()
            errors["recurring"] = (
                "A duplicate income entry or recurring schedule was detected. "
                "Please review the existing entries."
            )
            _flash_errors(errors)
            return _render_income_form(
                "Add Income",
                "Record salary, freelance, business, or other income.",
                url_for("phase9.income_add"),
                "Save Income",
                request.form,
                errors,
            )
        except SQLAlchemyError:
            db.session.rollback()
            flash("Could not save income due to a database error.", "danger")
            return _render_income_form(
                "Add Income",
                "Record salary, freelance, business, or other income.",
                url_for("phase9.income_add"),
                "Save Income",
                request.form,
                {},
            )
        from app.utils.orb_events import queue_orb_event

        queue_orb_event("finvora:income-added", label="Income recorded")
        flash(f'Added income "{cleaned["title"]}".', "success")
        return redirect(url_for("phase9.income_page"))

    form_data = {
        "income_date": today.isoformat(),
        "payment_method": "Bank Transfer",
        "income_status": "received",
        "recurring_frequency": "monthly",
        "recurring_start_date": today.isoformat(),
    }
    return _render_income_form(
        "Add Income",
        "Record salary, freelance, business, or other income.",
        url_for("phase9.income_add"),
        "Save Income",
        form_data,
    )


@bp.route("/income/<int:income_id>/edit", methods=["GET", "POST"])
@login_required
def income_edit(income_id):
    income = _get_owned(Income, income_id)
    if income is None:
        flash("Income not found.", "warning")
        return redirect(url_for("phase9.income_page"))
    if request.method == "POST":
        cleaned, errors = _validate_income_form(request.form, is_edit=True)
        if errors:
            _flash_errors(errors)
            return _render_income_form(
                "Edit Income",
                "Update your income record.",
                url_for("phase9.income_edit", income_id=income.id),
                "Update Income",
                request.form,
                errors,
            )
        income.title = cleaned["title"]
        income.amount = cleaned["amount"]
        income.category = cleaned["category"]
        income.income_date = cleaned["income_date"]
        income.payment_method = cleaned["payment_method"]
        income.description = cleaned["description"]
        income.income_status = cleaned["income_status"]
        income.user_id = current_user.id
        income.updated_at = utcnow()
        try:
            db.session.commit()
        except SQLAlchemyError:
            db.session.rollback()
            flash("Could not update income due to a database error.", "danger")
            return _render_income_form(
                "Edit Income",
                "Update your income record.",
                url_for("phase9.income_edit", income_id=income.id),
                "Update Income",
                request.form,
                {},
            )
        flash(f'Updated income "{income.title}".', "success")
        return redirect(url_for("phase9.income_page"))

    form_data = {
        "title": income.title,
        "amount": f"{income.amount:.2f}",
        "category": income.category,
        "income_date": income.income_date.isoformat(),
        "payment_method": income.payment_method,
        "description": income.description,
        "income_status": income.income_status,
        "is_recurring": "on" if income.is_recurring else "",
        "recurring_frequency": income.recurring_frequency or "monthly",
    }
    return _render_income_form(
        "Edit Income",
        "Update your income record.",
        url_for("phase9.income_edit", income_id=income.id),
        "Update Income",
        form_data,
    )


@bp.route("/income/<int:income_id>/delete", methods=["POST"])
@login_required
def income_delete(income_id):
    income = _get_owned(Income, income_id)
    if income is None:
        flash("Income not found or already deleted.", "warning")
        return redirect(url_for("phase9.income_page"))
    title = income.title
    try:
        db.session.delete(income)
        db.session.commit()
    except SQLAlchemyError:
        db.session.rollback()
        flash("Could not delete income due to a database error.", "danger")
        return redirect(url_for("phase9.income_page"))
    flash(f'Deleted income "{title}".', "success")
    return redirect(url_for("phase9.income_page"))


@bp.route("/income/export")
@login_required
def income_export():
    query, filters, _ = _income_query_from_args(current_user.id, request.args)
    try:
        rows = query.order_by(Income.income_date.desc(), Income.id.desc()).all()
    except SQLAlchemyError:
        db.session.rollback()
        flash("Could not export income due to a database error.", "danger")
        return redirect(url_for("phase9.income_page"))
    output = io.StringIO()
    writer = csv.writer(output)
    writer.writerow(
        ["date", "title", "category", "status", "payment_method", "amount", "description"]
    )
    for row in rows:
        writer.writerow(
            [
                row.income_date.isoformat(),
                _csv_safe(row.title),
                _csv_safe(row.category),
                _csv_safe(row.income_status),
                _csv_safe(row.payment_method),
                f"{q2(row.amount):.2f}",
                _csv_safe(row.description),
            ]
        )
    return Response(
        output.getvalue(),
        mimetype="text/csv; charset=utf-8",
        headers={
            "Content-Disposition": f'attachment; filename="income_report_{date.today().isoformat()}.csv"',
            "Cache-Control": "no-store",
        },
    )


# ---------------------------------------------------------------------------
# Savings goals
# ---------------------------------------------------------------------------


def _validate_savings_form(form_data, require_status=False):
    errors = {}
    cleaned = {}
    goal_name, err = _validate_text(form_data.get("goal_name", ""), "Goal name", 120, required=True)
    if err:
        errors["goal_name"] = err
    cleaned["goal_name"] = goal_name
    target_amount, err = parse_money(form_data.get("target_amount", ""))
    if err:
        errors["target_amount"] = err
    cleaned["target_amount"] = target_amount
    target_date, err = _parse_date_value(
        form_data.get("target_date", ""), "Target date", required=False
    )
    if err:
        errors["target_date"] = err
    cleaned["target_date"] = target_date
    description, err = _validate_text(
        form_data.get("description", ""), "Description", 500, multiline=True
    )
    if err:
        errors["description"] = err
    cleaned["description"] = description or ""
    priority = (form_data.get("priority", "medium") or "medium").strip().lower()
    if priority not in SAVINGS_PRIORITIES:
        errors["priority"] = "Please select a valid priority."
    cleaned["priority"] = priority
    status = (form_data.get("status", "active") or "active").strip().lower()
    if require_status and status not in SAVINGS_STATUSES:
        errors["status"] = "Please select a valid status."
    cleaned["status"] = status
    return cleaned, errors


def _render_savings_form(form_title, form_subtitle, form_action, submit_label, form_data, errors=None):
    return (
        render_template(
            "savings_form.html",
            active_page="savings",
            form_title=form_title,
            form_subtitle=form_subtitle,
            form_action=form_action,
            submit_label=submit_label,
            form_data=form_data,
            errors=errors or {},
            priorities=SAVINGS_PRIORITIES,
            statuses=SAVINGS_STATUSES,
        ),
        400 if errors else 200,
    )


def _savings_goal_items(user_id, today=None):
    today = today or date.today()
    goals = (
        SavingsGoal.query.filter_by(user_id=user_id)
        .order_by(SavingsGoal.created_at.desc(), SavingsGoal.id.desc())
        .all()
    )
    transactions = (
        SavingsTransaction.query.filter_by(user_id=user_id)
        .order_by(SavingsTransaction.transaction_date.desc(), SavingsTransaction.id.desc())
        .all()
    )
    by_goal = defaultdict(list)
    for tx in transactions:
        by_goal[tx.goal_id].append(tx)
    items = []
    for goal in goals:
        metrics = savings_goal_metrics(goal, by_goal.get(goal.id, []), today=today)
        items.append({"goal": goal, "metrics": metrics})
    return items, transactions, by_goal


@bp.route("/savings")
@login_required
def savings_page():
    status_filter = (request.args.get("status") or "").strip().lower()
    if status_filter and status_filter not in SAVINGS_STATUSES:
        flash("Invalid savings status filter ignored.", "warning")
        status_filter = ""
    try:
        all_items, transactions, _ = _savings_goal_items(current_user.id)
    except SQLAlchemyError:
        db.session.rollback()
        flash("Could not load savings goals due to a database error.", "danger")
        all_items = []
        transactions = []
    goal_map = {item["goal"].id: item["goal"] for item in all_items}
    items = (
        [item for item in all_items if item["goal"].status == status_filter]
        if status_filter
        else all_items
    )
    total_target = q2(sum((item["metrics"]["target"] for item in items), ZERO))
    total_saved = q2(sum((item["metrics"]["saved"] for item in items), ZERO))
    total_remaining = q2(
        sum((item["metrics"]["remaining"] for item in items), ZERO)
    )
    today = date.today()
    month_start = date(today.year, today.month, 1)
    next_year, next_month = shift_month(today.year, today.month, 1)
    month_end = date(next_year, next_month, 1) - timedelta(days=1)
    month_contributions = q2(
        sum(
            (
                q2(tx.amount)
                for tx in transactions
                if tx.transaction_type == "contribution"
                and month_start <= tx.transaction_date <= month_end
            ),
            ZERO,
        )
    )
    return render_template(
        "savings.html",
        active_page="savings",
        items=items,
        transactions=transactions,
        goal_map=goal_map,
        status_filter=status_filter,
        statuses=SAVINGS_STATUSES,
        total_target=total_target,
        total_saved=total_saved,
        total_remaining=total_remaining,
        month_contributions=month_contributions,
        today=today,
    )


@bp.route("/savings/add", methods=["GET", "POST"])
@login_required
def savings_add():
    if request.method == "POST":
        cleaned, errors = _validate_savings_form(request.form)
        if errors:
            _flash_errors(errors)
            return _render_savings_form(
                "Create Savings Goal",
                "Set a target and start tracking contributions.",
                url_for("phase9.savings_add"),
                "Create Goal",
                request.form,
                errors,
            )
        goal = SavingsGoal(
            user_id=current_user.id,
            goal_name=cleaned["goal_name"],
            target_amount=cleaned["target_amount"],
            target_date=cleaned["target_date"],
            description=cleaned["description"],
            priority=cleaned["priority"],
            status="active",
        )
        try:
            db.session.add(goal)
            db.session.commit()
        except SQLAlchemyError:
            db.session.rollback()
            flash("Could not create savings goal due to a database error.", "danger")
            return _render_savings_form(
                "Create Savings Goal",
                "Set a target and start tracking contributions.",
                url_for("phase9.savings_add"),
                "Create Goal",
                request.form,
                {},
            )
        from app.utils.orb_events import queue_orb_event

        queue_orb_event("finvora:financial-data-updated", label="Savings goal created")
        flash(f'Created savings goal "{goal.goal_name}".', "success")
        return redirect(url_for("phase9.savings_page"))

    return _render_savings_form(
        "Create Savings Goal",
        "Set a target and start tracking contributions.",
        url_for("phase9.savings_add"),
        "Create Goal",
        {"priority": "medium", "target_date": add_months(date.today(), 12).isoformat()},
    )


@bp.route("/savings/<int:goal_id>/edit", methods=["GET", "POST"])
@login_required
def savings_edit(goal_id):
    goal = _get_owned(SavingsGoal, goal_id)
    if goal is None:
        flash("Savings goal not found.", "warning")
        return redirect(url_for("phase9.savings_page"))
    if request.method == "POST":
        cleaned, errors = _validate_savings_form(request.form, require_status=True)
        if errors:
            _flash_errors(errors)
            return _render_savings_form(
                "Edit Savings Goal",
                "Update goal details, status, or priority.",
                url_for("phase9.savings_edit", goal_id=goal.id),
                "Update Goal",
                request.form,
                errors,
            )
        goal.goal_name = cleaned["goal_name"]
        goal.target_amount = cleaned["target_amount"]
        goal.target_date = cleaned["target_date"]
        goal.description = cleaned["description"]
        goal.priority = cleaned["priority"]
        goal.status = cleaned["status"]
        goal.updated_at = utcnow()
        goal.user_id = current_user.id
        try:
            db.session.commit()
        except SQLAlchemyError:
            db.session.rollback()
            flash("Could not update savings goal due to a database error.", "danger")
            return _render_savings_form(
                "Edit Savings Goal",
                "Update goal details, status, or priority.",
                url_for("phase9.savings_edit", goal_id=goal.id),
                "Update Goal",
                request.form,
                {},
            )
        flash(f'Updated savings goal "{goal.goal_name}".', "success")
        return redirect(url_for("phase9.savings_page"))

    form_data = {
        "goal_name": goal.goal_name,
        "target_amount": f"{goal.target_amount:.2f}",
        "target_date": goal.target_date.isoformat() if goal.target_date else "",
        "description": goal.description,
        "priority": goal.priority,
        "status": goal.status,
    }
    return _render_savings_form(
        "Edit Savings Goal",
        "Update goal details, status, or priority.",
        url_for("phase9.savings_edit", goal_id=goal.id),
        "Update Goal",
        form_data,
    )


@bp.route("/savings/<int:goal_id>/archive", methods=["POST"])
@login_required
def savings_archive(goal_id):
    goal = _get_owned(SavingsGoal, goal_id)
    if goal is None:
        flash("Savings goal not found.", "warning")
        return redirect(url_for("phase9.savings_page"))
    goal.status = "archived"
    goal.updated_at = utcnow()
    try:
        db.session.commit()
    except SQLAlchemyError:
        db.session.rollback()
        flash("Could not archive savings goal due to a database error.", "danger")
        return redirect(url_for("phase9.savings_page"))
    flash(f'Archived savings goal "{goal.goal_name}". Contribution history is preserved.', "success")
    return redirect(url_for("phase9.savings_page"))


@bp.route("/savings/<int:goal_id>/transaction", methods=["POST"])
@login_required
def savings_transaction(goal_id):
    goal = _get_owned(SavingsGoal, goal_id)
    if goal is None:
        flash("Savings goal not found.", "warning")
        return redirect(url_for("phase9.savings_page"))
    errors = {}
    amount, err = parse_money(request.form.get("amount", ""))
    if err:
        errors["amount"] = err
    tx_type = (request.form.get("transaction_type", "contribution") or "").strip().lower()
    if tx_type not in SAVINGS_TRANSACTION_TYPES:
        errors["transaction_type"] = "Please select contribution or withdrawal."
    tx_date, err = _parse_date_value(
        request.form.get("transaction_date", ""), "Transaction date"
    )
    if err:
        errors["transaction_date"] = err
    notes, err = _validate_text(request.form.get("notes", ""), "Notes", 300, multiline=True)
    if err:
        errors["notes"] = err
    if goal.status == "archived":
        errors["goal"] = "Archived goals cannot receive new transactions."
    existing_txs = SavingsTransaction.query.filter_by(
        goal_id=goal.id, user_id=current_user.id
    ).all()
    current_saved = q2(
        sum(
            (
                q2(tx.amount)
                if tx.transaction_type == "contribution"
                else -q2(tx.amount)
                for tx in existing_txs
            ),
            ZERO,
        )
    )
    if tx_type == "withdrawal" and amount is not None and amount > current_saved:
        errors["amount"] = (
            "Withdrawal cannot exceed the saved balance of "
            f"{current_saved:.2f}."
        )
    if errors:
        _flash_errors(errors)
        return redirect(url_for("phase9.savings_page"))

    new_tx = SavingsTransaction(
        user_id=current_user.id,
        goal_id=goal.id,
        amount=amount,
        transaction_type=tx_type,
        transaction_date=tx_date,
        notes=notes or "",
    )
    was_completed = goal.status == "completed" or (
        q2(goal.target_amount) > ZERO and current_saved >= q2(goal.target_amount)
    )
    new_saved = q2(
        current_saved + amount if tx_type == "contribution" else current_saved - amount
    )
    target_dec = q2(goal.target_amount)
    prev_pct = float(min((max(current_saved, ZERO) / target_dec) * Decimal("100"), Decimal("100"))) if target_dec > ZERO else 0.0
    next_pct = float(min((max(new_saved, ZERO) / target_dec) * Decimal("100"), Decimal("100"))) if target_dec > ZERO else 0.0
    if goal.status != "archived":
        if new_saved >= target_dec:
            goal.status = "completed"
        elif goal.status == "completed":
            goal.status = "active"
    goal.updated_at = utcnow()
    try:
        db.session.add(new_tx)
        db.session.commit()
    except SQLAlchemyError:
        db.session.rollback()
        flash("Could not save savings transaction due to a database error.", "danger")
        return redirect(url_for("phase9.savings_page"))
    from app.utils.orb_events import queue_orb_event

    just_completed = (not was_completed) and (goal.status == "completed") and (tx_type == "contribution")
    if tx_type == "contribution":
        queue_orb_event(
            "finvora:savings-contributed",
            label="Savings progress updated",
            prevPct=prev_pct,
            nextPct=next_pct,
        )
        if just_completed:
            queue_orb_event(
                "finvora:goal-completed",
                label="Savings goal achieved!",
                goalName=goal.goal_name,
                prevPct=prev_pct,
                nextPct=100.0,
            )
    else:
        queue_orb_event("finvora:financial-data-updated", label="Savings balance updated", prevPct=prev_pct, nextPct=next_pct)
    label = "Contribution" if tx_type == "contribution" else "Withdrawal"
    flash(f"{label} of ₹{amount:,.2f} recorded for {goal.goal_name}.", "success")
    return redirect(url_for("phase9.savings_page"))


@bp.route("/savings/export")
@login_required
def savings_export():
    try:
        items, transactions, by_goal = _savings_goal_items(current_user.id)
    except SQLAlchemyError:
        db.session.rollback()
        flash("Could not export savings due to a database error.", "danger")
        return redirect(url_for("phase9.savings_page"))
    output = io.StringIO()
    writer = csv.writer(output)
    writer.writerow(["goal", "status", "priority", "target_amount", "saved_amount", "remaining_amount", "completion_pct", "target_date"])
    for item in items:
        goal = item["goal"]
        metrics = item["metrics"]
        writer.writerow(
            [
                _csv_safe(goal.goal_name),
                _csv_safe(goal.status),
                _csv_safe(goal.priority),
                f"{metrics['target']:.2f}",
                f"{metrics['saved']:.2f}",
                f"{metrics['remaining']:.2f}",
                f"{metrics['completion_pct']}",
                goal.target_date.isoformat() if goal.target_date else "",
            ]
        )
    writer.writerow([])
    writer.writerow(["date", "goal", "type", "amount", "notes"])
    goal_map = {item["goal"].id: item["goal"] for item in items}
    for tx in transactions:
        goal = goal_map.get(tx.goal_id)
        writer.writerow(
            [
                tx.transaction_date.isoformat(),
                _csv_safe(goal.goal_name if goal else ""),
                _csv_safe(tx.transaction_type),
                f"{q2(tx.amount):.2f}",
                _csv_safe(tx.notes),
            ]
        )
    return Response(
        output.getvalue(),
        mimetype="text/csv; charset=utf-8",
        headers={
            "Content-Disposition": f'attachment; filename="savings_report_{date.today().isoformat()}.csv"',
            "Cache-Control": "no-store",
        },
    )


# ---------------------------------------------------------------------------
# Debts / repayments
# ---------------------------------------------------------------------------


def _validate_debt_form(form_data, existing=None):
    errors = {}
    cleaned = {}
    lender_name, err = _validate_text(
        form_data.get("lender_name", ""), "Lender name", 120, required=True
    )
    if err:
        errors["lender_name"] = err
    cleaned["lender_name"] = lender_name
    loan_type = (form_data.get("loan_type", "") or "").strip()
    if loan_type not in LOAN_TYPES:
        errors["loan_type"] = "Please select a valid loan type."
    cleaned["loan_type"] = loan_type
    original_principal, err = parse_money(form_data.get("original_principal", ""))
    if err:
        errors["original_principal"] = err
    cleaned["original_principal"] = original_principal
    opening_raw = (form_data.get("opening_outstanding_balance", "") or "").strip()
    if not opening_raw and original_principal is not None:
        opening_balance = original_principal
    else:
        opening_balance, err = parse_money(opening_raw, allow_zero=True)
        if err:
            errors["opening_outstanding_balance"] = err
    if opening_balance is not None and opening_balance <= 0:
        errors["opening_outstanding_balance"] = (
            "Opening outstanding balance must be greater than zero."
        )
    if (
        original_principal is not None
        and opening_balance is not None
        and opening_balance > original_principal
    ):
        errors["opening_outstanding_balance"] = (
            "Opening outstanding balance cannot exceed the original principal."
        )
    cleaned["opening_outstanding_balance"] = opening_balance
    annual_rate, err = parse_rate(form_data.get("annual_interest_rate", ""))
    if err:
        errors["annual_interest_rate"] = err
    cleaned["annual_interest_rate"] = annual_rate
    interest_method = (form_data.get("interest_method", "") or "").strip().lower()
    if loan_type == "Credit Card":
        # Revolving credit card debt is never auto-amortized with an EMI schedule.
        interest_method = "revolving"
    if interest_method not in INTEREST_METHODS:
        errors["interest_method"] = "Please select a valid interest method."
    cleaned["interest_method"] = interest_method
    tenure_months, err = _parse_int_value(
        form_data.get("tenure_months", ""), "Tenure (months)", 1, 600
    )
    if err:
        errors["tenure_months"] = err
    cleaned["tenure_months"] = tenure_months
    start_date, err = _parse_date_value(form_data.get("start_date", ""), "Start date")
    if err:
        errors["start_date"] = err
    cleaned["start_date"] = start_date
    due_date, err = _parse_date_value(form_data.get("due_date", ""), "Due date")
    if err:
        errors["due_date"] = err
    if start_date and due_date and due_date < start_date:
        errors["due_date"] = "Due date cannot be before the start date."
    cleaned["due_date"] = due_date
    emi_raw = (form_data.get("emi_amount", "") or "").strip()
    if not emi_raw:
        emi_amount = None
    else:
        emi_amount, err = parse_money(emi_raw, allow_zero=True)
        if err:
            errors["emi_amount"] = err
    minimum_raw = (form_data.get("minimum_payment", "") or "").strip()
    if not minimum_raw:
        minimum_payment = ZERO
    else:
        minimum_payment, err = parse_money(minimum_raw, allow_zero=True)
        if err:
            errors["minimum_payment"] = err
    cleaned["minimum_payment"] = minimum_payment
    notes, err = _validate_text(form_data.get("notes", ""), "Notes", 500, multiline=True)
    if err:
        errors["notes"] = err
    cleaned["notes"] = notes or ""

    if not errors:
        if interest_method == "revolving":
            # Revolving credit card debt is never auto-amortized with an EMI.
            if minimum_payment == ZERO and emi_amount and emi_amount > ZERO:
                minimum_payment = emi_amount
                cleaned["minimum_payment"] = minimum_payment
            emi_amount = ZERO
            cleaned["emi_amount"] = emi_amount
        elif emi_amount is None or emi_amount == ZERO:
            try:
                calc = calculate_emi(
                    opening_balance,
                    annual_rate,
                    tenure_months,
                    start_date=start_date,
                )
                emi_amount = calc["monthly_emi"]
            except ValueError:
                emi_amount = ZERO
            cleaned["emi_amount"] = emi_amount
        else:
            cleaned["emi_amount"] = emi_amount
    else:
        cleaned["emi_amount"] = emi_amount
    return cleaned, errors


def _render_debt_form(form_title, form_subtitle, form_action, submit_label, form_data, errors=None):
    return (
        render_template(
            "debt_form.html",
            active_page="debts",
            form_title=form_title,
            form_subtitle=form_subtitle,
            form_action=form_action,
            submit_label=submit_label,
            form_data=form_data,
            errors=errors or {},
            loan_types=LOAN_TYPES,
            interest_methods=INTEREST_METHODS,
        ),
        400 if errors else 200,
    )


def _debt_items(user_id, status_filter=""):
    query = Debt.query.filter_by(user_id=user_id)
    if status_filter:
        query = query.filter_by(status=status_filter)
    debts = query.order_by(Debt.created_at.desc(), Debt.id.desc()).all()
    payments = (
        DebtPayment.query.filter_by(user_id=user_id)
        .order_by(DebtPayment.payment_date.desc(), DebtPayment.id.desc())
        .all()
    )
    by_debt = defaultdict(list)
    for payment in payments:
        by_debt[payment.debt_id].append(payment)
    items = [
        {"debt": debt, "metrics": debt_metrics(debt, by_debt.get(debt.id, []))}
        for debt in debts
    ]
    return items, payments, by_debt


@bp.route("/debts")
@login_required
def debts_page():
    status_filter = (request.args.get("status") or "").strip().lower()
    if status_filter and status_filter not in DEBT_STATUSES:
        flash("Invalid debt status filter ignored.", "warning")
        status_filter = ""
    try:
        all_items, _, _ = _debt_items(current_user.id)
    except SQLAlchemyError:
        db.session.rollback()
        flash("Could not load debts due to a database error.", "danger")
        all_items = []
    items = (
        [item for item in all_items if item["debt"].status == status_filter]
        if status_filter
        else all_items
    )
    total_outstanding = q2(
        sum((item["metrics"]["outstanding"] for item in all_items if item["debt"].status == "active"), ZERO)
    )
    total_monthly_emi = q2(
        sum(
            (
                q2(item["debt"].emi_amount)
                if item["debt"].interest_method != "revolving"
                else q2(item["debt"].minimum_payment)
                for item in all_items
                if item["debt"].status == "active"
            ),
            ZERO,
        )
    )
    total_interest_paid = q2(
        sum((item["metrics"]["interest_paid"] for item in all_items), ZERO)
    )
    overdue_count = sum(
        1 for item in all_items if item["debt"].status == "active" and item["metrics"]["overdue"]
    )
    return render_template(
        "debts.html",
        active_page="debts",
        items=items,
        all_items=all_items,
        status_filter=status_filter,
        statuses=DEBT_STATUSES,
        total_outstanding=total_outstanding,
        total_monthly_emi=total_monthly_emi,
        total_interest_paid=total_interest_paid,
        overdue_count=overdue_count,
        today=date.today(),
    )


@bp.route("/debts/add", methods=["GET", "POST"])
@login_required
def debt_add():
    today = date.today()
    if request.method == "POST":
        cleaned, errors = _validate_debt_form(request.form)
        if errors:
            _flash_errors(errors)
            return _render_debt_form(
                "Add Debt",
                "Track a loan, credit card, or informal borrowing.",
                url_for("phase9.debt_add"),
                "Save Debt",
                request.form,
                errors,
            )
        debt = Debt(
            user_id=current_user.id,
            lender_name=cleaned["lender_name"],
            loan_type=cleaned["loan_type"],
            original_principal=cleaned["original_principal"],
            opening_outstanding_balance=cleaned["opening_outstanding_balance"],
            annual_interest_rate=cleaned["annual_interest_rate"],
            interest_method=cleaned["interest_method"],
            tenure_months=cleaned["tenure_months"],
            start_date=cleaned["start_date"],
            due_date=cleaned["due_date"],
            emi_amount=cleaned["emi_amount"] or ZERO,
            minimum_payment=cleaned["minimum_payment"] or ZERO,
            notes=cleaned["notes"],
            status="active",
        )
        try:
            db.session.add(debt)
            db.session.flush()
            ensure_debt_reminder(debt, today=today)
            db.session.commit()
        except IntegrityError:
            db.session.rollback()
            flash("Could not save debt because a duplicate reminder or record conflict occurred.", "danger")
            return _render_debt_form(
                "Add Debt",
                "Track a loan, credit card, or informal borrowing.",
                url_for("phase9.debt_add"),
                "Save Debt",
                request.form,
                {},
            )
        except SQLAlchemyError:
            db.session.rollback()
            flash("Could not save debt due to a database error.", "danger")
            return _render_debt_form(
                "Add Debt",
                "Track a loan, credit card, or informal borrowing.",
                url_for("phase9.debt_add"),
                "Save Debt",
                request.form,
                {},
            )
        flash(f'Added debt "{debt.lender_name}".', "success")
        return redirect(url_for("phase9.debt_detail", debt_id=debt.id))

    form_data = {
        "start_date": today.isoformat(),
        "due_date": add_months(today, 1).isoformat(),
        "tenure_months": "12",
        "annual_interest_rate": "0",
        "interest_method": "reducing_balance",
        "loan_type": "Personal Loan",
    }
    return _render_debt_form(
        "Add Debt",
        "Track a loan, credit card, or informal borrowing.",
        url_for("phase9.debt_add"),
        "Save Debt",
        form_data,
    )


@bp.route("/debts/<int:debt_id>/edit", methods=["GET", "POST"])
@login_required
def debt_edit(debt_id):
    debt = _get_owned(Debt, debt_id)
    if debt is None:
        flash("Debt not found.", "warning")
        return redirect(url_for("phase9.debts_page"))
    if request.method == "POST":
        cleaned, errors = _validate_debt_form(request.form, existing=debt)
        if errors:
            _flash_errors(errors)
            return _render_debt_form(
                "Edit Debt",
                "Update debt terms and due date.",
                url_for("phase9.debt_edit", debt_id=debt.id),
                "Update Debt",
                request.form,
                errors,
            )
        old_due_date = debt.due_date
        debt.lender_name = cleaned["lender_name"]
        debt.loan_type = cleaned["loan_type"]
        debt.original_principal = cleaned["original_principal"]
        debt.opening_outstanding_balance = cleaned["opening_outstanding_balance"]
        debt.annual_interest_rate = cleaned["annual_interest_rate"]
        debt.interest_method = cleaned["interest_method"]
        debt.tenure_months = cleaned["tenure_months"]
        debt.start_date = cleaned["start_date"]
        debt.due_date = cleaned["due_date"]
        debt.emi_amount = cleaned["emi_amount"] or ZERO
        debt.minimum_payment = cleaned["minimum_payment"] or ZERO
        debt.notes = cleaned["notes"]
        debt.updated_at = utcnow()
        debt.user_id = current_user.id
        try:
            if old_due_date != debt.due_date:
                stale = Reminder.query.filter_by(
                    user_id=current_user.id,
                    source_debt_id=debt.id,
                    status="pending",
                ).all()
                for reminder in stale:
                    if reminder.due_date != debt.due_date:
                        reminder.status = "dismissed"
                        reminder.is_read = True
            ensure_debt_reminder(debt)
            db.session.commit()
        except IntegrityError:
            db.session.rollback()
            flash("Could not update debt because of a duplicate reminder conflict.", "danger")
            return _render_debt_form(
                "Edit Debt",
                "Update debt terms and due date.",
                url_for("phase9.debt_edit", debt_id=debt.id),
                "Update Debt",
                request.form,
                {},
            )
        except SQLAlchemyError:
            db.session.rollback()
            flash("Could not update debt due to a database error.", "danger")
            return _render_debt_form(
                "Edit Debt",
                "Update debt terms and due date.",
                url_for("phase9.debt_edit", debt_id=debt.id),
                "Update Debt",
                request.form,
                {},
            )
        flash(f'Updated debt "{debt.lender_name}".', "success")
        return redirect(url_for("phase9.debt_detail", debt_id=debt.id))

    form_data = {
        "lender_name": debt.lender_name,
        "loan_type": debt.loan_type,
        "original_principal": f"{debt.original_principal:.2f}",
        "opening_outstanding_balance": f"{debt.opening_outstanding_balance:.2f}",
        "annual_interest_rate": f"{debt.annual_interest_rate:.3f}".rstrip("0").rstrip(".") or "0",
        "interest_method": debt.interest_method,
        "tenure_months": str(debt.tenure_months),
        "start_date": debt.start_date.isoformat(),
        "due_date": debt.due_date.isoformat(),
        "emi_amount": f"{debt.emi_amount:.2f}",
        "minimum_payment": f"{debt.minimum_payment:.2f}",
        "notes": debt.notes,
    }
    return _render_debt_form(
        "Edit Debt",
        "Update debt terms and due date.",
        url_for("phase9.debt_edit", debt_id=debt.id),
        "Update Debt",
        form_data,
    )


@bp.route("/debts/<int:debt_id>")
@login_required
def debt_detail(debt_id):
    debt = _get_owned(Debt, debt_id)
    if debt is None:
        flash("Debt not found.", "warning")
        return redirect(url_for("phase9.debts_page"))
    payments = (
        DebtPayment.query.filter_by(debt_id=debt.id, user_id=current_user.id)
        .order_by(DebtPayment.payment_date.desc(), DebtPayment.id.desc())
        .all()
    )
    metrics = debt_metrics(debt, payments)
    schedule_preview = None
    if (
        debt.interest_method != "revolving"
        and debt.loan_type != "Credit Card"
        and metrics["outstanding"] > 0
    ):
        try:
            schedule_preview = calculate_emi(
                metrics["outstanding"],
                debt.annual_interest_rate,
                max(metrics["remaining_installments"] or debt.tenure_months, 1),
                start_date=date.today(),
            )
        except ValueError:
            schedule_preview = None
    return render_template(
        "debt_detail.html",
        active_page="debts",
        debt=debt,
        payments=payments,
        metrics=metrics,
        schedule_preview=schedule_preview,
        payment_types=DEBT_PAYMENT_TYPES,
        today=date.today(),
    )


@bp.route("/debts/<int:debt_id>/payment", methods=["POST"])
@login_required
def debt_payment(debt_id):
    debt = _get_owned(Debt, debt_id)
    if debt is None:
        flash("Debt not found.", "warning")
        return redirect(url_for("phase9.debts_page"))
    if debt.status != "active":
        flash("Repayments can only be recorded against active debts.", "warning")
        return redirect(url_for("phase9.debt_detail", debt_id=debt.id))
    errors = {}
    amount, err = parse_money(request.form.get("amount", ""))
    if err:
        errors["amount"] = err
    payment_type = (request.form.get("payment_type", "emi") or "").strip().lower()
    if payment_type not in DEBT_PAYMENT_TYPES:
        errors["payment_type"] = "Please select a valid repayment type."
    payment_date, err = _parse_date_value(
        request.form.get("payment_date", ""), "Payment date"
    )
    if err:
        errors["payment_date"] = err
    notes, err = _validate_text(request.form.get("notes", ""), "Notes", 300, multiline=True)
    if err:
        errors["notes"] = err
    if errors:
        _flash_errors(errors)
        return redirect(url_for("phase9.debt_detail", debt_id=debt.id))

    existing_payments = DebtPayment.query.filter_by(
        debt_id=debt.id, user_id=current_user.id
    ).all()
    duplicate = next(
        (
            payment
            for payment in existing_payments
            if payment.payment_date == payment_date
            and payment.payment_type == payment_type
            and q2(payment.amount) == amount
        ),
        None,
    )
    if duplicate is not None:
        flash(
            "Duplicate payment submission detected: an identical payment already exists.",
            "warning",
        )
        return redirect(url_for("phase9.debt_detail", debt_id=debt.id))

    metrics = debt_metrics(debt, existing_payments)
    outstanding = metrics["outstanding"]
    try:
        principal_component, interest_component = calculate_payment_breakdown(
            debt, amount, payment_type, outstanding
        )
    except ValueError as exc:
        flash(str(exc), "danger")
        return redirect(url_for("phase9.debt_detail", debt_id=debt.id))

    payment = DebtPayment(
        user_id=current_user.id,
        debt_id=debt.id,
        amount=q2(principal_component + interest_component),
        principal_component=principal_component,
        interest_component=interest_component,
        payment_type=payment_type,
        payment_date=payment_date,
        notes=notes or "",
    )
    new_outstanding = q2(outstanding - principal_component)
    old_due_date = debt.due_date
    try:
        db.session.add(payment)
        db.session.flush()
        if new_outstanding <= 0:
            debt.status = "closed"
            for reminder in Reminder.query.filter_by(
                user_id=current_user.id, source_debt_id=debt.id, status="pending"
            ).all():
                reminder.status = "paid"
                reminder.is_read = True
                reminder.paid_at = utcnow()
        elif payment_type == "emi" and debt.interest_method != "revolving":
            debt.due_date = add_months(debt.due_date, 1)
            for reminder in Reminder.query.filter_by(
                user_id=current_user.id,
                source_debt_id=debt.id,
                status="pending",
            ).all():
                if reminder.due_date == old_due_date:
                    reminder.status = "paid"
                    reminder.is_read = True
                    reminder.paid_at = utcnow()
            ensure_debt_reminder(debt)
        debt.updated_at = utcnow()
        db.session.commit()
    except IntegrityError:
        db.session.rollback()
        flash(
            "Duplicate payment submission detected: an identical payment already exists.",
            "warning",
        )
        return redirect(url_for("phase9.debt_detail", debt_id=debt.id))
    except SQLAlchemyError:
        db.session.rollback()
        flash("Could not record repayment due to a database error.", "danger")
        return redirect(url_for("phase9.debt_detail", debt_id=debt.id))
    flash(
        f"Recorded {payment_type.replace('_', ' ')} payment of ₹{q2(amount):,.2f} "
        f"(principal ₹{principal_component:,.2f}, interest ₹{interest_component:,.2f}).",
        "success",
    )
    return redirect(url_for("phase9.debt_detail", debt_id=debt.id))


@bp.route("/debts/<int:debt_id>/close", methods=["POST"])
@login_required
def debt_close(debt_id):
    debt = _get_owned(Debt, debt_id)
    if debt is None:
        flash("Debt not found.", "warning")
        return redirect(url_for("phase9.debts_page"))
    payments = DebtPayment.query.filter_by(
        debt_id=debt.id, user_id=current_user.id
    ).all()
    metrics = debt_metrics(debt, payments)
    if metrics["outstanding"] > 0:
        flash(
            "Outstanding balance remains. Record the remaining repayment or a settlement before closing.",
            "warning",
        )
        return redirect(url_for("phase9.debt_detail", debt_id=debt.id))
    debt.status = "closed"
    debt.updated_at = utcnow()
    for reminder in Reminder.query.filter_by(
        user_id=current_user.id, source_debt_id=debt.id, status="pending"
    ).all():
        reminder.status = "dismissed"
        reminder.is_read = True
    try:
        db.session.commit()
    except SQLAlchemyError:
        db.session.rollback()
        flash("Could not close debt due to a database error.", "danger")
        return redirect(url_for("phase9.debt_detail", debt_id=debt.id))
    flash(f'Closed debt "{debt.lender_name}". Payment history is preserved.', "success")
    return redirect(url_for("phase9.debt_detail", debt_id=debt.id))


@bp.route("/debts/<int:debt_id>/archive", methods=["POST"])
@login_required
def debt_archive(debt_id):
    debt = _get_owned(Debt, debt_id)
    if debt is None:
        flash("Debt not found.", "warning")
        return redirect(url_for("phase9.debts_page"))
    debt.status = "archived"
    debt.updated_at = utcnow()
    for reminder in Reminder.query.filter_by(
        user_id=current_user.id, source_debt_id=debt.id, status="pending"
    ).all():
        reminder.status = "dismissed"
        reminder.is_read = True
    try:
        db.session.commit()
    except SQLAlchemyError:
        db.session.rollback()
        flash("Could not archive debt due to a database error.", "danger")
        return redirect(url_for("phase9.debt_detail", debt_id=debt.id))
    flash(f'Archived debt "{debt.lender_name}". Payment history is preserved.', "success")
    return redirect(url_for("phase9.debts_page"))


@bp.route("/debts/export")
@login_required
def debts_export():
    try:
        items, payments, _ = _debt_items(current_user.id)
    except SQLAlchemyError:
        db.session.rollback()
        flash("Could not export debts due to a database error.", "danger")
        return redirect(url_for("phase9.debts_page"))
    output = io.StringIO()
    writer = csv.writer(output)
    writer.writerow(["lender", "loan_type", "status", "original_principal", "outstanding", "interest_paid", "emi_amount", "minimum_payment", "due_date"])
    for item in items:
        debt = item["debt"]
        metrics = item["metrics"]
        writer.writerow(
            [
                _csv_safe(debt.lender_name),
                _csv_safe(debt.loan_type),
                _csv_safe(debt.status),
                f"{q2(debt.original_principal):.2f}",
                f"{metrics['outstanding']:.2f}",
                f"{metrics['interest_paid']:.2f}",
                f"{q2(debt.emi_amount):.2f}",
                f"{q2(debt.minimum_payment):.2f}",
                debt.due_date.isoformat(),
            ]
        )
    writer.writerow([])
    writer.writerow(["date", "lender", "type", "principal", "interest", "amount", "notes"])
    debt_map = {item["debt"].id: item["debt"] for item in items}
    for payment in payments:
        debt = debt_map.get(payment.debt_id)
        writer.writerow(
            [
                payment.payment_date.isoformat(),
                _csv_safe(debt.lender_name if debt else ""),
                _csv_safe(payment.payment_type),
                f"{q2(payment.principal_component):.2f}",
                f"{q2(payment.interest_component):.2f}",
                f"{q2(payment.amount):.2f}",
                _csv_safe(payment.notes),
            ]
        )
    return Response(
        output.getvalue(),
        mimetype="text/csv; charset=utf-8",
        headers={
            "Content-Disposition": f'attachment; filename="debt_report_{date.today().isoformat()}.csv"',
            "Cache-Control": "no-store",
        },
    )


# ---------------------------------------------------------------------------
# EMI calculator & repayment planner
# ---------------------------------------------------------------------------


@bp.route("/emi-calculator", methods=["GET", "POST"])
@login_required
def emi_calculator():
    source = request.form if request.method == "POST" else request.args
    has_input = any(
        source.get(key, "").strip()
        for key in ("principal", "annual_rate", "tenure_months", "start_date")
    )
    form_data = {
        "principal": (source.get("principal") or "").strip(),
        "annual_rate": (source.get("annual_rate") or "").strip(),
        "tenure_months": (source.get("tenure_months") or "").strip(),
        "start_date": (source.get("start_date") or "").strip(),
    }
    errors = {}
    result = None
    chart_payload = None
    if has_input:
        principal, err = parse_money(form_data["principal"])
        if err:
            errors["principal"] = err
        annual_rate, err = parse_rate(form_data["annual_rate"])
        if err:
            errors["annual_rate"] = err
        tenure_months, err = _parse_int_value(
            form_data["tenure_months"], "Tenure (months)", 1, 600
        )
        if err:
            errors["tenure_months"] = err
        start_date, err = _parse_date_value(
            form_data["start_date"], "Start date", required=False
        )
        if err:
            errors["start_date"] = err
        if not start_date:
            start_date = date.today()
        if not errors:
            try:
                result = calculate_emi(
                    principal, annual_rate, tenure_months, start_date=start_date
                )
                chart_payload = {
                    "labels": ["Principal", "Interest"],
                    "totals": [
                        float(result["principal"]),
                        float(result["total_interest"]),
                    ],
                }
            except ValueError as exc:
                errors["formula"] = str(exc)
        if errors:
            _flash_errors(errors)
        status_code = 400 if errors else 200
    else:
        status_code = 200
    return (
        render_template(
            "emi_calculator.html",
            active_page="emi_calculator",
            form_data=form_data,
            errors=errors,
            result=result,
            chart_payload=chart_payload or {"labels": [], "totals": []},
            has_result=result is not None,
        ),
        status_code,
    )


@bp.route("/repayment-planner")
@login_required
def repayment_planner():
    method = (request.args.get("method") or "avalanche").strip().lower()
    if method not in {"snowball", "avalanche"}:
        flash("Invalid repayment method ignored; showing Debt Avalanche.", "warning")
        method = "avalanche"
    extra_raw = (request.args.get("extra") or "").strip()
    errors = {}
    extra_budget = ZERO
    if extra_raw:
        extra_budget, err = parse_money(extra_raw, allow_zero=True)
        if err:
            errors["extra"] = err
            flash(err, "danger")
            extra_budget = ZERO
    try:
        all_debts = Debt.query.filter_by(user_id=current_user.id, status="active").all()
        payments = DebtPayment.query.filter_by(user_id=current_user.id).all()
    except SQLAlchemyError:
        db.session.rollback()
        flash("Could not load debts for the repayment planner.", "danger")
        all_debts = []
        payments = []
    by_debt = defaultdict(list)
    for payment in payments:
        by_debt[payment.debt_id].append(payment)
    planner_debts = []
    debt_rows = []
    for debt in all_debts:
        metrics = debt_metrics(debt, by_debt.get(debt.id, []))
        if metrics["outstanding"] <= 0:
            continue
        min_payment = (
            q2(debt.minimum_payment)
            if debt.interest_method == "revolving"
            else q2(debt.emi_amount)
        )
        if min_payment <= 0:
            min_payment = q2(debt.minimum_payment)
        planner_debts.append(
            {
                "id": debt.id,
                "name": f"{debt.lender_name} ({debt.loan_type})",
                "balance": metrics["outstanding"],
                "annual_rate": debt.annual_interest_rate,
                "min_payment": min_payment,
            }
        )
        debt_rows.append(
            {
                "debt": debt,
                "metrics": metrics,
                "minimum_payment": min_payment,
            }
        )
    plans = {}
    for plan_method in ("snowball", "avalanche"):
        plans[plan_method] = build_repayment_plan(
            planner_debts,
            extra_monthly=extra_budget,
            method=plan_method,
            today=date.today(),
        )
    selected_plan = plans[method]
    comparison = None
    if (
        not plans["snowball"]["insufficient"]
        and not plans["avalanche"]["insufficient"]
    ):
        snowball_interest = plans["snowball"]["total_interest"]
        avalanche_interest = plans["avalanche"]["total_interest"]
        comparison = {
            "interest_difference": q2(abs(snowball_interest - avalanche_interest)),
            "cheaper_method": (
                "avalanche"
                if avalanche_interest < snowball_interest
                else "snowball"
                if snowball_interest < avalanche_interest
                else "tie"
            ),
            "months_difference": abs(
                (plans["snowball"]["months"] or 0)
                - (plans["avalanche"]["months"] or 0)
            ),
        }
    return render_template(
        "repayment_planner.html",
        active_page="repayment_planner",
        method=method,
        extra_budget=extra_budget,
        extra_raw=extra_raw,
        errors=errors,
        plans=plans,
        selected_plan=selected_plan,
        comparison=comparison,
        debt_rows=debt_rows,
        has_debts=bool(planner_debts),
    )


# ---------------------------------------------------------------------------
# Reminders / calendar
# ---------------------------------------------------------------------------


def _calendar_redirect(reference_date=None):
    reference_date = reference_date or date.today()
    return redirect(
        url_for(
            "phase9.calendar_page",
            year=reference_date.year,
            month=reference_date.month,
        )
    )


def _validate_reminder_form(form_data, existing=None):
    errors = {}
    cleaned = {}
    title, err = _validate_text(form_data.get("title", ""), "Reminder title", 120, required=True)
    if err:
        errors["title"] = err
    cleaned["title"] = title
    reminder_type = (form_data.get("reminder_type", "custom") or "").strip().lower()
    if reminder_type not in REMINDER_TYPES:
        errors["reminder_type"] = "Please select a valid reminder type."
    cleaned["reminder_type"] = reminder_type
    due_date, err = _parse_date_value(form_data.get("due_date", ""), "Due date")
    if err:
        errors["due_date"] = err
    cleaned["due_date"] = due_date
    amount_raw = (form_data.get("amount", "") or "").strip()
    amount = None
    if amount_raw:
        amount, err = parse_money(amount_raw, allow_zero=True)
        if err:
            errors["amount"] = err
    cleaned["amount"] = amount
    notes, err = _validate_text(form_data.get("notes", ""), "Notes", 500, multiline=True)
    if err:
        errors["notes"] = err
    cleaned["notes"] = notes or ""
    is_recurring = form_data.get("is_recurring") in {"on", "true", "1", "yes"}
    cleaned["is_recurring"] = is_recurring
    frequency = (form_data.get("frequency", "none") or "none").strip().lower()
    if frequency not in REMINDER_FREQUENCIES:
        errors["frequency"] = "Please select a valid recurrence frequency."
    if is_recurring and frequency == "none":
        errors["frequency"] = "Choose weekly, monthly, quarterly, or yearly for recurring reminders."
    if not is_recurring:
        frequency = "none"
        cleaned["frequency"] = frequency
    else:
        cleaned["frequency"] = frequency
    recurrence_end_date, err = _parse_date_value(
        form_data.get("recurrence_end_date", ""), "Recurrence end date", required=False
    )
    if err:
        errors["recurrence_end_date"] = err
    if due_date and recurrence_end_date and recurrence_end_date < due_date:
        errors["recurrence_end_date"] = "Recurrence end date cannot be before the due date."
    cleaned["recurrence_end_date"] = recurrence_end_date
    if not errors and title and due_date:
        duplicate_query = Reminder.query.filter_by(
            user_id=current_user.id,
            reminder_type=reminder_type,
            title=title,
            due_date=due_date,
        )
        if existing is not None:
            duplicate_query = duplicate_query.filter(Reminder.id != existing.id)
        if duplicate_query.first() is not None:
            errors["duplicate"] = "A matching reminder already exists for that date."
    return cleaned, errors


def _render_reminder_form(form_title, form_subtitle, form_action, submit_label, form_data, errors=None):
    return (
        render_template(
            "reminder_form.html",
            active_page="calendar",
            form_title=form_title,
            form_subtitle=form_subtitle,
            form_action=form_action,
            submit_label=submit_label,
            form_data=form_data,
            errors=errors or {},
            reminder_types=REMINDER_TYPES,
            frequencies=REMINDER_FREQUENCIES,
        ),
        400 if errors else 200,
    )


@bp.route("/calendar")
@login_required
def calendar_page():
    today = date.today()
    try:
        year = int(request.args.get("year", today.year))
        month = int(request.args.get("month", today.month))
    except (TypeError, ValueError):
        year, month = today.year, today.month
    if not (1900 <= year <= 2100):
        year = today.year
    if not (1 <= month <= 12):
        month = today.month
    try:
        sync_due_reminders(current_user.id, today=today)
    except SQLAlchemyError:
        db.session.rollback()
        flash("Could not synchronize debt reminders right now.", "warning")

    cal = calendar.Calendar(firstweekday=0)
    weeks = cal.monthdatescalendar(year, month)
    month_start = date(year, month, 1)
    last_day = calendar.monthrange(year, month)[1]
    month_end = date(year, month, last_day)
    try:
        month_reminders = (
            Reminder.query.filter(
                Reminder.user_id == current_user.id,
                Reminder.due_date >= month_start,
                Reminder.due_date <= month_end,
            )
            .order_by(Reminder.due_date.asc(), Reminder.id.asc())
            .all()
        )
        overdue_reminders = (
            Reminder.query.filter(
                Reminder.user_id == current_user.id,
                Reminder.status == "pending",
                Reminder.due_date < today,
            )
            .order_by(Reminder.due_date.asc())
            .all()
        )
        upcoming_reminders = (
            Reminder.query.filter(
                Reminder.user_id == current_user.id,
                Reminder.status == "pending",
                Reminder.due_date >= today,
                Reminder.due_date <= today + timedelta(days=30),
            )
            .order_by(Reminder.due_date.asc(), Reminder.id.asc())
            .limit(20)
            .all()
        )
        recent_paid = (
            Reminder.query.filter_by(
                user_id=current_user.id, status="paid"
            )
            .order_by(Reminder.paid_at.desc(), Reminder.due_date.desc())
            .limit(10)
            .all()
        )
    except SQLAlchemyError:
        db.session.rollback()
        flash("Could not load reminders due to a database error.", "danger")
        month_reminders = overdue_reminders = upcoming_reminders = recent_paid = []

    def reminder_dict(reminder):
        return {
            "reminder": reminder,
            "interval_label": reminder_interval_label(reminder.due_date, today),
            "overdue": reminder.due_date < today and reminder.status == "pending",
            "due_today": reminder.due_date == today and reminder.status == "pending",
            "days_until": (reminder.due_date - today).days,
        }

    calendar_map = defaultdict(list)
    for reminder in month_reminders:
        calendar_map[reminder.due_date].append(reminder_dict(reminder))
    weeks_data = []
    for week in weeks:
        week_cells = []
        for day in week:
            week_cells.append(
                {
                    "date": day,
                    "in_month": day.month == month,
                    "is_today": day == today,
                    "reminders": calendar_map.get(day, []),
                }
            )
        weeks_data.append(week_cells)

    prev_year, prev_month = shift_month(year, month, -1)
    next_year, next_month = shift_month(year, month, 1)
    return render_template(
        "calendar.html",
        active_page="calendar",
        year=year,
        month=month,
        month_name=datetime(year, month, 1).strftime("%B %Y"),
        weeks_data=weeks_data,
        month_reminders=[reminder_dict(rem) for rem in month_reminders],
        overdue_reminders=[reminder_dict(rem) for rem in overdue_reminders],
        upcoming_reminders=[reminder_dict(rem) for rem in upcoming_reminders],
        recent_paid=[reminder_dict(rem) for rem in recent_paid],
        prev_year=prev_year,
        prev_month=prev_month,
        next_year=next_year,
        next_month=next_month,
        today=today,
    )


@bp.route("/reminders/add", methods=["GET", "POST"])
@login_required
def reminder_add():
    if request.method == "POST":
        cleaned, errors = _validate_reminder_form(request.form)
        if errors:
            _flash_errors(errors)
            return _render_reminder_form(
                "Add Reminder",
                "Create an in-app payment or bill reminder.",
                url_for("phase9.reminder_add"),
                "Save Reminder",
                request.form,
                errors,
            )
        reminder = Reminder(
            user_id=current_user.id,
            title=cleaned["title"],
            reminder_type=cleaned["reminder_type"],
            due_date=cleaned["due_date"],
            amount=cleaned["amount"],
            notes=cleaned["notes"],
            status="pending",
            is_recurring=cleaned["is_recurring"],
            frequency=cleaned["frequency"],
            recurrence_end_date=cleaned["recurrence_end_date"],
            is_read=False,
        )
        try:
            db.session.add(reminder)
            db.session.commit()
        except IntegrityError:
            db.session.rollback()
            flash("A matching reminder already exists for that date.", "warning")
            return _render_reminder_form(
                "Add Reminder",
                "Create an in-app payment or bill reminder.",
                url_for("phase9.reminder_add"),
                "Save Reminder",
                request.form,
                {"duplicate": "A matching reminder already exists for that date."},
            )
        except SQLAlchemyError:
            db.session.rollback()
            flash("Could not save reminder due to a database error.", "danger")
            return _render_reminder_form(
                "Add Reminder",
                "Create an in-app payment or bill reminder.",
                url_for("phase9.reminder_add"),
                "Save Reminder",
                request.form,
                {},
            )
        flash(f'Added reminder "{reminder.title}".', "success")
        return _calendar_redirect(cleaned["due_date"])

    form_data = {
        "due_date": date.today().isoformat(),
        "reminder_type": "custom",
        "frequency": "none",
    }
    return _render_reminder_form(
        "Add Reminder",
        "Create an in-app payment or bill reminder.",
        url_for("phase9.reminder_add"),
        "Save Reminder",
        form_data,
    )


@bp.route("/reminders/<int:reminder_id>/edit", methods=["GET", "POST"])
@login_required
def reminder_edit(reminder_id):
    reminder = _get_owned(Reminder, reminder_id)
    if reminder is None:
        flash("Reminder not found.", "warning")
        return _calendar_redirect()
    if request.method == "POST":
        cleaned, errors = _validate_reminder_form(request.form, existing=reminder)
        if errors:
            _flash_errors(errors)
            return _render_reminder_form(
                "Edit Reminder",
                "Update reminder details.",
                url_for("phase9.reminder_edit", reminder_id=reminder.id),
                "Update Reminder",
                request.form,
                errors,
            )
        reminder.title = cleaned["title"]
        reminder.reminder_type = cleaned["reminder_type"]
        reminder.due_date = cleaned["due_date"]
        reminder.amount = cleaned["amount"]
        reminder.notes = cleaned["notes"]
        reminder.is_recurring = cleaned["is_recurring"]
        reminder.frequency = cleaned["frequency"]
        reminder.recurrence_end_date = cleaned["recurrence_end_date"]
        reminder.updated_at = utcnow()
        reminder.user_id = current_user.id
        try:
            db.session.commit()
        except IntegrityError:
            db.session.rollback()
            flash("A matching reminder already exists for that date.", "warning")
            return _render_reminder_form(
                "Edit Reminder",
                "Update reminder details.",
                url_for("phase9.reminder_edit", reminder_id=reminder.id),
                "Update Reminder",
                request.form,
                {"duplicate": "A matching reminder already exists for that date."},
            )
        except SQLAlchemyError:
            db.session.rollback()
            flash("Could not update reminder due to a database error.", "danger")
            return _render_reminder_form(
                "Edit Reminder",
                "Update reminder details.",
                url_for("phase9.reminder_edit", reminder_id=reminder.id),
                "Update Reminder",
                request.form,
                {},
            )
        flash(f'Updated reminder "{reminder.title}".', "success")
        return _calendar_redirect(cleaned["due_date"])

    form_data = {
        "title": reminder.title,
        "reminder_type": reminder.reminder_type,
        "due_date": reminder.due_date.isoformat(),
        "amount": f"{reminder.amount:.2f}" if reminder.amount is not None else "",
        "notes": reminder.notes,
        "is_recurring": "on" if reminder.is_recurring else "",
        "frequency": reminder.frequency or "none",
        "recurrence_end_date": (
            reminder.recurrence_end_date.isoformat()
            if reminder.recurrence_end_date
            else ""
        ),
    }
    return _render_reminder_form(
        "Edit Reminder",
        "Update reminder details.",
        url_for("phase9.reminder_edit", reminder_id=reminder.id),
        "Update Reminder",
        form_data,
    )


@bp.route("/reminders/<int:reminder_id>/read", methods=["POST"])
@login_required
def reminder_read(reminder_id):
    reminder = _get_owned(Reminder, reminder_id)
    if reminder is None:
        flash("Reminder not found.", "warning")
        return _calendar_redirect()
    reminder.is_read = True
    reminder.updated_at = utcnow()
    try:
        db.session.commit()
        flash(f'Marked "{reminder.title}" as read.', "success")
    except SQLAlchemyError:
        db.session.rollback()
        flash("Could not update reminder due to a database error.", "danger")
    return _calendar_redirect(reminder.due_date)


@bp.route("/reminders/<int:reminder_id>/paid", methods=["POST"])
@login_required
def reminder_paid(reminder_id):
    reminder = _get_owned(Reminder, reminder_id)
    if reminder is None:
        flash("Reminder not found.", "warning")
        return _calendar_redirect()
    try:
        if reminder.status != "paid":
            reminder.status = "paid"
            reminder.paid_at = utcnow()
            reminder.is_read = True
            reminder.snooze_until = None
            spawn_next_recurring_reminder(reminder)
            reminder.updated_at = utcnow()
            db.session.commit()
            flash(f'Marked "{reminder.title}" as paid.', "success")
        else:
            flash("That reminder is already marked paid.", "info")
    except IntegrityError:
        db.session.rollback()
        flash("Could not mark reminder paid because of a duplicate conflict.", "warning")
    except SQLAlchemyError:
        db.session.rollback()
        flash("Could not update reminder due to a database error.", "danger")
    return _calendar_redirect(reminder.due_date)


@bp.route("/reminders/<int:reminder_id>/snooze", methods=["POST"])
@login_required
def reminder_snooze(reminder_id):
    reminder = _get_owned(Reminder, reminder_id)
    if reminder is None:
        flash("Reminder not found.", "warning")
        return _calendar_redirect()
    days, err = _parse_int_value(request.form.get("days", "1"), "Snooze days", 1, 30)
    if err:
        flash(err, "danger")
        return _calendar_redirect(reminder.due_date)
    reminder.snooze_until = date.today() + timedelta(days=days)
    reminder.is_read = False
    reminder.updated_at = utcnow()
    try:
        db.session.commit()
        flash(f'Snoozed "{reminder.title}" for {days} day(s).', "success")
    except SQLAlchemyError:
        db.session.rollback()
        flash("Could not snooze reminder due to a database error.", "danger")
    return _calendar_redirect(reminder.due_date)


@bp.route("/reminders/<int:reminder_id>/delete", methods=["POST"])
@login_required
def reminder_delete(reminder_id):
    reminder = _get_owned(Reminder, reminder_id)
    if reminder is None:
        flash("Reminder not found or already deleted.", "warning")
        return _calendar_redirect()
    title = reminder.title
    due_date = reminder.due_date
    try:
        db.session.delete(reminder)
        db.session.commit()
        flash(f'Deleted reminder "{title}".', "success")
    except SQLAlchemyError:
        db.session.rollback()
        flash("Could not delete reminder due to a database error.", "danger")
    return _calendar_redirect(due_date)


# ---------------------------------------------------------------------------
# Analytics & Reports
# ---------------------------------------------------------------------------


@bp.route("/analytics")
@login_required
def analytics_page():
    filters, warnings = parse_analytics_filters(request.args, today=date.today())
    for warning in warnings:
        flash(warning, "warning")
    try:
        analytics_data = build_analytics_data(current_user.id, filters, today=date.today())
    except SQLAlchemyError:
        db.session.rollback()
        flash("Could not load analytics due to a database error.", "danger")
        analytics_data = {
            "filters": filters,
            "summary": {
                "period_start": date.today(),
                "period_end": date.today(),
                "total_income": ZERO,
                "expected_income": ZERO,
                "recorded_expenses": ZERO,
                "debt_interest_paid": ZERO,
                "total_expenses_effective": ZERO,
                "total_debt_principal_paid": ZERO,
                "total_savings_contributions": ZERO,
                "total_savings_withdrawals": ZERO,
                "net_savings": ZERO,
                "total_outstanding_debt": ZERO,
                "net_cash_flow": ZERO,
                "month_count": 0,
                "transaction_count": 0,
                "savings_rate": None,
            },
            "chart_payload": {
                "income_vs_expenses": {"labels": [], "income": [], "expenses": []},
                "monthly_savings": {"labels": [], "contributions": [], "withdrawals": [], "net": []},
                "debt_reduction": {"labels": [], "balances": []},
                "income_category": {"labels": [], "totals": []},
                "expense_category": {"labels": [], "totals": []},
                "emi_split": {"labels": ["Principal", "Interest"], "totals": [0, 0]},
                "goal_progress": {"labels": [], "saved": [], "target": [], "percent": []},
                "monthly_cash_flow": {"labels": [], "income": [], "expenses": [], "net": []},
                "debt_distribution": {"labels": [], "totals": []},
                "yearly_summary": {"labels": [], "income": [], "expenses": [], "savings": [], "net": []},
            },
            "yearly_rows": [],
        }
    period_options = [
        ("current_month", "Current Month"),
        ("previous_month", "Previous Month"),
        ("last_3_months", "Last 3 Months"),
        ("last_6_months", "Last 6 Months"),
        ("last_12_months", "Last 12 Months"),
        ("current_fy", "Current Financial Year (Apr–Mar)"),
        ("custom", "Custom Date Range"),
    ]
    analytics_data["filters"] = filters
    return render_template(
        "analytics.html",
        active_page="analytics",
        period_options=period_options,
        **analytics_data,
    )


@bp.route("/reports/download")
@login_required
def report_download():
    report_type = (request.args.get("report_type") or "").strip().lower()
    report_format = (request.args.get("format") or "csv").strip().lower()
    if report_type not in REPORT_TYPES:
        flash("Invalid report type selected.", "warning")
        return redirect(url_for("reports_page"))
    if report_format not in SUPPORTED_FORMATS:
        flash("Invalid report format selected.", "warning")
        return redirect(url_for("reports_page"))
    filters, warnings = parse_phase9_filters(request.args)
    for warning in warnings:
        flash(warning, "warning")
    if warnings:
        return redirect(url_for("reports_page"))
    try:
        report_data = build_report_data(
            report_type,
            filters,
            current_user.id,
            current_user.full_name,
            today=date.today(),
        )
        if report_format == "pdf":
            content = build_report_pdf(report_data)
            mimetype = "application/pdf"
            extension = "pdf"
        elif report_format == "xlsx":
            content = build_report_xlsx(report_data)
            mimetype = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
            extension = "xlsx"
        else:
            csv_text = build_report_csv(report_data)
            content = csv_text.encode("utf-8") if isinstance(csv_text, str) else csv_text
            mimetype = "text/csv; charset=utf-8"
            extension = "csv"
    except (SQLAlchemyError, ValueError):
        db.session.rollback()
        flash("Could not generate the report due to a database error.", "danger")
        return redirect(url_for("reports_page"))
    filename = f"{report_type}_report_{date.today().isoformat()}.{extension}"
    return Response(
        content,
        mimetype=mimetype,
        headers={
            "Content-Disposition": f'attachment; filename="{filename}"',
            "X-Content-Type-Options": "nosniff",
            "Cache-Control": "no-store",
        },
    )
