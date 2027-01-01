"""Personalized savings capacity, goal and emergency-fund intelligence."""

import calendar
import math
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
from app.ai.financial_health import monthly_debt_obligations
from app.models import (
    AIAlertPreference,
    DebtPayment,
    Expense,
    Income,
    SavingsGoal,
    SavingsTransaction,
)
from app.services.planning import ZERO, add_months, q2, savings_goal_metrics

TWO_PLACES = Decimal("0.01")
CALCULATION_VERSION = "10d.5-v1"
EMERGENCY_TARGETS = (1, 3, 6, 12)


def _money(value):
    return f"{q2(value):.2f}"


def _num(value):
    return float(q2(value)) if value is not None else None


def _discretionary_set(user_id):
    from app.ai.request_snapshot import get_request_snapshot

    snap = get_request_snapshot(user_id)
    pref = (
        snap.alert_preference
        if snap is not None
        else AIAlertPreference.query.filter_by(user_id=user_id).first()
    )
    if pref is None:
        return set(DEFAULT_DISCRETIONARY_CATEGORIES)
    return set(parse_discretionary_categories(pref.discretionary_categories_json))


def _month_bounds(year, month, today=None):
    start = date(year, month, 1)
    end = date(year, month, calendar.monthrange(year, month)[1])
    partial = False
    if today is not None and start.year == today.year and start.month == today.month:
        end = min(end, today)
        partial = True
    return start, end, partial


def _month_metrics(user_id, year, month, today, discretionary_set, limited=True):
    from app.ai.request_snapshot import get_request_snapshot

    start, end, partial = _month_bounds(year, month, today if limited else None)
    snap = get_request_snapshot(user_id)
    if snap is not None:
        income = snap.received_income_total(start, end)
        expense_rows = snap.expense_rows(start, end)
        debt_paid = snap.debt_payments_total(start, end)
        contributions, withdrawals = snap.savings_flows_between(start, end)
    else:
        income = q2(
            db.session.query(db.func.coalesce(db.func.sum(Income.amount), 0))
            .filter(
                Income.user_id == user_id,
                Income.income_date >= start,
                Income.income_date <= end,
                Income.income_status == "received",
            )
            .scalar()
        )
        expense_rows = (
            db.session.query(Expense.amount, Expense.category)
            .filter(
                Expense.user_id == user_id,
                Expense.date >= start,
                Expense.date <= end,
            )
            .all()
        )
        debt_paid = q2(
            db.session.query(db.func.coalesce(db.func.sum(DebtPayment.amount), 0))
            .filter(
                DebtPayment.user_id == user_id,
                DebtPayment.payment_date >= start,
                DebtPayment.payment_date <= end,
            )
            .scalar()
        )
        savings_rows = (
            db.session.query(SavingsTransaction.amount, SavingsTransaction.transaction_type)
            .filter(
                SavingsTransaction.user_id == user_id,
                SavingsTransaction.transaction_date >= start,
                SavingsTransaction.transaction_date <= end,
            )
            .all()
        )
        contributions = q2(
            sum(
                (q2(a) for a, t in savings_rows if t == "contribution"),
                ZERO,
            )
        )
        withdrawals = q2(
            sum((q2(a) for a, t in savings_rows if t == "withdrawal"), ZERO)
        )
    expenses = q2(sum((q2(a) for a, _ in expense_rows), ZERO))
    discretionary = q2(
        sum((q2(a) for a, c in expense_rows if (c or "Others") in discretionary_set), ZERO)
    )
    essential = q2(expenses - discretionary)
    net_savings = q2(contributions - withdrawals)
    recorded_cash_flow = q2(income - expenses - debt_paid)
    savings_rate = round(float(recorded_cash_flow / income * 100), 2) if income > 0 else None
    return {
        "year": year,
        "month": month,
        "label": f"{year}-{month:02d}",
        "period_start": start.isoformat(),
        "period_end": end.isoformat(),
        "partial": partial,
        "received_income": _money(income),
        "expenses": _money(expenses),
        "essential_expenses": _money(essential),
        "discretionary_expenses": _money(discretionary),
        "debt_payments": _money(debt_paid),
        "recorded_cash_flow": _money(recorded_cash_flow),
        "savings_contributions": _money(contributions),
        "savings_withdrawals": _money(withdrawals),
        "net_savings_contributions": _money(net_savings),
        "savings_rate_percent": savings_rate,
        "_income": income,
        "_expenses": expenses,
        "_debt_paid": debt_paid,
        "_cash_flow": recorded_cash_flow,
        "_contributions": contributions,
        "_net_savings": net_savings,
        "_essential": essential,
        "_discretionary": discretionary,
    }


