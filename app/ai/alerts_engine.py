"""Deterministic in-app smart financial alerts for Phase 10D."""

import calendar
import hashlib
import json
from datetime import date, datetime, timedelta
from decimal import Decimal
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from app.ai.anomaly_engine import detect_anomalies
from app.ai.forecast_service import get_forecast_data
from app.ai.language_parser import today_ist
from app.ai.pattern_engine import DEFAULT_DISCRETIONARY_CATEGORIES, parse_discretionary_categories
from app.ai.savings_intelligence import savings_intelligence
from app.ai.spending_analysis import analyze_spending
from app.utils.database import db
from app.services.finance import budget_status
from app.models import (
    AIAlert,
    AIAlertPreference,
    Budget,
    Debt,
    Expense,
    Income,
    Reminder,
    utcnow,
)
from app.services.planning import ZERO, add_months, q2

ALERT_CATEGORIES = (
    "budget",
    "budget_overrun",
    "emi",
    "overdue",
    "savings_goal",
    "unusual_transaction",
    "duplicate_transaction",
    "subscription_price",
    "cash_flow",
    "spending_increase",
    "emergency_fund",
    "funds_shortfall",
)
PRIORITIES = ("Information", "Low", "Medium", "High")


def _money(value):
    return f"{q2(value):.2f}"


def _fingerprint(user_id, category, key):
    raw = f"10d7|{user_id}|{category}|{key}"
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()[:40]


def _money_inr(value):
    from app.ai.financial_context import format_inr

    return format_inr(value)


def get_or_create_preferences(user_id):
    pref = AIAlertPreference.query.filter_by(user_id=user_id).first()
    if pref is None:
        pref = AIAlertPreference(
            user_id=user_id,
            enabled_json="{}",
            discretionary_categories_json=json.dumps(list(DEFAULT_DISCRETIONARY_CATEGORIES)),
        )
        db.session.add(pref)
        db.session.commit()
    return pref


def _zone(pref):
    try:
        return ZoneInfo(pref.timezone or "Asia/Kolkata")
    except (ZoneInfoNotFoundError, ValueError):
        return ZoneInfo("Asia/Kolkata")


def user_now(pref):
    return datetime.now(_zone(pref)).replace(tzinfo=None)


def _enabled_map(pref):
    try:
        data = json.loads(pref.enabled_json or "{}")
    except (ValueError, TypeError):
        data = {}
    if not isinstance(data, dict):
        data = {}
    return data


def is_category_enabled(pref, category):
    enabled = _enabled_map(pref)
    return bool(enabled.get(category, True))


def _candidate(user_id, category, key, priority, title, message, data=None):
    if priority not in PRIORITIES:
        priority = "Information"
    return {
        "fingerprint": _fingerprint(user_id, category, key),
        "category": category,
        "priority": priority,
        "title": title,
        "message": message,
        "data": data or {},
    }


