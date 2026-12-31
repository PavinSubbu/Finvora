"""Explainable internal financial wellness score (0-100) for Phase 10D.

This is an internal application indicator, not an official credit score,
CIBIL score, or professional financial assessment.
"""

import calendar
from collections import defaultdict
from datetime import date, timedelta
from decimal import Decimal, ROUND_HALF_UP

from app.ai.financial_context import format_inr
from app.ai.language_parser import today_ist
from app.ai.pattern_engine import (
    DEFAULT_DISCRETIONARY_CATEGORIES,
    parse_discretionary_categories,
)
from app.utils.database import db
from app.models import (
    AIAlertPreference,
    Budget,
    Debt,
    DebtPayment,
    Expense,
    Income,
    Reminder,
    SavingsGoal,
    SavingsTransaction,
)
from app.services.planning import ZERO, add_months, q2

TWO_PLACES = Decimal("0.01")
CALCULATION_VERSION = "10d.4-v1"
WEIGHTS = {
    "savings_rate": 25,
    "debt_repayment_burden": 25,
    "budget_adherence": 20,
    "emergency_fund_readiness": 20,
    "payment_consistency": 10,
}
BANDS = (
    (90, "Very Strong"),
    (75, "Strong"),
    (60, "Balanced"),
    (40, "Developing"),
    (0, "Needs Attention"),
)
DISCLAIMER = (
    "This is an internal application wellness indicator for Finvora. "
    "It is not an official credit score, CIBIL score, or professional "
    "financial assessment."
)


def _money(value):
    return f"{q2(value):.2f}"


def _pct(value):
    return q2(value) if value is not None else None


def _band(score):
    if score is None:
        return "Insufficient Data"
    for minimum, label in BANDS:
        if score >= minimum:
            return label
    return "Needs Attention"


def _discretionary_categories(user_id):
    pref = AIAlertPreference.query.filter_by(user_id=user_id).first()
    if pref is None:
        return set(DEFAULT_DISCRETIONARY_CATEGORIES)
    return set(parse_discretionary_categories(pref.discretionary_categories_json))


def _month_range(year, month, today, limited):
    start = date(year, month, 1)
    last = date(year, month, calendar.monthrange(year, month)[1])
    if limited and start.year == today.year and start.month == today.month:
        return start, min(last, today)
    return start, last


def _monthly_expense_rows(user_id, start, end):
    from app.ai.request_snapshot import get_request_snapshot

    snap = get_request_snapshot(user_id)
    if snap is not None:
        return snap.expense_rows(start, end)
    rows = (
        db.session.query(Expense.amount, Expense.category)
        .filter(
            Expense.user_id == user_id,
            Expense.date >= start,
            Expense.date <= end,
        )
        .all()
    )
    return [(q2(row.amount), row.category or "Others") for row in rows]


def _received_income(user_id, start, end):
    from app.ai.request_snapshot import get_request_snapshot

    snap = get_request_snapshot(user_id)
    if snap is not None:
        return snap.received_income_total(start, end)
    total = (
        db.session.query(db.func.coalesce(db.func.sum(Income.amount), 0))
        .filter(
            Income.user_id == user_id,
            Income.income_date >= start,
            Income.income_date <= end,
            Income.income_status == "received",
        )
        .scalar()
    )
    return q2(total)


def _debt_payments_total(user_id, start, end):
    from app.ai.request_snapshot import get_request_snapshot

    snap = get_request_snapshot(user_id)
    if snap is not None:
        return snap.debt_payments_total(start, end)
    total = (
        db.session.query(db.func.coalesce(db.func.sum(DebtPayment.amount), 0))
        .filter(
            DebtPayment.user_id == user_id,
            DebtPayment.payment_date >= start,
            DebtPayment.payment_date <= end,
        )
        .scalar()
    )
    return q2(total)


def monthly_debt_obligations(user_id):
    from app.ai.request_snapshot import get_request_snapshot

    snap = get_request_snapshot(user_id)
    debts = (
        snap.active_debts()
        if snap is not None
        else Debt.query.filter_by(user_id=user_id, status="active").all()
    )
    total = ZERO
    details = []
    for debt in debts:
        emi = q2(debt.emi_amount)
        minimum = q2(debt.minimum_payment)
        obligation = emi if emi > 0 else minimum if minimum > 0 else ZERO
        if obligation > 0:
            total += obligation
        details.append(
            {
                "debt_id": debt.id,
                "lender": debt.lender_name,
                "loan_type": debt.loan_type,
                "recorded_obligation": _money(obligation),
                "basis": "EMI" if emi > 0 else "minimum payment" if minimum > 0 else "not recorded",
            }
        )
    return q2(total), details


