"""User-scoped expense forecasting service for Phase 10D."""

import calendar
from collections import defaultdict
from datetime import date, timedelta
from decimal import Decimal, ROUND_HALF_UP

from sqlalchemy import func

from app.ai.forecast_metrics import evaluate_predictions
from app.ai.language_parser import today_ist
from app.ai.pattern_engine import (
    build_monthly_series,
    detect_recurring_patterns,
    normalize_title,
    shift_month_key,
)
from app.ai.prediction_engine import (
    forecast_horizon,
    forecast_next,
    prediction_interval,
    select_forecast_method,
)
from app.utils.database import db
from app.services.finance import budget_status
from app.models import Budget, Expense, Reminder
from app.services.planning import ZERO, add_months, iter_recurring_dates, q2

TWO_PLACES = Decimal("0.01")
CALCULATION_VERSION = "10d.1-v1"


def _money(value):
    return f"{q2(value):.2f}"


def _to_date(value):
    if isinstance(value, date):
        return value
    return value


def _month_bounds(year, month):
    last_day = calendar.monthrange(year, month)[1]
    return date(year, month, 1), date(year, month, last_day)


def _load_expense_rows(user_id, start_date, end_date):
    from app.ai.request_snapshot import get_request_snapshot

    snap = get_request_snapshot(user_id)
    if snap is not None:
        return [
            {
                "id": r["id"],
                "date": r["date"],
                "amount": r["amount"],
                "category": r["category"],
                "title": r["title"],
                "description": r["description"],
            }
            for r in snap.expenses
            if start_date <= r["date"] <= end_date
        ]
    rows = (
        db.session.query(
            Expense.id,
            Expense.date,
            Expense.amount,
            Expense.category,
            Expense.title,
            Expense.description,
        )
        .filter(
            Expense.user_id == user_id,
            Expense.date >= start_date,
            Expense.date <= end_date,
        )
        .order_by(Expense.date.asc(), Expense.id.asc())
        .all()
    )
    return [
        {
            "id": row.id,
            "date": row.date,
            "amount": q2(row.amount),
            "category": row.category or "Others",
            "title": row.title or "",
            "description": row.description or "",
        }
        for row in rows
    ]


def _project_reminder_dates(reminder, start_date, end_date):
    due_date = getattr(reminder, "due_date", None)
    if due_date is None:
        return []
    if not reminder.is_recurring or reminder.frequency == "none":
        return [due_date] if start_date <= due_date <= end_date else []
    # Preserve the original day-of-month anchor across shorter months.
    return [
        due
        for due in iter_recurring_dates(
            due_date,
            reminder.frequency,
            end_date=reminder.recurrence_end_date,
            through_date=end_date,
            limit=120,
        )
        if start_date <= due <= end_date
    ]


def scheduled_expenses(user_id, start_date, end_date, patterns=None, expense_rows=None):
    """Return expected scheduled/recurring expense items in a date window.

    Pending reminders and detected monthly recurring expenses are merged by
    normalized title/month so the same obligation is never double counted.
    """

    start_date = max(start_date, date(start_date.year, start_date.month, 1))
    rows = expense_rows
    if rows is None:
        # Include enough history for recurrence detection plus the target window.
        rows = _load_expense_rows(
            user_id, start_date - timedelta(days=400), end_date
        )
    if patterns is None:
        patterns = detect_recurring_patterns(rows)

    existing_month_titles = {
        (row["date"].year, row["date"].month, normalize_title(row["title"]))
        for row in rows
    }
    items = {}
    reminder_titles = set()
    from app.ai.request_snapshot import get_request_snapshot

    snap = get_request_snapshot(user_id)
    reminders = (
        snap.pending_reminders_with_amount()
        if snap is not None
        else (
            Reminder.query.filter(
                Reminder.user_id == user_id,
                Reminder.status == "pending",
                Reminder.amount.isnot(None),
            )
            .all()
        )
    )
    for reminder in reminders:
        key = normalize_title(reminder.title)
        for due in _project_reminder_dates(reminder, start_date, end_date):
            reminder_titles.add(key)
            month_id = (due.year, due.month)
            if (month_id[0], month_id[1], key) in existing_month_titles:
                continue
            dedupe_key = (month_id, key)
            if dedupe_key in items:
                continue
            items[dedupe_key] = {
                "date": due,
                "title": reminder.title,
                "category": "Bills",
                "amount": q2(reminder.amount),
                "source": "reminder",
                "reminder_id": reminder.id,
            }

    for pattern in patterns:
        key = pattern["key"]
        if key in reminder_titles:
            continue
        year = start_date.year
        month = start_date.month
        end_key = (end_date.year, end_date.month)
        current_key = (year, month)
        while current_key <= end_key:
            days_in_month = calendar.monthrange(current_key[0], current_key[1])[1]
            due = date(
                current_key[0],
                current_key[1],
                min(max(1, pattern["typical_day"]), days_in_month),
            )
            if start_date <= due <= end_date:
                month_id = current_key
                if (month_id[0], month_id[1], key) not in existing_month_titles:
                    dedupe_key = (month_id, key)
                    if dedupe_key not in items:
                        items[dedupe_key] = {
                            "date": due,
                            "title": pattern["title"],
                            "category": pattern["category"],
                            "amount": pattern["median_amount"],
                            "source": "recurring_pattern",
                        }
            current_key = shift_month_key(current_key, 1)
    return sorted(items.values(), key=lambda item: (item["date"], item["title"]))