def _budget_alerts(user_id, pref, today):
    from app.ai.request_snapshot import get_request_snapshot

    alerts = []
    snap = get_request_snapshot(user_id)
    budgets = (
        snap.budgets_for_period(today.year, today.month)
        if snap is not None
        else Budget.query.filter_by(
            user_id=user_id, year=today.year, month=today.month
        ).all()
    )
    if not budgets:
        return alerts
    month_start = date(today.year, today.month, 1)
    month_end = date(
        today.year,
        today.month,
        calendar.monthrange(today.year, today.month)[1],
    )
    spent_rows = (
        snap.expense_rows(month_start, today)
        if snap is not None
        else (
            db.session.query(Expense.amount, Expense.category)
            .filter(
                Expense.user_id == user_id,
                Expense.date >= month_start,
                Expense.date <= today,
            )
            .all()
        )
    )
    spent_all = q2(sum((q2(a) for a, _ in spent_rows), ZERO))
    overall = next((b for b in budgets if b.category == ""), None)
    if overall is not None:
        status = budget_status(overall.amount, spent_all)
        if status["has_budget"]:
            utilization = float(status["utilization"])
            threshold = int(pref.budget_alert_threshold or 80)
            if utilization >= threshold and not status["overspent"]:
                alerts.append(
                    _candidate(
                        user_id,
                        "budget",
                        f"{today.year}-{today.month:02d}-overall",
                        "Medium" if utilization >= 95 else "Low",
                        "Budget utilization alert",
                        f"You have used {utilization:.1f}% of this month's overall budget "
                        f"({_money_inr(spent_all)} of {_money_inr(overall.amount)}).",
                        {
                            "budget": _money(overall.amount),
                            "spent": _money(spent_all),
                            "utilization_percent": round(utilization, 2),
                            "threshold": threshold,
                        },
                    )
                )
            if status["overspent"]:
                alerts.append(
                    _candidate(
                        user_id,
                        "budget_overrun",
                        f"{today.year}-{today.month:02d}-actual",
                        "High",
                        "Monthly budget exceeded",
                        f"This month's spending exceeds the overall budget by "
                        f"{_money_inr(spent_all - q2(overall.amount))}.",
                        {
                            "budget": _money(overall.amount),
                            "spent": _money(spent_all),
                            "over_by": _money(spent_all - q2(overall.amount)),
                        },
                    )
                )
    for budget in budgets:
        if not budget.category:
            continue
        spent = q2(
            sum(
                (q2(a) for a, c in spent_rows if c == budget.category),
                ZERO,
            )
        )
        status = budget_status(budget.amount, spent)
        threshold = int(pref.budget_alert_threshold or 80)
        if status["has_budget"] and float(status["utilization"]) >= threshold:
            alerts.append(
                _candidate(
                    user_id,
                    "budget",
                    f"{today.year}-{today.month:02d}-{budget.category}",
                    "High" if status["overspent"] else "Low",
                    f"{budget.category} budget alert",
                    f"{budget.category} spending is {float(status['utilization']):.1f}% "
                    f"of its budget ({_money_inr(spent)} of {_money_inr(budget.amount)}).",
                    {
                        "category": budget.category,
                        "budget": _money(budget.amount),
                        "spent": _money(spent),
                        "utilization_percent": float(status["utilization"]),
                    },
                )
            )
    return alerts


def _forecast_overrun_alert(user_id, today, forecast):
    month_end = forecast["month_end"]
    if month_end.get("budget_overrun_risk"):
        potential = Decimal(month_end.get("potential_overspending") or "0")
        if potential > 0:
            return [
                _candidate(
                    user_id,
                    "budget_overrun",
                    f"{today.year}-{today.month:02d}-predicted",
                    "Medium",
                    "Predicted budget overrun",
                    f"Projected month-end spending {_money_inr(month_end['expected_month_end_expenditure'])} "
                    f"may exceed the budget by {_money_inr(potential)}. "
                    f"Method: {forecast['selected_method_label']}.",
                    {
                        "expected_month_end": month_end["expected_month_end_expenditure"],
                        "budget": month_end["budget_amount"],
                        "potential_overspending": month_end["potential_overspending"],
                        "reliability": forecast["reliability"],
                    },
                )
            ]
    return []