def _essential_monthly_expense(user_id, as_of_date, discretionary_set):
    """Average essential-category spend across up to 3 complete months with data."""

    month_start = date(as_of_date.year, as_of_date.month, 1)
    totals = []
    for offset in range(1, 4):
        key_start = add_months(month_start, -offset)
        last_day = calendar.monthrange(key_start.year, key_start.month)[1]
        start = date(key_start.year, key_start.month, 1)
        end = date(key_start.year, key_start.month, last_day)
        rows = _monthly_expense_rows(user_id, start, end)
        if not rows:
            continue
        essential = sum(
            (amount for amount, category in rows if category not in discretionary_set),
            ZERO,
        )
        totals.append(q2(essential))
    if not totals:
        return None
    return q2(sum(totals, ZERO) / Decimal(len(totals)))


def _savings_net_rows(user_id, end_date=None, emergency_only=False):
    from app.ai.request_snapshot import get_request_snapshot

    snap = get_request_snapshot(user_id)
    if snap is not None:
        return snap.savings_net_up_to(end_date=end_date, emergency_only=emergency_only)
    query = db.session.query(
        SavingsTransaction.amount,
        SavingsTransaction.transaction_type,
        SavingsGoal.goal_name,
    ).join(SavingsGoal, SavingsGoal.id == SavingsTransaction.goal_id).filter(
        SavingsTransaction.user_id == user_id
    )
    if end_date is not None:
        query = query.filter(SavingsTransaction.transaction_date <= end_date)
    net = ZERO
    has_emergency_goal = False
    any_goal = False
    for amount, tx_type, goal_name in query.all():
        lowered = (goal_name or "").lower()
        is_emergency = "emergency" in lowered or "contingency" in lowered
        any_goal = True
        if emergency_only and not is_emergency:
            continue
        if is_emergency:
            has_emergency_goal = True
        value = q2(amount)
        net += -value if tx_type == "withdrawal" else value
    return q2(max(net, ZERO)), has_emergency_goal, any_goal


def _payment_consistency(user_id, start, end, today):
    from app.ai.request_snapshot import get_request_snapshot

    snap = get_request_snapshot(user_id)
    reminders = (
        snap.reminders_between(start, end)
        if snap is not None
        else Reminder.query.filter(
            Reminder.user_id == user_id,
            Reminder.due_date >= start,
            Reminder.due_date <= end,
        ).all()
    )
    paid = 0
    missed = 0
    for reminder in reminders:
        if reminder.status == "paid":
            paid += 1
        elif reminder.status == "pending" and reminder.due_date < min(end, today):
            missed += 1
    if paid + missed == 0:
        return None, {"paid": paid, "overdue_pending": missed, "total_evaluated": 0}
    ratio = paid / (paid + missed)
    return ratio, {"paid": paid, "overdue_pending": missed, "total_evaluated": paid + missed}


def _budget_component(user_id, year, month, spent_total):
    from app.ai.request_snapshot import get_request_snapshot

    snap = get_request_snapshot(user_id)
    budgets = (
        snap.budgets_for_period(year, month)
        if snap is not None
        else Budget.query.filter_by(user_id=user_id, year=year, month=month).all()
    )
    if not budgets:
        return None, {"reason": "No budget configured for this month."}
    overall = next((b for b in budgets if b.category == ""), None)
    if overall is not None:
        budget_amount = q2(overall.amount)
        spent = spent_total
        scope = "overall"
    else:
        category_budgets = [b for b in budgets if b.category]
        budget_amount = q2(sum((q2(b.amount) for b in category_budgets), ZERO))
        categories = {b.category for b in category_budgets}
        rows = _monthly_expense_rows(
            user_id,
            date(year, month, 1),
            date(year, month, calendar.monthrange(year, month)[1]),
        )
        spent = q2(sum((q2(a) for a, c in rows if c in categories), ZERO))
        scope = "category_sum"
    if budget_amount <= 0:
        return None, {"reason": "Budget amount is zero.", "scope": scope}
    utilization = float(spent / budget_amount * 100)
    if utilization <= 80:
        points = 20.0
    elif utilization <= 100:
        points = 20.0 - (utilization - 80.0) / 20.0 * 8.0
    elif utilization <= 120:
        points = 12.0 - (utilization - 100.0) / 20.0 * 8.0
    else:
        points = 0.0
    points = round(max(0.0, min(20.0, points)), 2)
    return points, {
        "budget": _money(budget_amount),
        "spent": _money(spent),
        "utilization_percent": round(utilization, 2),
        "scope": scope,
        "formula": "<=80%: 20 pts; 80-100%: linear 20->12; 100-120%: linear 12->4; >120%: 0.",
    }