def _daily_weekday_factors(rows, today, first_expense_date):
    """Estimate weekday/weekend multipliers from up to 90 prior days."""

    window_start = max(today - timedelta(days=90), first_expense_date)
    yesterday = today - timedelta(days=1)
    if window_start > yesterday:
        return {"weekday": 1.0, "weekend": 1.0, "applied": False}
    daily = defaultdict(lambda: ZERO)
    for row in rows:
        if window_start <= row["date"] <= yesterday:
            daily[row["date"]] += row["amount"]
    weekday_days = weekday_total = 0
    weekend_days = weekend_total = ZERO
    total_days = (yesterday - window_start).days + 1
    total_spend = ZERO
    cursor = window_start
    while cursor <= yesterday:
        amount = daily.get(cursor, ZERO)
        total_spend += amount
        if cursor.weekday() >= 5:
            weekend_days += 1
            weekend_total += amount
        else:
            weekday_days += 1
            weekday_total += amount
        cursor += timedelta(days=1)
    if total_days < 14 or weekday_days < 4 or weekend_days < 2 or total_spend <= 0:
        return {"weekday": 1.0, "weekend": 1.0, "applied": False}
    overall_daily = total_spend / Decimal(total_days)
    if overall_daily <= 0:
        return {"weekday": 1.0, "weekend": 1.0, "applied": False}
    weekday_avg = weekday_total / Decimal(weekday_days)
    weekend_avg = weekend_total / Decimal(weekend_days)
    return {
        "weekday": float(weekday_avg / overall_daily),
        "weekend": float(weekend_avg / overall_daily),
        "applied": True,
        "weekday_avg": _money(weekday_avg),
        "weekend_avg": _money(weekend_avg),
    }