def _debt_and_reminder_alerts(user_id, today):
    from app.ai.request_snapshot import get_request_snapshot
    from app.models import DebtPayment
    from app.services.planning import debt_metrics

    alerts = []
    snap = get_request_snapshot(user_id)
    debts = (
        snap.active_debts()
        if snap is not None
        else Debt.query.filter_by(user_id=user_id, status="active").all()
    )
    payments_by_debt = {}
    if snap is not None:
        for p in snap.debt_payments:
            payments_by_debt.setdefault(p.debt_id, []).append(p)
    for debt in debts:
        emi = q2(debt.emi_amount) or q2(debt.minimum_payment)
        outstanding = q2(debt.opening_outstanding_balance)
        payments = (
            payments_by_debt.get(debt.id, [])
            if snap is not None
            else DebtPayment.query.filter_by(user_id=user_id, debt_id=debt.id).all()
        )
        metrics = debt_metrics(debt, payments, today=today)
        if metrics["outstanding"] <= 0:
            continue
        if debt.due_date < today:
            alerts.append(
                _candidate(
                    user_id,
                    "overdue",
                    f"debt-{debt.id}-{debt.due_date.isoformat()}",
                    "High",
                    "Overdue debt payment",
                    f"{debt.lender_name} ({debt.loan_type}) was due on "
                    f"{debt.due_date.isoformat()} and remains overdue.",
                    {
                        "debt_id": debt.id,
                        "lender": debt.lender_name,
                        "due_date": debt.due_date.isoformat(),
                        "outstanding": _money(metrics["outstanding"]),
                    },
                )
            )
        elif debt.due_date <= today + timedelta(days=7):
            alerts.append(
                _candidate(
                    user_id,
                    "emi",
                    f"debt-{debt.id}-{debt.due_date.isoformat()}",
                    "Medium" if (debt.due_date - today).days <= 2 else "Low",
                    "Upcoming EMI/payment due",
                    f"{debt.lender_name} ({debt.loan_type}) payment of "
                    f"{_money_inr(emi)} is due on {debt.due_date.isoformat()}.",
                    {
                        "debt_id": debt.id,
                        "lender": debt.lender_name,
                        "due_date": debt.due_date.isoformat(),
                        "recorded_payment": _money(emi),
                    },
                )
            )
    reminders = (
        [
            r
            for r in snap.reminders
            if r.status == "pending" and r.due_date <= today + timedelta(days=7)
        ]
        if snap is not None
        else Reminder.query.filter(
            Reminder.user_id == user_id,
            Reminder.status == "pending",
            Reminder.due_date <= today + timedelta(days=7),
        ).all()
    )
    for reminder in reminders:
        key = f"reminder-{reminder.id}-{reminder.due_date.isoformat()}"
        amount_text = (
            f" of {_money_inr(reminder.amount)}" if reminder.amount is not None else ""
        )
        if reminder.due_date < today:
            alerts.append(
                _candidate(
                    user_id,
                    "overdue",
                    key,
                    "High",
                    "Overdue reminder",
                    f"Reminder '{reminder.title}'{amount_text} was due on "
                    f"{reminder.due_date.isoformat()}.",
                    {
                        "reminder_id": reminder.id,
                        "due_date": reminder.due_date.isoformat(),
                        "amount": _money(reminder.amount) if reminder.amount is not None else None,
                    },
                )
            )
        else:
            alerts.append(
                _candidate(
                    user_id,
                    "emi" if reminder.reminder_type in ("emi", "credit_card") else "funds_shortfall",
                    key,
                    "Medium" if (reminder.due_date - today).days <= 2 else "Information",
                    "Upcoming payment reminder",
                    f"Reminder '{reminder.title}'{amount_text} is due on "
                    f"{reminder.due_date.isoformat()}.",
                    {
                        "reminder_id": reminder.id,
                        "reminder_type": reminder.reminder_type,
                        "due_date": reminder.due_date.isoformat(),
                        "amount": _money(reminder.amount) if reminder.amount is not None else None,
                    },
                )
            )
    return alerts


def _goal_delay_alerts(user_id, today, savings):
    alerts = []
    for goal in savings.get("goals", []):
        if goal["status"] == "Completed" or Decimal(goal["remaining"]) <= 0:
            continue
        target_date = goal.get("target_date")
        if not target_date:
            continue
        on_track = goal.get("on_track_for_target_date")
        target = date.fromisoformat(target_date)
        if on_track is False or target < today:
            days_left = (target - today).days
            priority = "High" if days_left < 0 or abs(days_left) <= 30 else "Medium"
            alerts.append(
                _candidate(
                    user_id,
                    "savings_goal",
                    f"goal-{goal['goal_id']}-{target_date}",
                    priority,
                    "Savings goal delay risk",
                    f"Goal '{goal['goal_name']}' is not on track for {target_date}. "
                    f"Remaining {_money_inr(goal['remaining'])}; "
                    + (
                        f"required monthly {_money_inr(goal['required_monthly_contribution'])} "
                        if goal.get("required_monthly_contribution")
                        else "no required monthly amount is available. "
                    )
                    + f"Estimated completion with current contributions: "
                    f"{goal.get('estimated_completion_with_current_contributions') or 'not available'}.",
                    {
                        "goal_id": goal["goal_id"],
                        "target_date": target_date,
                        "remaining": goal["remaining"],
                        "required_monthly_contribution": goal.get("required_monthly_contribution"),
                        "projected_completion": goal.get("estimated_completion_with_current_contributions"),
                    },
                )
            )
    return alerts


