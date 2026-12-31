"""User-scoped Phase 9 portfolio services and dashboard/analytics aggregates."""

from collections import defaultdict
from datetime import date, datetime, timedelta
from decimal import Decimal

from flask import g
from sqlalchemy import case, func
from sqlalchemy.exc import IntegrityError, SQLAlchemyError

from app.utils.database import db
from app.models import (
    CATEGORIES,
    INCOME_CATEGORIES,
    Debt,
    DebtPayment,
    Expense,
    Income,
    Reminder,
    SavingsGoal,
    SavingsTransaction,
)
from app.services.planning import (
    ZERO,
    add_months,
    calculate_emi,
    debt_metrics,
    financial_year_for,
    iter_recurring_dates,
    next_reminder_date,
    q2,
    reminder_interval_label,
    savings_goal_metrics,
    shift_month,
)

REMINDER_WINDOW_DAYS = 7


def current_month_bounds(today=None):
    today = today or date.today()
    first = date(today.year, today.month, 1)
    next_year, next_month = shift_month(today.year, today.month, 1)
    return first, date(next_year, next_month, 1) - timedelta(days=1)


def _empty_notifications():
    return {
        "unread_count": 0,
        "upcoming_count": 0,
        "upcoming_total": ZERO,
        "items": [],
        "today": date.today(),
    }


def _serialize_reminder(reminder, today):
    return {
        "id": reminder.id,
        "title": reminder.title,
        "reminder_type": reminder.reminder_type,
        "due_date": reminder.due_date,
        "amount": reminder.amount,
        "status": reminder.status,
        "is_read": reminder.is_read,
        "snooze_until": reminder.snooze_until,
        "interval_label": reminder_interval_label(reminder.due_date, today),
        "overdue": reminder.due_date < today,
        "due_today": reminder.due_date == today,
        "days_until": (reminder.due_date - today).days,
        "source_debt_id": reminder.source_debt_id,
    }


def get_notification_summary(user_id=None, today=None, use_cache=True):
    """Return unread/upcoming reminder summary, cached per request in flask.g."""
    today = today or date.today()
    if use_cache and hasattr(g, "notification_summary"):
        cached = getattr(g, "notification_summary", None)
        if cached is not None and cached.get("today") == today:
            return cached
    if user_id is None:
        try:
            from flask_login import current_user

            if not current_user.is_authenticated:
                return _empty_notifications()
            user_id = current_user.id
        except Exception:
            return _empty_notifications()

    try:
        pending = (
            Reminder.query.filter_by(user_id=user_id, status="pending")
            .order_by(Reminder.due_date.asc(), Reminder.id.asc())
            .all()
        )
    except SQLAlchemyError:
        db.session.rollback()
        summary = _empty_notifications()
        summary["today"] = today
        if use_cache:
            g.notification_summary = summary
        return summary

    window_end = today + timedelta(days=REMINDER_WINDOW_DAYS)
    actionable = []
    for reminder in pending:
        if reminder.snooze_until and reminder.snooze_until > today:
            continue
        if reminder.due_date <= window_end:
            actionable.append(reminder)

    items = [_serialize_reminder(rem, today) for rem in actionable]
    summary = {
        "unread_count": sum(1 for rem in actionable if not rem.is_read),
        "upcoming_count": len(actionable),
        "upcoming_total": q2(
            sum((q2(rem.amount) for rem in actionable if rem.amount), ZERO)
        ),
        "items": items,
        "today": today,
    }
    if use_cache:
        g.notification_summary = summary
    return summary


def ensure_debt_reminder(debt, today=None):
    """Create the pending reminder for a debt's current due date if missing."""
    if debt is None or debt.status != "active" or debt.due_date is None:
        return None
    is_revolving = debt.interest_method == "revolving" or debt.loan_type == "Credit Card"
    reminder_type = "credit_card" if is_revolving else "emi"
    title = f"{debt.lender_name} {'Credit Card Bill' if is_revolving else 'EMI'}"
    existing = Reminder.query.filter_by(
        user_id=debt.user_id,
        reminder_type=reminder_type,
        title=title,
        due_date=debt.due_date,
    ).first()
    if existing is not None:
        return existing
    reminder = Reminder(
        user_id=debt.user_id,
        title=title,
        reminder_type=reminder_type,
        due_date=debt.due_date,
        amount=debt.minimum_payment if is_revolving else debt.emi_amount,
        notes="Auto-generated from your debt schedule.",
        status="pending",
        is_recurring=False,
        frequency="none",
        is_read=False,
        source_debt_id=debt.id,
    )
    db.session.add(reminder)
    return reminder