def month_end_forecast(user_id, today=None, expense_rows=None, patterns=None):
    today = today or today_ist()
    year, month = today.year, today.month
    days_in_month = calendar.monthrange(year, month)[1]
    month_start, month_end = _month_bounds(year, month)
    if expense_rows is None:
        expense_rows = _load_expense_rows(
            user_id, month_start - timedelta(days=400), add_months(month_end, 6)
        )
    history_rows = [row for row in expense_rows if row["date"] < month_start]
    if patterns is None:
        patterns = detect_recurring_patterns(history_rows)
    current_rows = [row for row in expense_rows if month_start <= row["date"] <= today]
    current_total = q2(sum((row["amount"] for row in current_rows), ZERO))
    elapsed_days = today.day
    remaining_days = max(0, days_in_month - elapsed_days)

    upcoming_window_start = today
    upcoming = scheduled_expenses(
        user_id,
        upcoming_window_start,
        month_end,
        patterns=patterns,
        expense_rows=expense_rows,
    )
    scheduled_titles = {pattern["key"] for pattern in patterns}
    from app.ai.request_snapshot import get_request_snapshot

    snap = get_request_snapshot(user_id)
    reminders = (
        snap.pending_reminders_with_amount()
        if snap is not None
        else (
            Reminder.query.filter(
                Reminder.user_id == user_id,
                Reminder.status == "pending",
                Reminder.amount.isnot(None),
            )
            .all()
        )
    )
    scheduled_titles.update(normalize_title(reminder.title) for reminder in reminders)
    non_scheduled_total = q2(
        sum(
            (
                row["amount"]
                for row in current_rows
                if normalize_title(row["title"]) not in scheduled_titles
            ),
            ZERO,
        )
    )
    regular_daily = (
        (non_scheduled_total / Decimal(elapsed_days)).quantize(
            TWO_PLACES, rounding=ROUND_HALF_UP
        )
        if elapsed_days > 0
        else ZERO
    )

    first_expense = min((row["date"] for row in expense_rows), default=today)
    factors = _daily_weekday_factors(expense_rows, today, first_expense)
    regular_remaining = ZERO
    if remaining_days > 0:
        for offset in range(1, remaining_days + 1):
            day = today + timedelta(days=offset)
            factor = factors["weekend"] if day.weekday() >= 5 else factors["weekday"]
            regular_remaining += regular_daily * Decimal(str(round(factor, 4)))
    regular_remaining = q2(regular_remaining)
    scheduled_remaining = q2(sum((item["amount"] for item in upcoming), ZERO))
    estimated_remaining = q2(regular_remaining + scheduled_remaining)
    expected_month_end = q2(current_total + estimated_remaining)
    average_daily = (
        (current_total / Decimal(elapsed_days)).quantize(
            TWO_PLACES, rounding=ROUND_HALF_UP
        )
        if elapsed_days > 0
        else ZERO
    )

    from app.ai.request_snapshot import get_request_snapshot

    snap = get_request_snapshot(user_id)
    if snap is not None:
        period_budgets = snap.budgets_for_period(year, month)
        overall = next((b for b in period_budgets if b.category == ""), None)
        budget_amount = q2(overall.amount) if overall else None
        if budget_amount is None:
            category_rows = [b for b in period_budgets if b.category != ""]
            if category_rows:
                budget_amount = q2(sum((q2(row.amount) for row in category_rows), ZERO))
    else:
        budget = Budget.query.filter_by(
            user_id=user_id, year=year, month=month, category=""
        ).first()
        budget_amount = q2(budget.amount) if budget else None
        if budget_amount is None:
            category_rows = Budget.query.filter(
                Budget.user_id == user_id,
                Budget.year == year,
                Budget.month == month,
                Budget.category != "",
            ).all()
            if category_rows:
                budget_amount = q2(sum((q2(row.amount) for row in category_rows), ZERO))
    if budget_amount is not None and budget_amount > 0:
        status = budget_status(budget_amount, expected_month_end)
        estimated_budget_remaining = _money(status["remaining"])
        potential_overspending = _money(
            max(expected_month_end - budget_amount, ZERO)
        )
        utilization = float(status["utilization"])
        overrun_risk = expected_month_end > budget_amount
    else:
        estimated_budget_remaining = None
        potential_overspending = None
        utilization = None
        overrun_risk = False

    return {
        "as_of_date": today.isoformat(),
        "period_start": month_start.isoformat(),
        "period_end": month_end.isoformat(),
        "current_month_expenditure": _money(current_total),
        "elapsed_days": elapsed_days,
        "days_in_month": days_in_month,
        "remaining_days": remaining_days,
        "average_daily_expenditure": _money(average_daily),
        "regular_daily_expenditure": _money(regular_daily),
        "weekday_weekend_profile": factors,
        "estimated_remaining_expenditure": _money(estimated_remaining),
        "scheduled_remaining": _money(scheduled_remaining),
        "upcoming_scheduled_items": [
            {
                "date": item["date"].isoformat(),
                "title": item["title"],
                "amount": _money(item["amount"]),
                "source": item["source"],
            }
            for item in upcoming
        ],
        "expected_month_end_expenditure": _money(expected_month_end),
        "budget_amount": _money(budget_amount) if budget_amount is not None else None,
        "estimated_budget_remaining": estimated_budget_remaining,
        "potential_overspending": potential_overspending,
        "budget_utilization_percent": utilization,
        "budget_overrun_risk": overrun_risk,
        "calculation_basis": (
            "Elapsed-day regular spending (scheduled items excluded) projected over "
            "remaining days using weekday/weekend factors when enough history exists, "
            "plus upcoming pending reminders and recurring-pattern expenses not yet recorded."
        ),
    }