def _anomaly_alert_candidates(user_id, today):
    alerts = []
    kind_map = {
        "large_expense": ("unusual_transaction", "Unusual expense detected"),
        "category_increase": ("spending_increase", "Category spending increase"),
        "spending_frequency_increase": ("spending_increase", "Spending frequency increase"),
        "possible_duplicate": ("duplicate_transaction", "Possible duplicate transaction"),
        "subscription_price_increase": ("subscription_price", "Subscription price increase"),
    }
    for candidate in detect_anomalies(user_id, today=today, include_decided=True):
        if candidate.get("decision") in {"expected", "dismissed"}:
            continue
        category, default_title = kind_map.get(candidate["kind"], ("unusual_transaction", "Financial anomaly"))
        alerts.append(
            {
                "fingerprint": candidate["fingerprint"],
                "category": category,
                "priority": candidate["severity"],
                "title": candidate.get("title") or default_title,
                "message": candidate["message"],
                "data": {
                    "kind": candidate["kind"],
                    "expense_id": candidate.get("expense_id"),
                    "severity": candidate["severity"],
                    "explanation": candidate["explanation"],
                    "evidence": candidate["evidence"],
                    "transaction": candidate.get("transaction"),
                },
            }
        )
    return alerts


def _spending_alert_candidates(user_id, today, spending):
    alerts = []
    change = spending.get("comparison_change")
    percent = spending.get("comparison_percent")
    if change is not None and percent is not None:
        delta = Decimal(change)
        if delta > Decimal("1000") and percent >= 25:
            alerts.append(
                _candidate(
                    user_id,
                    "spending_increase",
                    f"{spending['period']['start_date']}-{spending['period']['end_date']}-overall",
                    "High" if percent >= 75 else "Medium" if percent >= 50 else "Low",
                    "Significant spending increase",
                    f"Total spending increased by {_money_inr(delta)} ({percent:.1f}%) "
                    f"compared with {spending['comparison_period']['start_date']} to "
                    f"{spending['comparison_period']['end_date']}.",
                    {
                        "current_total": spending["total_expense"],
                        "comparison_total": spending["comparison_total"],
                        "change_amount": change,
                        "change_percent": percent,
                        "period": spending["period"],
                        "comparison_period": spending["comparison_period"],
                    },
                )
            )
    for item in spending.get("category_changes", [])[:3]:
        delta = Decimal(item["change_amount"])
        pct = item.get("change_percent")
        if delta > Decimal("500") and pct is not None and pct >= 50:
            alerts.append(
                _candidate(
                    user_id,
                    "spending_increase",
                    f"{spending['period']['start_date']}-{spending['period']['end_date']}-{item['category']}",
                    "Medium" if pct >= 100 else "Low",
                    f"{item['category']} spending increased",
                    f"{item['category']} spending rose by {_money_inr(delta)} "
                    f"({pct:.1f}%) versus the comparison period.",
                    {
                        "category": item["category"],
                        "change_amount": item["change_amount"],
                        "change_percent": pct,
                        "period": spending["period"],
                        "comparison_period": spending["comparison_period"],
                    },
                )
            )
    return alerts