def sync_due_reminders(user_id, today=None):
    """Generate missing reminders for active debts and recurring schedules.

    Idempotent: the unique reminder constraint plus explicit pre-checks keep
    repeat runs from duplicating reminders. Returns count of new reminders.
    """
    today = today or date.today()
    created = 0
    try:
        debts = Debt.query.filter_by(user_id=user_id, status="active").all()
        payments = DebtPayment.query.filter_by(user_id=user_id).all()
        principal_by_debt = defaultdict(lambda: ZERO)
        for payment in payments:
            principal_by_debt[payment.debt_id] += q2(payment.principal_component)
        existing = {
            (row.reminder_type, row.title, row.due_date)
            for row in Reminder.query.filter_by(user_id=user_id)
            .with_entities(Reminder.reminder_type, Reminder.title, Reminder.due_date)
            .all()
        }
        for debt in debts:
            if debt.due_date is None:
                continue
            outstanding = q2(
                max(q2(debt.opening_outstanding_balance) - principal_by_debt[debt.id], ZERO)
            )
            if outstanding <= 0:
                continue
            is_revolving = (
                debt.interest_method == "revolving" or debt.loan_type == "Credit Card"
            )
            reminder_type = "credit_card" if is_revolving else "emi"
            title = f"{debt.lender_name} {'Credit Card Bill' if is_revolving else 'EMI'}"
            key = (reminder_type, title, debt.due_date)
            if key in existing:
                continue
            db.session.add(
                Reminder(
                    user_id=user_id,
                    title=title,
                    reminder_type=reminder_type,
                    due_date=debt.due_date,
                    amount=debt.minimum_payment if is_revolving else debt.emi_amount,
                    notes="Auto-generated from your debt schedule.",
                    status="pending",
                    is_recurring=False,
                    frequency="none",
                    is_read=False,
                    source_debt_id=debt.id,
                )
            )
            existing.add(key)
            created += 1
        if created:
            db.session.commit()
    except IntegrityError:
        db.session.rollback()
    except SQLAlchemyError:
        db.session.rollback()
        raise
    return created


def spawn_next_recurring_reminder(reminder):
    """Create the next occurrence of a paid recurring reminder if needed."""
    if not reminder.is_recurring or reminder.frequency in (None, "", "none"):
        return None
    next_due = next_reminder_date(reminder.due_date, reminder.frequency)
    if next_due is None:
        return None
    if reminder.recurrence_end_date and next_due > reminder.recurrence_end_date:
        return None
    existing = Reminder.query.filter_by(
        user_id=reminder.user_id,
        reminder_type=reminder.reminder_type,
        title=reminder.title,
        due_date=next_due,
    ).first()
    if existing is not None:
        return existing
    next_reminder = Reminder(
        user_id=reminder.user_id,
        title=reminder.title,
        reminder_type=reminder.reminder_type,
        due_date=next_due,
        amount=reminder.amount,
        notes=reminder.notes,
        status="pending",
        is_recurring=True,
        frequency=reminder.frequency,
        recurrence_end_date=reminder.recurrence_end_date,
        is_read=False,
        source_debt_id=reminder.source_debt_id,
    )
    db.session.add(next_reminder)
    return next_reminder


def summary_period_expenses(user_id, month_start, month_end):
    return (
        db.session.query(func.coalesce(func.sum(Expense.amount), 0))
        .filter(
            Expense.user_id == user_id,
            Expense.date >= month_start,
            Expense.date <= month_end,
        )
        .scalar()
    )