def _category_shares(complete_months):
    totals = defaultdict(lambda: ZERO)
    grand = ZERO
    for row in complete_months[-6:]:
        if not row["observed"]:
            continue
        for category, amount in row.get("category_totals", {}).items():
            totals[category] += q2(amount)
            grand += q2(amount)
    if grand <= 0:
        return {}
    return {cat: float(amount / grand) for cat, amount in totals.items()}


def get_forecast_data(user_id, today=None):
    """Full deterministic forecast payload for dashboard, chat and API."""

    today = today or today_ist()
    start_history = add_months(date(today.year, today.month, 1), -23)
    horizon_end = add_months(today, 7)
    if horizon_end.day != 1:
        horizon_end = date(horizon_end.year, horizon_end.month, 1)
    horizon_end = date(horizon_end.year, horizon_end.month, calendar.monthrange(horizon_end.year, horizon_end.month)[1])
    expense_rows = _load_expense_rows(user_id, start_history, horizon_end)
    history_for_patterns = [row for row in expense_rows if row["date"] < date(today.year, today.month, 1)]
    patterns = detect_recurring_patterns(history_for_patterns)

    monthly_info = build_monthly_series(
        [row for row in expense_rows if row["date"] <= today], today=today, months=24
    )
    complete = monthly_info["complete_months"]
    complete_values = [float(row["total"]) for row in complete]
    current_total = monthly_info["current_month_total"]
    observed_complete = sum(1 for row in complete if row["observed"])

    month_end = month_end_forecast(
        user_id, today=today, expense_rows=expense_rows, patterns=patterns
    )

    training_values = complete_values
    if not training_values:
        training_values = [float(current_total)] if current_total > 0 else []
    selection = select_forecast_method(training_values)

    month_count = observed_complete or (1 if current_total > 0 else 0)
    if month_count < 3 and selection["reliability"] == "Insufficient Data":
        reliability = "Insufficient Data"
    elif observed_complete < 3 and complete:
        reliability = "Insufficient Data"
    else:
        reliability = selection["reliability"]

    method = selection["selected_method"]
    method_metrics = selection["metrics"].get(method) or {}
    backtest_points = selection["backtest_points"]

    if training_values:
        predicted_next_float = forecast_next(training_values, method)
    else:
        predicted_next_float = 0.0
    predicted_next = q2(predicted_next_float)
    interval = prediction_interval(predicted_next_float, method_metrics, backtest_points)
    interval_payload = (
        {
            "low": _money(interval["low"]),
            "high": _money(interval["high"]),
            "basis": interval["basis"],
        }
        if interval and reliability != "Insufficient Data"
        else None
    )

    next_start = add_months(date(today.year, today.month, 1), 1)
    next_days = calendar.monthrange(next_start.year, next_start.month)[1]
    next_end = date(next_start.year, next_start.month, next_days)
    next_scheduled = scheduled_expenses(
        user_id,
        next_start,
        next_end,
        patterns=patterns,
        expense_rows=expense_rows,
    )
    recurring_next = q2(sum((item["amount"] for item in next_scheduled), ZERO))
    discretionary_next = q2(max(predicted_next - recurring_next, ZERO))
    shares = _category_shares(complete)
    category_forecast = {
        category: _money(predicted_next * Decimal(str(share)))
        for category, share in sorted(shares.items())
    }
    historical_average = (
        q2(sum((Decimal(str(v)) for v in training_values), ZERO) / Decimal(len(training_values)))
        if training_values
        else ZERO
    )
    last_complete = q2(complete_values[-1]) if complete_values else None
    pct_change = None
    if last_complete is not None and last_complete > 0:
        pct_change = round(float((predicted_next - last_complete) / last_complete * 100), 2)
    elif historical_average > 0:
        pct_change = round(
            float((predicted_next - historical_average) / historical_average * 100), 2
        )

    horizons = {}
    horizon_series = []
    future_values = (
        forecast_horizon(training_values, method, 6) if training_values else [0.0] * 6
    )
    for step in range(1, 7):
        target_start = add_months(date(today.year, today.month, 1), step)
        target_days = calendar.monthrange(target_start.year, target_start.month)[1]
        target_end = date(target_start.year, target_start.month, target_days)
        scheduled = scheduled_expenses(
            user_id,
            target_start,
            target_end,
            patterns=patterns,
            expense_rows=expense_rows,
        )
        recurring_est = q2(sum((item["amount"] for item in scheduled), ZERO))
        predicted = q2(future_values[step - 1])
        horizon_series.append(
            {
                "horizon": step,
                "year": target_start.year,
                "month": target_start.month,
                "label": target_start.strftime("%b %Y"),
                "predicted_total": _money(predicted),
                "recurring_estimate": _money(recurring_est),
                "discretionary_estimate": _money(max(predicted - recurring_est, ZERO)),
                "scheduled_items": len(scheduled),
            }
        )
        if step in (1, 3, 6):
            horizons[f"next_{step}_month" if step > 1 else "next_month"] = {
                "months": step,
                "predicted_total": _money(predicted),
                "recurring_estimate": _money(recurring_est),
                "discretionary_estimate": _money(max(predicted - recurring_est, ZERO)),
                "monthly_breakdown": horizon_series[:step],
            }

    if not training_values:
        reliability = "Insufficient Data"

    next_month = {
        "year": next_start.year,
        "month": next_start.month,
        "predicted_total": _money(predicted_next),
        "estimated_recurring_expenses": _money(recurring_next),
        "estimated_discretionary_expenses": _money(discretionary_next),
        "expected_category_spending": category_forecast,
        "historical_average": _money(historical_average),
        "expected_percentage_change": pct_change,
        "prediction_interval": interval_payload,
        "reliability": reliability,
        "scheduled_items": [
            {
                "date": item["date"].isoformat(),
                "title": item["title"],
                "amount": _money(item["amount"]),
                "source": item["source"],
            }
            for item in next_scheduled
        ],
    }

    reliability_summary = {
        "label": reliability,
        "criteria": {
            "Insufficient Data": "Fewer than 3 complete months with recorded expenses.",
            "Limited History": "3-5 complete months with recorded expenses.",
            "Moderate Reliability": "6-11 months, or 12+ months with weaker backtest error evidence.",
            "Higher Reliability": "12+ months, at least 6 rolling backtest points, and WAPE <= 40%.",
        },
        "observed_complete_months": observed_complete,
        "backtest_points": backtest_points,
        "backtest_wape": selection["metrics"].get(method, {}).get("wape")
        if selection["metrics"].get(method)
        else None,
    }

    return {
        "as_of_date": today.isoformat(),
        "calculation_version": CALCULATION_VERSION,
        "selected_method": method,
        "selected_method_label": selection["selected_label"],
        "method_selection_explanation": selection["explanation"],
        "method_metrics": selection["metrics"],
        "naive_baseline_metrics": selection["naive_metrics"],
        "backtest_points": backtest_points,
        "reliability": reliability,
        "reliability_summary": reliability_summary,
        "month_end": month_end,
        "next_month": next_month,
        "horizons": horizons,
        "horizon_series": horizon_series,
        "monthly_history": [
            {
                "year": row["year"],
                "month": row["month"],
                "label": row["label"],
                "total": _money(row["total"]),
                "observed": row["observed"],
                "partial": row["partial"],
            }
            for row in monthly_info["series"]
        ],
        "recurring_patterns": [
            {
                "title": pattern["title"],
                "category": pattern["category"],
                "median_amount": _money(pattern["median_amount"]),
                "latest_amount": _money(pattern["latest_amount"]),
                "occurrences": pattern["occurrences"],
                "typical_day": pattern["typical_day"],
                "price_increase": pattern["price_increase"],
            }
            for pattern in patterns
        ],
        "has_history": bool(monthly_info["has_history"]),
        "observed_months": observed_complete,
    }