def _cashflow_emergency_funds_alerts(user_id, today, savings, forecast):
    alerts = []
    capacity = Decimal(savings["estimated_savings_capacity"])
    if savings.get("data_complete") and capacity < 0:
        alerts.append(
            _candidate(
                user_id,
                "cash_flow",
                f"{today.year}-{today.month:02d}-negative",
                "High" if abs(capacity) > Decimal("5000") else "Medium",
                "Negative projected cash flow",
                f"Average recorded expenses and debt commitments exceed received income by "
                f"{_money_inr(abs(capacity))} per month across basis months "
                f"{', '.join(savings['basis_months'])}.",
                {
                    "estimated_savings_capacity": savings["estimated_savings_capacity"],
                    "basis_months": savings["basis_months"],
                    "average_received_income": savings["average_received_income"],
                    "average_expenses": savings["average_expenses"],
                    "monthly_debt_commitment": savings["monthly_debt_commitment"],
                },
            )
        )

    emergency = savings.get("emergency_fund", {})
    target_3 = next(
        (item for item in emergency.get("targets", []) if item["months"] == 3),
        None,
    )
    if target_3 and target_3.get("gap") is not None and Decimal(target_3["gap"]) > 0:
        alerts.append(
            _candidate(
                user_id,
                "emergency_fund",
                f"{today.year}-{today.month:02d}-3m",
                "Medium"
                if not emergency.get("emergency_goal_identified")
                else "Low",
                "Emergency fund shortfall",
                f"Emergency savings {_money_inr(emergency['emergency_saved'])} "
                f"are below the 3-month target of {_money_inr(target_3['target_amount'])} "
                f"by {_money_inr(target_3['gap'])}.",
                {
                    "months": 3,
                    "target_amount": target_3["target_amount"],
                    "current_saved": target_3["current_saved"],
                    "gap": target_3["gap"],
                    "emergency_goal_identified": emergency.get(
                        "emergency_goal_identified", False
                    ),
                },
            )
        )

    # Insufficient funds for upcoming tracked obligations within 14 days.
    from app.ai.request_snapshot import get_request_snapshot
    from app.models import DebtPayment
    from app.services.planning import debt_metrics

    snap = get_request_snapshot(user_id)
    horizon_end = today + timedelta(days=14)
    month_start = date(today.year, today.month, 1)
    if snap is not None:
        received_income = snap.received_income_total(month_start, today)
        expenses_so_far = snap.expense_total(month_start, today)
        debt_paid_so_far = snap.debt_payments_total(month_start, today)
    else:
        received_income = q2(
            db.session.query(db.func.coalesce(db.func.sum(Income.amount), 0))
            .filter(
                Income.user_id == user_id,
                Income.income_date >= month_start,
                Income.income_date <= today,
                Income.income_status == "received",
            )
            .scalar()
        )
        expenses_so_far = q2(
            db.session.query(db.func.coalesce(db.func.sum(Expense.amount), 0))
            .filter(
                Expense.user_id == user_id,
                Expense.date >= month_start,
                Expense.date <= today,
            )
            .scalar()
        )
        debt_paid_so_far = q2(
            db.session.query(db.func.coalesce(db.func.sum(DebtPayment.amount), 0))
            .filter(
                DebtPayment.user_id == user_id,
                DebtPayment.payment_date >= month_start,
                DebtPayment.payment_date <= today,
            )
            .scalar()
        )
    tracked_buffer = q2(received_income - expenses_so_far - debt_paid_so_far)
    obligations = []
    reminders = (
        [
            r
            for r in snap.reminders
            if r.status == "pending"
            and r.amount is not None
            and today <= r.due_date <= horizon_end
        ]
        if snap is not None
        else Reminder.query.filter(
            Reminder.user_id == user_id,
            Reminder.status == "pending",
            Reminder.amount.isnot(None),
            Reminder.due_date >= today,
            Reminder.due_date <= horizon_end,
        ).all()
    )
    seen_keys = set()
    for reminder in reminders:
        obligations.append(
            {
                "label": reminder.title,
                "date": reminder.due_date.isoformat(),
                "amount": q2(reminder.amount),
            }
        )
        seen_keys.add((reminder.title or "").lower())
    debts = (
        snap.active_debts()
        if snap is not None
        else Debt.query.filter_by(user_id=user_id, status="active").all()
    )
    debt_pmts = {}
    if snap is not None:
        for p in snap.debt_payments:
            debt_pmts.setdefault(p.debt_id, []).append(p)
    for debt in debts:
        payments = (
            debt_pmts.get(debt.id, [])
            if snap is not None
            else DebtPayment.query.filter_by(user_id=user_id, debt_id=debt.id).all()
        )
        metrics = debt_metrics(debt, payments, today=today)
        if metrics["outstanding"] <= 0:
            continue
        amount = q2(debt.emi_amount) or q2(debt.minimum_payment)
        if amount <= 0:
            continue
        if today <= debt.due_date <= horizon_end:
            if (debt.lender_name or "").lower() in seen_keys:
                continue
            obligations.append(
                {
                    "label": debt.lender_name,
                    "date": debt.due_date.isoformat(),
                    "amount": amount,
                }
            )
    upcoming_total = q2(sum((item["amount"] for item in obligations), ZERO))
    if obligations and upcoming_total > max(tracked_buffer, ZERO):
        alerts.append(
            _candidate(
                user_id,
                "funds_shortfall",
                f"{today.isoformat()}-14d",
                "High" if tracked_buffer < 0 else "Medium",
                "Upcoming obligations may exceed tracked funds",
                f"Tracked remaining income this month is {_money_inr(max(tracked_buffer, ZERO))}"
                + (f" (negative by {_money_inr(abs(tracked_buffer))})" if tracked_buffer < 0 else "")
                + f" while {len(obligations)} tracked obligation(s) totaling "
                f"{_money_inr(upcoming_total)} are due in the next 14 days. "
                "This uses only tracked income and expenses, not bank balances.",
                {
                    "tracked_buffer": _money(tracked_buffer),
                    "upcoming_total": _money(upcoming_total),
                    "obligations": [
                        {**item, "amount": _money(item["amount"])} for item in obligations
                    ],
                    "basis": "Received income minus recorded expenses and debt payments this month; does not include untracked bank funds.",
                },
            )
        )
    return alerts