def _component(name, weight, points, status, fields, explanation):
    return {
        "name": name,
        "weight": weight,
        "points": round(points, 2) if points is not None else None,
        "max_points": weight,
        "status": status,
        "available": points is not None,
        "fields": fields,
        "explanation": explanation,
    }


def _compute_month(user_id, year, month, today, limited, discretionary_set):
    start, end = _month_range(year, month, today, limited)
    expense_rows = _monthly_expense_rows(user_id, start, end)
    expenses_total = q2(sum((amount for amount, _ in expense_rows), ZERO))
    income = _received_income(user_id, start, end)
    debt_paid = _debt_payments_total(user_id, start, end)
    obligations, obligation_details = monthly_debt_obligations(user_id)
    components = []

    # 1. Savings rate (25)
    if income > 0:
        available = q2(income - expenses_total - debt_paid)
        rate = float(available / income * 100)
        if rate >= 30:
            points = 25.0
        elif rate >= 0:
            points = 25.0 * (rate / 30.0)
        else:
            points = 0.0
        points = round(max(0.0, min(25.0, points)), 2)
        components.append(
            _component(
                "savings_rate",
                25,
                points,
                "available",
                {
                    "received_income": _money(income),
                    "expenses": _money(expenses_total),
                    "debt_payments": _money(debt_paid),
                    "available_tracked_savings": _money(available),
                    "savings_rate_percent": round(rate, 2),
                    "formula": "max(0, min(25, 25 * savings_rate / 30)); savings_rate = (received income - expenses - debt payments) / received income.",
                },
                f"Recorded received income {format_inr(income)} minus expenses "
                f"{format_inr(expenses_total)} and debt payments {format_inr(debt_paid)} "
                f"gives a tracked savings rate of {rate:.1f}%.",
            )
        )
    else:
        components.append(
            _component(
                "savings_rate",
                25,
                None,
                "missing_income",
                {
                    "received_income": _money(income),
                    "expenses": _money(expenses_total),
                    "debt_payments": _money(debt_paid),
                    "formula": "Requires received income > 0.",
                },
                "No received income was recorded in this period; missing income is not penalized.",
            )
        )

    # 2. Debt repayment burden (25)
    if obligations <= 0:
        components.append(
            _component(
                "debt_repayment_burden",
                25,
                25.0,
                "no_active_debt_obligation",
                {
                    "monthly_obligations": "0.00",
                    "obligations": obligation_details,
                    "formula": "No active recorded EMI/minimum obligations => full 25 points.",
                },
                "No active recorded debt repayment obligation is present.",
            )
        )
    elif income <= 0:
        components.append(
            _component(
                "debt_repayment_burden",
                25,
                None,
                "missing_income",
                {
                    "monthly_obligations": _money(obligations),
                    "obligations": obligation_details,
                    "formula": "Requires received income > 0.",
                },
                "Active debt obligations exist but no received income is recorded; missing income is not penalized.",
            )
        )
    else:
        burden = float(obligations / income * 100)
        if burden <= 10:
            points = 25.0
        elif burden <= 20:
            points = 25.0 - (burden - 10.0) / 10.0 * 5.0
        elif burden <= 35:
            points = 20.0 - (burden - 20.0) / 15.0 * 7.0
        elif burden <= 50:
            points = 13.0 - (burden - 35.0) / 15.0 * 7.0
        else:
            points = max(0.0, 6.0 - (burden - 50.0) / 50.0 * 6.0)
        points = round(max(0.0, min(25.0, points)), 2)
        components.append(
            _component(
                "debt_repayment_burden",
                25,
                points,
                "available",
                {
                    "monthly_obligations": _money(obligations),
                    "received_income": _money(income),
                    "burden_percent": round(burden, 2),
                    "obligations": obligation_details,
                    "formula": "<=10%: 25; 10-20%: 25->20; 20-35%: 20->13; 35-50%: 13->6; >50%: declines to 0.",
                },
                f"Recorded monthly debt obligations {format_inr(obligations)} are "
                f"{burden:.1f}% of received income {format_inr(income)}.",
            )
        )

    # 3. Budget adherence (20)
    budget_points, budget_fields = _budget_component(user_id, year, month, expenses_total)
    if budget_points is None:
        components.append(
            _component(
                "budget_adherence",
                20,
                None,
                "missing_budget",
                {**budget_fields, "formula": "Requires a configured positive budget."},
                budget_fields.get("reason", "No usable budget is configured."),
            )
        )
    else:
        components.append(
            _component(
                "budget_adherence",
                20,
                budget_points,
                "available",
                budget_fields,
                f"Spent {format_inr(budget_fields['spent'])} against "
                f"{format_inr(budget_fields['budget'])} "
                f"({budget_fields['utilization_percent']:.1f}%).",
            )
        )

    # 4. Emergency fund readiness (20)
    essential_monthly = _essential_monthly_expense(user_id, end, discretionary_set)
    emergency_saved, has_emergency_goal, _ = _savings_net_rows(
        user_id, end_date=end, emergency_only=True
    )
    if essential_monthly is None or essential_monthly <= 0:
        components.append(
            _component(
                "emergency_fund_readiness",
                20,
                None,
                "missing_essential_expense_history",
                {
                    "essential_monthly_expense": None,
                    "emergency_savings": _money(emergency_saved),
                    "formula": "Requires prior essential-category expense history.",
                },
                "Essential monthly spending history is insufficient to calculate emergency fund coverage.",
            )
        )
    elif not has_emergency_goal:
        components.append(
            _component(
                "emergency_fund_readiness",
                20,
                None,
                "no_emergency_goal",
                {
                    "essential_monthly_expense": _money(essential_monthly),
                    "emergency_savings": _money(emergency_saved),
                    "formula": "Requires a goal named with 'emergency' or 'contingency'.",
                },
                "No emergency-fund goal was identified; missing information is not penalized.",
            )
        )
    else:
        months_covered = float(emergency_saved / essential_monthly)
        if months_covered >= 6:
            points = 20.0
        elif months_covered >= 3:
            points = 15.0
        elif months_covered >= 1:
            points = 8.0
        elif emergency_saved > 0:
            points = 3.0
        else:
            points = 0.0
        components.append(
            _component(
                "emergency_fund_readiness",
                20,
                points,
                "available",
                {
                    "essential_monthly_expense": _money(essential_monthly),
                    "emergency_savings": _money(emergency_saved),
                    "months_covered": round(months_covered, 2),
                    "formula": ">=6 months: 20; >=3: 15; >=1: 8; >0: 3; 0: 0. Months = emergency savings / essential monthly expense.",
                },
                f"Emergency savings {format_inr(emergency_saved)} cover "
                f"{months_covered:.2f} month(s) of essential spending "
                f"{format_inr(essential_monthly)}.",
            )
        )

    # 5. Payment consistency (10)
    ratio, pay_fields = _payment_consistency(user_id, start, end, today)
    if ratio is None:
        components.append(
            _component(
                "payment_consistency",
                10,
                None,
                "no_payment_records",
                {
                    **pay_fields,
                    "formula": "Requires at least one paid or overdue-pending reminder in the period.",
                },
                "No reminder repayment history is available for this period.",
            )
        )
    else:
        points = round(ratio * 10.0, 2)
        components.append(
            _component(
                "payment_consistency",
                10,
                points,
                "available",
                {
                    **pay_fields,
                    "consistency_percent": round(ratio * 100, 2),
                    "formula": "10 * paid / (paid + overdue pending).",
                },
                f"{pay_fields['paid']} paid and {pay_fields['overdue_pending']} "
                f"overdue pending payment reminder(s) in the period.",
            )
        )

    available_weight = sum(c["weight"] for c in components if c["available"])
    earned = sum(c["points"] for c in components if c["available"])
    data_completeness = round(available_weight / 100.0 * 100.0, 1)
    essential_evidence = bool(
        expense_rows or income > 0 or debt_paid > 0 or obligations > 0 or Budget.query.filter_by(
            user_id=user_id, year=year, month=month
        ).first()
    )
    score = (
        round(earned / available_weight * 100.0, 1)
        if available_weight > 0 and essential_evidence
        else None
    )
    return {
        "year": year,
        "month": month,
        "period_start": start.isoformat(),
        "period_end": end.isoformat(),
        "score": score,
        "band": _band(score),
        "available_weight": available_weight,
        "points_earned": round(earned, 2),
        "data_completeness_percent": data_completeness,
        "essential_data_sufficient": essential_evidence,
        "components": components,
        "inputs": {
            "received_income": _money(income),
            "expenses": _money(expenses_total),
            "debt_payments": _money(debt_paid),
            "monthly_debt_obligations": _money(obligations),
        },
    }