def _avg(values):
    values = [v for v in values if v is not None]
    if not values:
        return None
    return q2(sum((q2(v) for v in values), ZERO) / Decimal(len(values)))


def _goal_completion_months(remaining, monthly):
    if remaining <= 0:
        return 0
    if monthly is None or monthly <= 0:
        return None
    return max(1, int(math.ceil(float(remaining / monthly))))


def savings_intelligence(user_id, today=None, include_trend=True):
    today = today or today_ist()
    discretionary_set = _discretionary_set(user_id)
    month_start = date(today.year, today.month, 1)
    months = []
    for offset in range(0, 6):
        target = add_months(month_start, -offset)
        months.append(_month_metrics(user_id, target.year, target.month, today, discretionary_set))
    months.reverse()
    current = months[-1]
    complete = [m for m in months[:-1] if not m["partial"]]

    # Use up to 3 most recent months that have income or expenses as capacity basis.
    basis_months = [m for m in reversed(complete) if m["_income"] > 0 or m["_expenses"] > 0][:3]
    if not basis_months and (current["_income"] > 0 or current["_expenses"] > 0):
        basis_months = [current]
    basis_note = None
    if complete:
        basis_dates = [f"{m['year']}-{m['month']:02d}" for m in basis_months]
    else:
        basis_note = "Only current partial month data is available; capacity is an early estimate."
        basis_dates = [f"{m['year']}-{m['month']:02d}" for m in basis_months]

    avg_income = _avg([m["_income"] for m in basis_months]) or ZERO
    avg_expenses = _avg([m["_expenses"] for m in basis_months]) or ZERO
    avg_essential = _avg([m["_essential"] for m in basis_months]) or ZERO
    avg_discretionary = _avg([m["_discretionary"] for m in basis_months]) or ZERO
    avg_debt_paid = _avg([m["_debt_paid"] for m in basis_months])
    obligations, obligation_details = monthly_debt_obligations(user_id)
    debt_commitment = max(avg_debt_paid or ZERO, obligations)
    existing_contributions = _avg([m["_contributions"] for m in basis_months]) or ZERO

    estimated_capacity = q2(avg_income - avg_expenses - debt_commitment)
    # Never assume all remaining tracked income is available for savings.
    remaining_cash_flow = q2(estimated_capacity - existing_contributions)
    savings_rate = (
        round(float(estimated_capacity / avg_income * 100), 2)
        if avg_income > 0
        else None
    )
    data_complete = bool(basis_months) and avg_income > 0
    capacity_note = None
    if not basis_months:
        capacity_note = "No income or expense history is available to estimate savings capacity."
    elif avg_income <= 0:
        capacity_note = "No received income is recorded in the basis months; capacity is not assumed."
    elif estimated_capacity < 0:
        capacity_note = "Recorded expenses and debt commitments exceed recorded received income; estimated capacity is negative."
    if basis_note and not capacity_note:
        capacity_note = basis_note

    # Savings trend (completed months plus current partial).
    trend = [
        {
            "year": m["year"],
            "month": m["month"],
            "label": m["label"],
            "partial": m["partial"],
            "recorded_cash_flow": m["recorded_cash_flow"],
            "savings_contributions": m["savings_contributions"],
            "net_savings": m["net_savings_contributions"],
            "savings_rate_percent": m["savings_rate_percent"],
        }
        for m in months
    ]

    # Goals and contributions.
    from app.ai.request_snapshot import get_request_snapshot

    snap = get_request_snapshot(user_id)
    if snap is not None:
        goals = [g for g in snap.savings_goals if g.status == "active"]
        all_transactions = snap.savings_transactions_full
    else:
        goals = SavingsGoal.query.filter_by(user_id=user_id, status="active").order_by(
            SavingsGoal.priority.asc(), SavingsGoal.id.asc()
        ).all()
        all_transactions = SavingsTransaction.query.filter_by(user_id=user_id).all()
    tx_by_goal = defaultdict(list)
    for tx in all_transactions:
        tx_by_goal[tx.goal_id].append(tx)

    goal_payload = []
    emergency_saved = ZERO
    emergency_goal_identified = False
    total_saved_all_goals = ZERO
    for goal in goals:
        txs = tx_by_goal.get(goal.id, [])
        metrics = savings_goal_metrics(goal, txs, today=today)
        total_saved_all_goals += metrics["saved"]
        lowered = (goal.goal_name or "").lower()
        if "emergency" in lowered or "contingency" in lowered:
            emergency_goal_identified = True
            emergency_saved += metrics["saved"]

        # Average monthly contribution to this goal over last up to 3 complete months.
        cutoff_candidates = []
        for m in basis_months:
            month_start_d = date(m["year"], m["month"], 1)
            cutoff_candidates.append(month_start_d)
        contributions_per_month = []
        for m in basis_months:
            start = date(m["year"], m["month"], 1)
            end = date(m["year"], m["month"], calendar.monthrange(m["year"], m["month"])[1])
            net = ZERO
            for tx in txs:
                if start <= tx.transaction_date <= end:
                    val = q2(tx.amount)
                    net += -val if tx.transaction_type == "withdrawal" else val
            contributions_per_month.append(net)
        avg_goal_contrib = _avg(contributions_per_month) or ZERO
        months_at_current = _goal_completion_months(metrics["remaining"], avg_goal_contrib)
        months_at_capacity = (
            _goal_completion_months(metrics["remaining"], max(estimated_capacity, ZERO))
            if estimated_capacity > 0
            else None
        )
        projected_date_current = (
            add_months(today, months_at_current).isoformat()
            if months_at_current is not None
            else None
        )
        projected_date_capacity = (
            add_months(today, months_at_capacity).isoformat()
            if months_at_capacity is not None
            else None
        )
        required_monthly = metrics["required_monthly"]
        if required_monthly is None and metrics["remaining"] > 0:
            required_monthly = None  # no target date -> do not invent a deadline
        goal_payload.append(
            {
                "goal_id": goal.id,
                "goal_name": goal.goal_name,
                "priority": goal.priority,
                "target_amount": _money(metrics["target"]),
                "saved": _money(metrics["saved"]),
                "remaining": _money(metrics["remaining"]),
                "completion_percent": float(metrics["completion_pct"]),
                "target_date": goal.target_date.isoformat() if goal.target_date else None,
                "required_monthly_contribution": _money(required_monthly)
                if required_monthly is not None
                else None,
                "average_monthly_contribution": _money(avg_goal_contrib),
                "estimated_completion_with_current_contributions": projected_date_current,
                "months_with_current_contributions": months_at_current,
                "estimated_completion_if_capacity_allocated": projected_date_capacity,
                "months_if_capacity_allocated": months_at_capacity,
                "status": metrics["status_label"],
                "on_track_for_target_date": (
                    bool(
                        goal.target_date
                        and projected_date_current
                        and date.fromisoformat(projected_date_current) <= goal.target_date
                    )
                    if goal.target_date
                    else None
                ),
            }
        )

    # Emergency fund targets.
    essential_for_target = avg_essential if avg_essential > 0 else None
    emergency_targets = []
    for target_months in EMERGENCY_TARGETS:
        if essential_for_target is None:
            emergency_targets.append(
                {
                    "months": target_months,
                    "target_amount": None,
                    "current_saved": _money(emergency_saved),
                    "gap": None,
                    "progress_percent": None,
                    "note": "Essential expense history is insufficient.",
                }
            )
            continue
        target_amount = q2(essential_for_target * Decimal(target_months))
        gap = q2(max(target_amount - emergency_saved, ZERO))
        progress = round(
            min(max(float(emergency_saved / target_amount * 100), 0.0), 100.0), 2
        ) if target_amount > 0 else 0.0
        emergency_targets.append(
            {
                "months": target_months,
                "target_amount": _money(target_amount),
                "current_saved": _money(emergency_saved),
                "gap": _money(gap),
                "progress_percent": progress,
            }
        )
    months_covered = (
        round(float(emergency_saved / essential_for_target), 2)
        if essential_for_target and essential_for_target > 0
        else None
    )

    # Configurable scenarios.
    def _scenario(label, extra_monthly, remaining_flow, basis):
        new_monthly_savings = q2((estimated_capacity if estimated_capacity > 0 else ZERO) + extra_monthly)
        annual = q2(new_monthly_savings * Decimal(12))
        goal_impacts = []
        for goal in goal_payload:
            remaining = Decimal(goal["remaining"])
            baseline_months = _goal_completion_months(remaining, max(estimated_capacity, ZERO)) if estimated_capacity > 0 else None
            new_months = _goal_completion_months(remaining, new_monthly_savings) if new_monthly_savings > 0 else None
            goal_impacts.append(
                {
                    "goal_id": goal["goal_id"],
                    "goal_name": goal["goal_name"],
                    "baseline_months": baseline_months,
                    "scenario_months": new_months,
                    "months_saved": (
                        baseline_months - new_months
                        if baseline_months is not None and new_months is not None
                        else None
                    ),
                    "scenario_completion_date": add_months(today, new_months).isoformat()
                    if new_months is not None
                    else None,
                }
            )
        return {
            "label": label,
            "monthly_change": _money(extra_monthly),
            "estimated_monthly_savings": _money(new_monthly_savings),
            "estimated_annual_savings": _money(annual),
            "remaining_monthly_cash_flow": _money(remaining_flow),
            "goal_impacts": goal_impacts,
            "basis": basis,
            "disclaimer": "Illustrative scenario using recorded history; not a guarantee of future savings.",
        }

    scenarios = []
    for pct in (5, 10, 15):
        reduction = q2(avg_discretionary * Decimal(pct) / Decimal(100))
        scenarios.append(
            _scenario(
                f"Reduce discretionary spending by {pct}%",
                reduction,
                q2(remaining_cash_flow + reduction),
                f"{pct}% of average monthly discretionary spending {format_inr(avg_discretionary)} in basis months.",
            )
        )
    for amount in (Decimal("500"), Decimal("1000")):
        scenarios.append(
            _scenario(
                f"Increase savings contributions by {format_inr(amount)}",
                amount,
                q2(remaining_cash_flow - amount),
                "Assumes the additional contribution is funded from recorded remaining monthly cash flow; may require spending adjustment if cash flow is insufficient.",
            )
        )
    return {
        "as_of_date": today.isoformat(),
        "calculation_version": CALCULATION_VERSION,
        "basis_months": basis_dates,
        "data_complete": data_complete,
        "estimated_savings_capacity": _money(estimated_capacity),
        "estimated_savings_capacity_negative": estimated_capacity < 0,
        "savings_rate_percent": savings_rate,
        "existing_monthly_savings_contributions": _money(existing_contributions),
        "recorded_monthly_cash_flow": _money(remaining_cash_flow),
        "average_received_income": _money(avg_income),
        "average_expenses": _money(avg_expenses),
        "average_essential_expenses": _money(avg_essential),
        "average_discretionary_expenses": _money(avg_discretionary),
        "monthly_debt_commitment": _money(debt_commitment),
        "debt_obligations": obligation_details,
        "capacity_note": capacity_note,
        "savings_trend": trend,
        "goals": goal_payload,
        "total_saved_all_goals": _money(total_saved_all_goals),
        "emergency_fund": {
            "emergency_goal_identified": emergency_goal_identified,
            "emergency_saved": _money(emergency_saved),
            "essential_monthly_expense": _money(essential_for_target)
            if essential_for_target is not None
            else None,
            "months_covered": months_covered,
            "targets": emergency_targets,
            "note": (
                "Emergency-fund savings include only goals named with 'emergency' or 'contingency'."
                if emergency_goal_identified
                else "No emergency/contingency named goal was found; emergency savings treated as zero until a goal is created."
            ),
        },
        "scenarios": scenarios,
        "assumptions": [
            "Savings capacity uses up to 3 recent basis months with income/expense data.",
            "Monthly debt commitment uses the larger of average recorded debt payments and active recorded EMI/minimum obligations.",
            "Existing recorded savings contributions reduce remaining unallocated tracked cash flow.",
            "All results are estimates from tracked data and do not guarantee outcomes.",
        ],
    }