def generate_alert_candidates(user_id, today=None, pref=None):
    pref = pref or get_or_create_preferences(user_id)
    today = today or today_ist()
    forecast = get_forecast_data(user_id, today=today)
    savings = savings_intelligence(user_id, today=today, include_trend=False)
    spending = analyze_spending(user_id, preset="current_month", today=today)
    candidates = []
    candidates.extend(_budget_alerts(user_id, pref, today))
    candidates.extend(_forecast_overrun_alert(user_id, today, forecast))
    candidates.extend(_debt_and_reminder_alerts(user_id, today))
    candidates.extend(_goal_delay_alerts(user_id, today, savings))
    candidates.extend(_anomaly_alert_candidates(user_id, today))
    candidates.extend(_spending_alert_candidates(user_id, today, spending))
    candidates.extend(
        _cashflow_emergency_funds_alerts(user_id, today, savings, forecast)
    )
    return [
        item
        for item in candidates
        if is_category_enabled(pref, item["category"])
    ]


def _serialize_alert(alert, pref, now):
    try:
        data = json.loads(alert.data_json or "{}")
    except (ValueError, TypeError):
        data = {}
    snoozed = bool(alert.snoozed_until and alert.snoozed_until > now)
    return {
        "id": alert.id,
        "fingerprint": alert.fingerprint,
        "category": alert.category,
        "priority": alert.priority,
        "title": alert.title,
        "message": alert.message,
        "data": data,
        "status": alert.status,
        "snoozed_until": alert.snoozed_until.isoformat() if alert.snoozed_until else None,
        "is_snoozed": snoozed,
        "first_triggered_at": alert.first_triggered_at.isoformat()
        if alert.first_triggered_at
        else None,
        "last_triggered_at": alert.last_triggered_at.isoformat()
        if alert.last_triggered_at
        else None,
        "created_at": alert.created_at.isoformat() if alert.created_at else None,
        "updated_at": alert.updated_at.isoformat() if alert.updated_at else None,
    }