def _factor_and_suggestions(month_data):
    factors = []
    suggestions = []
    for component in month_data["components"]:
        if not component["available"]:
            continue
        max_points = component["max_points"]
        ratio = component["points"] / max_points if max_points else 0
        if ratio >= 0.8:
            factors.append(
                {
                    "component": component["name"],
                    "impact": "positive",
                    "points": component["points"],
                    "detail": component["explanation"],
                }
            )
        elif ratio < 0.6:
            factors.append(
                {
                    "component": component["name"],
                    "impact": "negative",
                    "points": component["points"],
                    "detail": component["explanation"],
                }
            )
    by_name = {c["name"]: c for c in month_data["components"]}
    if by_name["savings_rate"]["available"] and by_name["savings_rate"]["points"] < 20:
        suggestions.append(
            "Increasing tracked monthly savings toward 30% of received income can improve the savings-rate component."
        )
    if by_name["debt_repayment_burden"]["available"] and by_name["debt_repayment_burden"]["points"] < 16:
        suggestions.append(
            "Reducing monthly debt obligations or increasing recorded income can lower the repayment burden."
        )
    if by_name["budget_adherence"]["available"] and by_name["budget_adherence"]["points"] < 16:
        suggestions.append(
            "Review discretionary categories and keep spending within the configured monthly budget."
        )
    if by_name["emergency_fund_readiness"]["available"] and by_name["emergency_fund_readiness"]["points"] < 15:
        suggestions.append(
            "Build emergency savings toward at least 3 months of recorded essential expenses."
        )
    if by_name["payment_consistency"]["available"] and by_name["payment_consistency"]["points"] < 8:
        suggestions.append(
            "Mark paid reminders promptly and address overdue pending reminders."
        )
    missing = [
        component["name"]
        for component in month_data["components"]
        if not component["available"]
    ]
    if missing:
        suggestions.append(
            "Add missing information to improve score completeness: "
            + ", ".join(item.replace("_", " ") for item in missing)
            + "."
        )
    return factors, suggestions