def build_phase9_dashboard(user_id, today=None, recorded_month_expenses=None):
    """Compute Phase 9 dashboard metrics using a small fixed number of queries."""
    today = today or date.today()
    month_start, month_end = current_month_bounds(today)

    income_rows = (
        db.session.query(
            Income.income_status,
            func.coalesce(func.sum(Income.amount), 0),
        )
        .filter(
            Income.user_id == user_id,
            Income.income_date >= month_start,
            Income.income_date <= month_end,
        )
        .group_by(Income.income_status)
        .all()
    )
    income_by_status = {status: q2(total) for status, total in income_rows}
    monthly_income = income_by_status.get("received", ZERO)
    expected_income = income_by_status.get("expected", ZERO)

    # Combined query: monthly savings cash flow + cumulative non-archived goal progress
    # (preserves strict dashboard query budget <= 12).
    goal_agg_rows = (
        db.session.query(
            SavingsGoal.id,
            SavingsGoal.target_amount,
            SavingsGoal.status,
            func.coalesce(
                func.sum(
                    case(
                        (SavingsTransaction.transaction_type == "contribution", SavingsTransaction.amount),
                        (SavingsTransaction.transaction_type == "withdrawal", -SavingsTransaction.amount),
                        else_=0,
                    )
                ),
                0,
            ),
            func.coalesce(
                func.sum(
                    case(
                        (
                            (SavingsTransaction.transaction_type == "contribution")
                            & (SavingsTransaction.transaction_date >= month_start)
                            & (SavingsTransaction.transaction_date <= month_end),
                            SavingsTransaction.amount,
                        ),
                        else_=0,
                    )
                ),
                0,
            ),
            func.coalesce(
                func.sum(
                    case(
                        (
                            (SavingsTransaction.transaction_type == "withdrawal")
                            & (SavingsTransaction.transaction_date >= month_start)
                            & (SavingsTransaction.transaction_date <= month_end),
                            SavingsTransaction.amount,
                        ),
                        else_=0,
                    )
                ),
                0,
            ),
        )
        .outerjoin(
            SavingsTransaction,
            (SavingsTransaction.goal_id == SavingsGoal.id)
            & (SavingsTransaction.user_id == user_id),
        )
        .filter(SavingsGoal.user_id == user_id)
        .group_by(SavingsGoal.id, SavingsGoal.target_amount, SavingsGoal.status)
        .all()
    )
    monthly_savings_contributions = ZERO
    monthly_savings_withdrawals = ZERO
    savings_goals_total_target = ZERO
    savings_goals_total_saved = ZERO
    savings_goals_count = 0
    active_savings_goals_count = 0
    completed_savings_goals_count = 0
    for _gid, raw_target, g_status, raw_saved, raw_m_contrib, raw_m_withdraw in goal_agg_rows:
        monthly_savings_contributions += q2(raw_m_contrib)
        monthly_savings_withdrawals += q2(raw_m_withdraw)
        if g_status == "archived":
            continue
        savings_goals_count += 1
        target = q2(raw_target)
        saved = q2(max(q2(raw_saved), ZERO))
        savings_goals_total_target += target
        savings_goals_total_saved += min(saved, target) if target > 0 else saved
        if g_status == "completed" or (target > 0 and saved >= target):
            completed_savings_goals_count += 1
        else:
            active_savings_goals_count += 1
    monthly_savings_contributions = q2(monthly_savings_contributions)
    monthly_savings_withdrawals = q2(monthly_savings_withdrawals)
    net_savings = q2(monthly_savings_contributions - monthly_savings_withdrawals)
    savings_goals_progress_pct = None
    if savings_goals_total_target > 0:
        savings_goals_progress_pct = float(
            min(
                ((savings_goals_total_saved / savings_goals_total_target) * Decimal("100"))
                .quantize(Decimal("0.1")),
                Decimal("100.0"),
            )
        )

    debts = Debt.query.filter_by(user_id=user_id).all()
    payment_rows = (
        db.session.query(
            DebtPayment.debt_id,
            func.coalesce(func.sum(DebtPayment.principal_component), 0),
            func.coalesce(
                func.sum(
                    case(
                        (
                            (DebtPayment.payment_date >= month_start)
                            & (DebtPayment.payment_date <= month_end),
                            DebtPayment.principal_component,
                        ),
                        else_=0,
                    )
                ),
                0,
            ),
            func.coalesce(
                func.sum(
                    case(
                        (
                            (DebtPayment.payment_date >= month_start)
                            & (DebtPayment.payment_date <= month_end),
                            DebtPayment.interest_component,
                        ),
                        else_=0,
                    )
                ),
                0,
            ),
            func.coalesce(
                func.sum(
                    case(
                        (
                            (DebtPayment.payment_date >= month_start)
                            & (DebtPayment.payment_date <= month_end),
                            DebtPayment.amount,
                        ),
                        else_=0,
                    )
                ),
                0,
            ),
            func.coalesce(
                func.sum(
                    case((DebtPayment.payment_type == "emi", 1), else_=0)
                ),
                0,
            ),
        )
        .filter(DebtPayment.user_id == user_id)
        .group_by(DebtPayment.debt_id)
        .all()
    )
    payment_map = {
        debt_id: {
            "principal_total": q2(principal_total),
            "principal_month": q2(principal_month),
            "interest_month": q2(interest_month),
            "paid_month": q2(paid_month),
            "emi_count": int(emi_count or 0),
        }
        for (
            debt_id,
            principal_total,
            principal_month,
            interest_month,
            paid_month,
            emi_count,
        ) in payment_rows
    }

    total_outstanding_debt = ZERO
    monthly_emi_obligations = ZERO
    monthly_debt_obligations = ZERO
    overdue_debts = 0
    active_debts = 0
    monthly_principal_paid = ZERO
    monthly_interest_paid = ZERO
    monthly_debt_paid = ZERO
    # Actual repayments in the month count even if the debt is now closed or
    # archived; current status only affects outstanding/obligation metrics.
    for info in payment_map.values():
        monthly_principal_paid += info["principal_month"]
        monthly_interest_paid += info["interest_month"]
        monthly_debt_paid += info["paid_month"]
    for debt in debts:
        if debt.status != "active":
            continue
        active_debts += 1
        info = payment_map.get(
            debt.id,
            {
                "principal_total": ZERO,
                "principal_month": ZERO,
                "interest_month": ZERO,
                "paid_month": ZERO,
                "emi_count": 0,
            },
        )
        outstanding = q2(
            max(q2(debt.opening_outstanding_balance) - info["principal_total"], ZERO)
        )
        total_outstanding_debt += outstanding
        if outstanding > 0:
            if debt.interest_method == "revolving":
                monthly_debt_obligations += q2(debt.minimum_payment)
            else:
                monthly_emi_obligations += q2(debt.emi_amount)
                monthly_debt_obligations += q2(debt.emi_amount)
            if debt.due_date and debt.due_date < today:
                overdue_debts += 1

    total_outstanding_debt = q2(total_outstanding_debt)
    monthly_emi_obligations = q2(monthly_emi_obligations)
    monthly_debt_obligations = q2(monthly_debt_obligations)

    # Recorded expenses (Phase 8) are passed by the dashboard to avoid an extra
    # query; interest is treated as an expense while principal repayment is not.
    if recorded_month_expenses is None:
        recorded_month_expenses = q2(summary_period_expenses(user_id, month_start, month_end))
    else:
        recorded_month_expenses = q2(recorded_month_expenses)

    total_monthly_expenses = q2(recorded_month_expenses + monthly_interest_paid)
    available_cash_flow = q2(
        monthly_income
        - total_monthly_expenses
        - monthly_principal_paid
        - net_savings
    )
    savings_rate = None
    debt_to_income_ratio = None
    if monthly_income > 0:
        savings_rate = float(
            ((monthly_income - total_monthly_expenses) / monthly_income * 100)
            .quantize(Decimal("0.1"))
        )
        debt_to_income_ratio = float(
            (monthly_debt_obligations / monthly_income * 100).quantize(
                Decimal("0.1")
            )
        )

    notifications = get_notification_summary(user_id=user_id, today=today)
    upcoming_items = notifications["items"]
    upcoming_payments_count = notifications["upcoming_count"]
    upcoming_payments_total = notifications["upcoming_total"]

    return {
        "monthly_income": monthly_income,
        "expected_income": expected_income,
        "recorded_month_expenses": recorded_month_expenses,
        "monthly_interest_paid": q2(monthly_interest_paid),
        "monthly_principal_paid": q2(monthly_principal_paid),
        "total_monthly_expenses": total_monthly_expenses,
        "monthly_savings_contributions": monthly_savings_contributions,
        "monthly_savings_withdrawals": monthly_savings_withdrawals,
        "net_savings": net_savings,
        "savings_goals_count": savings_goals_count,
        "active_savings_goals_count": active_savings_goals_count,
        "completed_savings_goals_count": completed_savings_goals_count,
        "savings_goals_total_target": q2(savings_goals_total_target),
        "savings_goals_total_saved": q2(savings_goals_total_saved),
        "savings_goals_progress_pct": savings_goals_progress_pct,
        "total_outstanding_debt": total_outstanding_debt,
        "monthly_emi_obligations": monthly_emi_obligations,
        "monthly_debt_obligations": monthly_debt_obligations,
        "available_cash_flow": available_cash_flow,
        "savings_rate": savings_rate,
        "debt_to_income_ratio": debt_to_income_ratio,
        "upcoming_payments_count": upcoming_payments_count,
        "upcoming_payments_total": upcoming_payments_total,
        "upcoming_payments": upcoming_items[:5],
        "active_debts": active_debts,
        "overdue_debts": overdue_debts,
        "monthly_debt_paid": q2(monthly_debt_paid),
    }