def refresh_alerts(user_id, today=None, pref=None):
    """Generate/update alerts deterministically; deduplicates and respects cooldown."""

    pref = pref or get_or_create_preferences(user_id)
    now = user_now(pref)
    today = today or now.date()
    candidates = generate_alert_candidates(user_id, today=today, pref=pref)
    existing_rows = {
        row.fingerprint: row
        for row in AIAlert.query.filter_by(user_id=user_id).all()
    }
    cooldown = timedelta(minutes=int(pref.cooldown_minutes or 0))
    seen = set()
    created_count = 0
    updated_count = 0
    for candidate in candidates:
        fingerprint = candidate["fingerprint"]
        seen.add(fingerprint)
        row = existing_rows.get(fingerprint)
        data_json = json.dumps(candidate.get("data", {}), default=str, sort_keys=True)
        if row is None:
            row = AIAlert(
                user_id=user_id,
                fingerprint=fingerprint,
                category=candidate["category"],
                priority=candidate["priority"],
                title=candidate["title"][:160],
                message=candidate["message"],
                data_json=data_json,
                status="unread",
                first_triggered_at=now,
                last_triggered_at=now,
            )
            db.session.add(row)
            existing_rows[fingerprint] = row
            created_count += 1
            continue
        if row.snoozed_until and row.snoozed_until > now:
            continue
        if (
            row.status == "dismissed"
            and cooldown.total_seconds() > 0
            and row.last_triggered_at
            and now - row.last_triggered_at < cooldown
        ):
            continue
        row.category = candidate["category"]
        row.priority = candidate["priority"]
        row.title = candidate["title"][:160]
        row.message = candidate["message"]
        row.data_json = data_json
        row.last_triggered_at = now
        row.updated_at = utcnow()
        if row.status == "dismissed" and cooldown.total_seconds() == 0:
            row.status = "unread"
            row.snoozed_until = None
        elif row.status == "dismissed" and row.last_triggered_at and cooldown.total_seconds() > 0:
            # Cooldown elapsed for dismissed alert: re-open it.
            row.status = "unread"
            row.snoozed_until = None
        updated_count += 1
    try:
        db.session.commit()
    except Exception:
        db.session.rollback()
        raise

    alerts = (
        AIAlert.query.filter_by(user_id=user_id)
        .order_by(AIAlert.last_triggered_at.desc(), AIAlert.id.desc())
        .all()
    )
    unread_rows = [
        row
        for row in alerts
        if row.status == "unread"
        and not (row.snoozed_until and row.snoozed_until > now)
    ]
    return {
        "generated_at": now.isoformat(),
        "timezone": pref.timezone,
        "active_count": len(seen),
        "created": created_count,
        "updated": updated_count,
        "unread_count": len(unread_rows),
        "alerts": [_serialize_alert(row, pref, now) for row in alerts],
    }


def list_alerts(
    user_id,
    status=None,
    category=None,
    include_history=True,
    pref=None,
):
    pref = pref or get_or_create_preferences(user_id)
    now = user_now(pref)
    query = AIAlert.query.filter_by(user_id=user_id)
    if status:
        query = query.filter(AIAlert.status == status)
    elif not include_history:
        query = query.filter(AIAlert.status != "dismissed")
    if category:
        query = query.filter(AIAlert.category == category)
    rows = query.order_by(AIAlert.last_triggered_at.desc(), AIAlert.id.desc()).all()
    serialized = [_serialize_alert(row, pref, now) for row in rows]
    unread = [
        row
        for row in serialized
        if row["status"] == "unread" and not row["is_snoozed"]
    ]
    return {
        "alerts": serialized,
        "unread_count": len(unread),
        "total_count": len(serialized),
        "categories": list(ALERT_CATEGORIES),
        "generated_at": now.isoformat(),
    }


def unread_count(user_id):
    pref = get_or_create_preferences(user_id)
    now = user_now(pref)
    rows = AIAlert.query.filter_by(user_id=user_id, status="unread").all()
    return sum(
        1 for row in rows if not (row.snoozed_until and row.snoozed_until > now)
    )


def _owned_alert(user_id, alert_id):
    return AIAlert.query.filter_by(user_id=user_id, id=alert_id).first()