def financial_health_score(user_id, today=None, include_trend=True):
    today = today or today_ist()
    discretionary = _discretionary_categories(user_id)
    current = _compute_month(
        user_id, today.year, today.month, today, limited=True, discretionary_set=discretionary
    )
    factors, suggestions = _factor_and_suggestions(current)

    previous = None
    trend = []
    if include_trend:
        for offset in range(1, 7):
            target = add_months(date(today.year, today.month, 1), -offset)
            point = _compute_month(
                user_id,
                target.year,
                target.month,
                today,
                limited=False,
                discretionary_set=discretionary,
            )
            trend.append(
                {
                    "year": target.year,
                    "month": target.month,
                    "label": f"{target.year}-{target.month:02d}",
                    "score": point["score"],
                    "band": point["band"],
                }
            )
        trend.reverse()
        trend.append(
            {
                "year": today.year,
                "month": today.month,
                "label": f"{today.year}-{today.month:02d}",
                "score": current["score"],
                "band": current["band"],
                "partial": True,
            }
        )
        prev_point = (
            _compute_month(
                user_id,
                (date(today.year, today.month, 1) - timedelta(days=1)).year,
                (date(today.year, today.month, 1) - timedelta(days=1)).month,
                today,
                limited=False,
                discretionary_set=discretionary,
            )
            if len(trend) >= 2
            else None
        )
        previous = prev_point
    previous_score = previous["score"] if previous else None
    change = (
        round(current["score"] - previous_score, 1)
        if current["score"] is not None and previous_score is not None
        else None
    )
    return {
        **current,
        "calculation_version": CALCULATION_VERSION,
        "band": _band(current["score"]),
        "score_available": current["score"] is not None,
        "previous_month_score": previous_score,
        "previous_month_band": _band(previous_score),
        "score_change": change,
        "trend": trend,
        "factors": factors,
        "suggestions": suggestions,
        "disclaimer": DISCLAIMER,
        "formula_documentation": {
            "weights": WEIGHTS,
            "normalization": "Overall score = earned points / weights of available components * 100.",
            "bands": {
                "0-39": "Needs Attention",
                "40-59": "Developing",
                "60-74": "Balanced",
                "75-89": "Strong",
                "90-100": "Very Strong",
            },
            "missing_data": "Unavailable components are excluded rather than scored as zero.",
            "essential_data": "At least one expense, received income, debt payment, active obligation, or budget must exist.",
        },
    }