def _month_key_list(start_date, end_date, max_months=60):
    keys = []
    year, month = start_date.year, start_date.month
    end_key = (end_date.year, end_date.month)
    while (year, month) <= end_key and len(keys) < max_months:
        keys.append((year, month))
        year, month = shift_month(year, month, 1)
    return keys


def _month_bounds_from_key(year, month):
    next_year, next_month = shift_month(year, month, 1)
    return date(year, month, 1), date(next_year, next_month, 1) - timedelta(days=1)


def normalize_analytics_range(filters, today=None):
    """Normalize preset/custom analytics filters into a concrete date range."""
    today = today or date.today()
    start = filters.get("start_date")
    end = filters.get("end_date")
    if start is None and end is None:
        start_year, start_month = shift_month(today.year, today.month, -11)
        start = date(start_year, start_month, 1)
        end = today
    elif start is None:
        start = date(end.year, end.month, 1)
    elif end is None:
        end = today if start <= today else start
    if start > end:
        start = date(end.year, end.month, 1)
    if start.year < 1900 or end.year > 2100:
        start = date(today.year, 1, 1)
        end = today
    return start, end


def build_analytics_data(user_id, filters, today=None):
    """Build all Phase 9 analytics chart series and summary tables."""
    today = today or date.today()
    start_date, end_date = normalize_analytics_range(filters, today)

    month_keys = _month_key_list(start_date, end_date)
    month_labels = [datetime(y, m, 1).strftime("%b %Y") for y, m in month_keys]
    month_lookup = {key: index for index, key in enumerate(month_keys)}
    month_ranges = {key: _month_bounds_from_key(*key) for key in month_keys}

    incomes = (
        Income.query.filter(
            Income.user_id == user_id,
            Income.income_date >= start_date,
            Income.income_date <= end_date,
        )
        .order_by(Income.income_date.asc(), Income.id.asc())
        .all()
    )
    expenses = (
        Expense.query.filter(
            Expense.user_id == user_id,
            Expense.date >= start_date,
            Expense.date <= end_date,
        )
        .order_by(Expense.date.asc(), Expense.id.asc())
        .all()
    )
    savings_transactions = (
        SavingsTransaction.query.filter_by(user_id=user_id)
        .order_by(SavingsTransaction.transaction_date.asc())
        .all()
    )
    savings_goals = (
        SavingsGoal.query.filter_by(user_id=user_id)
        .order_by(SavingsGoal.created_at.asc(), SavingsGoal.id.asc())
        .all()
    )
    debts = Debt.query.filter_by(user_id=user_id).order_by(Debt.id.asc()).all()
    debt_payments = (
        DebtPayment.query.filter_by(user_id=user_id)
        .order_by(DebtPayment.payment_date.asc(), DebtPayment.id.asc())
        .all()
    )

    monthly_income = {key: ZERO for key in month_keys}
    monthly_income_expected = {key: ZERO for key in month_keys}
    monthly_expenses = {key: ZERO for key in month_keys}
    monthly_interest = {key: ZERO for key in month_keys}
    monthly_principal = {key: ZERO for key in month_keys}
    monthly_savings_contrib = {key: ZERO for key in month_keys}
    monthly_savings_withdraw = {key: ZERO for key in month_keys}

    income_category = defaultdict(lambda: ZERO)
    expense_category = defaultdict(lambda: ZERO)
    total_income = ZERO
    total_expected_income = ZERO
    total_expenses = ZERO
    for income in incomes:
        amount = q2(income.amount)
        key = (income.income_date.year, income.income_date.month)
        if income.income_status == "expected":
            total_expected_income += amount
            if key in monthly_income_expected:
                monthly_income_expected[key] += amount
            continue
        total_income += amount
        income_category[income.category] += amount
        if key in monthly_income:
            monthly_income[key] += amount

    for expense in expenses:
        amount = q2(expense.amount)
        total_expenses += amount
        expense_category[expense.category] += amount
        key = (expense.date.year, expense.date.month)
        if key in monthly_expenses:
            monthly_expenses[key] += amount

    for tx in savings_transactions:
        key = (tx.transaction_date.year, tx.transaction_date.month)
        amount = q2(tx.amount)
        if key not in monthly_savings_contrib:
            continue
        if tx.transaction_type == "withdrawal":
            monthly_savings_withdraw[key] += amount
        else:
            monthly_savings_contrib[key] += amount

    emi_principal_total = ZERO
    emi_interest_total = ZERO
    for payment in debt_payments:
        key = (payment.payment_date.year, payment.payment_date.month)
        if key not in month_lookup:
            continue
        principal = q2(payment.principal_component)
        interest = q2(payment.interest_component)
        emi_principal_total += principal
        emi_interest_total += interest
        monthly_principal[key] += principal
        monthly_interest[key] += interest

    # Effective monthly expenses include debt interest (interest is an expense,
    # principal repayment only reduces the liability).
    monthly_total_expenses = {
        key: q2(monthly_expenses[key] + monthly_interest[key]) for key in month_keys
    }
    monthly_net_savings = {
        key: q2(monthly_savings_contrib[key] - monthly_savings_withdraw[key])
        for key in month_keys
    }
    monthly_cash_flow = {
        key: q2(
            monthly_income[key]
            - monthly_total_expenses[key]
            - monthly_principal[key]
            - monthly_net_savings[key]
        )
        for key in month_keys
    }

    # Debt reduction trend: total outstanding at each month end.
    outstanding_series = []
    for key in month_keys:
        _, month_end = month_ranges[key]
        total_outstanding = ZERO
        for debt in debts:
            if debt.status == "archived":
                continue
            paid_principal = sum(
                (
                    q2(payment.principal_component)
                    for payment in debt_payments
                    if payment.debt_id == debt.id
                    and payment.payment_date <= month_end
                ),
                ZERO,
            )
            outstanding = q2(
                max(q2(debt.opening_outstanding_balance) - paid_principal, ZERO)
            )
            total_outstanding += outstanding
        outstanding_series.append(total_outstanding)

    # Current debt distribution / outstanding per loan type.
    debt_distribution = defaultdict(lambda: ZERO)
    total_outstanding_current = ZERO
    for debt in debts:
        if debt.status == "archived":
            continue
        paid_principal = sum(
            (
                q2(payment.principal_component)
                for payment in debt_payments
                if payment.debt_id == debt.id
            ),
            ZERO,
        )
        outstanding = q2(
            max(q2(debt.opening_outstanding_balance) - paid_principal, ZERO)
        )
        if outstanding > 0:
            debt_distribution[debt.loan_type] += outstanding
            total_outstanding_current += outstanding

    # Savings goal current progress.
    savings_by_goal = defaultdict(list)
    for tx in savings_transactions:
        savings_by_goal[tx.goal_id].append(tx)
    goal_labels = []
    goal_saved = []
    goal_target = []
    goal_percent = []
    for goal in savings_goals:
        if goal.status == "archived" and not savings_by_goal.get(goal.id):
            continue
        metrics = savings_goal_metrics(
            goal, savings_by_goal.get(goal.id, []), today=today
        )
        goal_labels.append(goal.goal_name)
        goal_saved.append(float(metrics["saved"]))
        goal_target.append(float(metrics["target"]))
        goal_percent.append(round(metrics["progress_percent"], 1))

    # Yearly summary across every year touched by the selected range.
    if not month_keys:
        year_list = [start_date.year]
    else:
        year_list = sorted({y for y, _ in month_keys})
    yearly_rows = []
    for year in year_list:
        year_income = q2(sum((v for (y, _), v in monthly_income.items() if y == year), ZERO))
        year_expenses = q2(
            sum((v for (y, _), v in monthly_total_expenses.items() if y == year), ZERO)
        )
        year_savings = q2(
            sum((v for (y, _), v in monthly_net_savings.items() if y == year), ZERO)
        )
        year_principal = q2(
            sum((v for (y, _), v in monthly_principal.items() if y == year), ZERO)
        )
        year_net = q2(
            sum((v for (y, _), v in monthly_cash_flow.items() if y == year), ZERO)
        )
        yearly_rows.append(
            {
                "year": year,
                "income": year_income,
                "expenses": year_expenses,
                "savings": year_savings,
                "debt_principal": year_principal,
                "net_cash_flow": year_net,
            }
        )

    total_savings_contrib = q2(sum(monthly_savings_contrib.values(), ZERO))
    total_savings_withdraw = q2(sum(monthly_savings_withdraw.values(), ZERO))
    total_interest_paid = q2(emi_interest_total)
    total_principal_paid = q2(emi_principal_total)
    total_income_float = float(total_income)
    total_expenses_effective = q2(total_expenses + total_interest_paid)

    chart_payload = {
        "income_vs_expenses": {
            "labels": month_labels,
            "income": [float(monthly_income[k]) for k in month_keys],
            "expenses": [float(monthly_total_expenses[k]) for k in month_keys],
        },
        "monthly_savings": {
            "labels": month_labels,
            "contributions": [float(monthly_savings_contrib[k]) for k in month_keys],
            "withdrawals": [float(monthly_savings_withdraw[k]) for k in month_keys],
            "net": [float(monthly_net_savings[k]) for k in month_keys],
        },
        "debt_reduction": {
            "labels": month_labels,
            "balances": [float(value) for value in outstanding_series],
        },
        "income_category": {
            "labels": list(income_category.keys()),
            "totals": [float(v) for v in income_category.values()],
        },
        "expense_category": {
            "labels": list(expense_category.keys()),
            "totals": [float(v) for v in expense_category.values()],
        },
        "emi_split": {
            "labels": ["Principal", "Interest"],
            "totals": [float(emi_principal_total), float(emi_interest_total)],
        },
        "goal_progress": {
            "labels": goal_labels,
            "saved": goal_saved,
            "target": goal_target,
            "percent": goal_percent,
        },
        "monthly_cash_flow": {
            "labels": month_labels,
            "income": [float(monthly_income[k]) for k in month_keys],
            "expenses": [float(monthly_total_expenses[k]) for k in month_keys],
            "net": [float(monthly_cash_flow[k]) for k in month_keys],
        },
        "debt_distribution": {
            "labels": list(debt_distribution.keys()),
            "totals": [float(v) for v in debt_distribution.values()],
        },
        "yearly_summary": {
            "labels": [str(row["year"]) for row in yearly_rows],
            "income": [float(row["income"]) for row in yearly_rows],
            "expenses": [float(row["expenses"]) for row in yearly_rows],
            "savings": [float(row["savings"]) for row in yearly_rows],
            "net": [float(row["net_cash_flow"]) for row in yearly_rows],
        },
    }

    summary = {
        "period_start": start_date,
        "period_end": end_date,
        "total_income": total_income,
        "expected_income": total_expected_income,
        "recorded_expenses": total_expenses,
        "debt_interest_paid": total_interest_paid,
        "total_expenses_effective": total_expenses_effective,
        "total_debt_principal_paid": total_principal_paid,
        "total_savings_contributions": total_savings_contrib,
        "total_savings_withdrawals": total_savings_withdraw,
        "net_savings": q2(total_savings_contrib - total_savings_withdraw),
        "total_outstanding_debt": total_outstanding_current,
        "net_cash_flow": q2(
            total_income
            - total_expenses_effective
            - total_principal_paid
            - (total_savings_contrib - total_savings_withdraw)
        ),
        "month_count": len(month_keys),
        "transaction_count": len(incomes) + len(expenses),
        "savings_rate": (
            float(
                ((total_income - total_expenses_effective) / total_income * 100)
                .quantize(Decimal("0.1"))
            )
            if total_income > 0
            else None
        ),
        "income_rows": incomes,
        "expense_rows": expenses,
        "savings_tx_rows": savings_transactions,
        "debt_rows": debts,
        "debt_payment_rows": debt_payments,
    }

    return {
        "filters": filters,
        "summary": summary,
        "chart_payload": chart_payload,
        "yearly_rows": yearly_rows,
        "month_labels": month_labels,
        "month_keys": month_keys,
        "monthly_income": monthly_income,
        "monthly_total_expenses": monthly_total_expenses,
        "monthly_net_savings": monthly_net_savings,
        "monthly_cash_flow": monthly_cash_flow,
    }