def mark_alert_read(user_id, alert_id):
    alert = _owned_alert(user_id, alert_id)
    if alert is None:
        return None
    alert.status = "read"
    alert.updated_at = utcnow()
    db.session.commit()
    pref = get_or_create_preferences(user_id)
    return _serialize_alert(alert, pref, user_now(pref))


def mark_all_read(user_id):
    rows = AIAlert.query.filter_by(user_id=user_id, status="unread").all()
    for row in rows:
        row.status = "read"
        row.updated_at = utcnow()
    db.session.commit()
    return len(rows)


def dismiss_alert(user_id, alert_id):
    alert = _owned_alert(user_id, alert_id)
    if alert is None:
        return None
    alert.status = "dismissed"
    alert.updated_at = utcnow()
    db.session.commit()
    pref = get_or_create_preferences(user_id)
    return _serialize_alert(alert, pref, user_now(pref))


def snooze_alert(user_id, alert_id, hours=None):
    alert = _owned_alert(user_id, alert_id)
    if alert is None:
        return None
    pref = get_or_create_preferences(user_id)
    hours = hours if hours is not None else pref.snooze_hours
    try:
        hours = int(hours)
    except (TypeError, ValueError):
        raise ValueError("Snooze hours must be a number.")
    if hours < 1 or hours > 720:
        raise ValueError("Snooze hours must be between 1 and 720.")
    now = user_now(pref)
    alert.snoozed_until = now + timedelta(hours=hours)
    alert.updated_at = utcnow()
    db.session.commit()
    return _serialize_alert(alert, pref, now)


def update_preferences(user_id, payload):
    pref = get_or_create_preferences(user_id)
    errors = {}
    if "budget_alert_threshold" in payload:
        try:
            value = int(payload["budget_alert_threshold"])
            if value < 1 or value > 200:
                raise ValueError
            pref.budget_alert_threshold = value
        except (TypeError, ValueError):
            errors["budget_alert_threshold"] = "Must be between 1 and 200."
    if "cooldown_minutes" in payload:
        try:
            value = int(payload["cooldown_minutes"])
            if value < 0 or value > 10080:
                raise ValueError
            pref.cooldown_minutes = value
        except (TypeError, ValueError):
            errors["cooldown_minutes"] = "Must be between 0 and 10080."
    if "snooze_hours" in payload:
        try:
            value = int(payload["snooze_hours"])
            if value < 1 or value > 720:
                raise ValueError
            pref.snooze_hours = value
        except (TypeError, ValueError):
            errors["snooze_hours"] = "Must be between 1 and 720."
    if "timezone" in payload:
        tz = str(payload["timezone"] or "").strip()
        try:
            ZoneInfo(tz)
            pref.timezone = tz[:64]
        except (ZoneInfoNotFoundError, ValueError):
            errors["timezone"] = "Unknown timezone."
    if "enabled" in payload:
        raw = payload["enabled"]
        if not isinstance(raw, dict):
            errors["enabled"] = "enabled must be an object of category booleans."
        else:
            cleaned = {}
            for key, value in raw.items():
                if key in ALERT_CATEGORIES:
                    cleaned[key] = bool(value)
            pref.enabled_json = json.dumps(cleaned, sort_keys=True)
    if "discretionary_categories" in payload:
        raw = payload["discretionary_categories"]
        if not isinstance(raw, list):
            errors["discretionary_categories"] = "Must be a list of category names."
        else:
            categories = parse_discretionary_categories(raw)
            pref.discretionary_categories_json = json.dumps(categories)
    if errors:
        db.session.rollback()
        return None, errors
    pref.updated_at = utcnow()
    db.session.commit()
    return pref, {}


def preferences_payload(user_id):
    pref = get_or_create_preferences(user_id)
    return {
        "budget_alert_threshold": pref.budget_alert_threshold,
        "cooldown_minutes": pref.cooldown_minutes,
        "snooze_hours": pref.snooze_hours,
        "budget_overrun_buffer_days": pref.budget_overrun_buffer_days,
        "timezone": pref.timezone,
        "enabled": _enabled_map(pref),
        "discretionary_categories": parse_discretionary_categories(
            pref.discretionary_categories_json
        ),
    }
