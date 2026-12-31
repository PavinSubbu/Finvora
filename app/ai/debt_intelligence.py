"""Debt repayment intelligence built on existing Phase 9 calculations."""

import calendar
from collections import defaultdict
from datetime import date, timedelta
from decimal import Decimal, ROUND_HALF_UP

from app.ai.financial_context import format_inr
from app.ai.language_parser import today_ist
from app.ai.savings_intelligence import savings_intelligence
from app.utils.database import db
from app.models import Debt, DebtPayment
from app.services.planning import (
    ZERO,
    add_months,
    build_repayment_plan,
    debt_metrics,
    debt_outstanding,
    q2,
    q3,
)

TWO_PLACES = Decimal("0.01")
CALCULATION_VERSION = "10d.6-v1"
EXTRA_SCENARIOS = (
    Decimal("500"),
    Decimal("1000"),
    Decimal("2000"),
    Decimal("5000"),
)
ASSUMPTIONS = [
    "Uses recorded outstanding balances, annual interest rates, and EMI/minimum payments; missing payment terms are not invented.",
    "Interest is accrued monthly on the outstanding balance at the currently recorded annual rate; variable rate changes are not modelled.",
    "Snowball/Avalanche scenarios roll freed-up minimum payments into the next priority debt.",
    "No new borrowing, fees, taxes, or lender-specific charges are assumed unless a prepayment penalty is explicitly supplied.",
    "Credit-card revolving balances use recorded minimum payments; if payments do not cover monthly interest the plan reports negative amortization.",
    "Estimates are illustrative planning calculations and not a guarantee of lender outcomes.",
]


def _money(value):
    return f"{q2(value):.2f}"


def _debt_inputs(user_id, today):
    from app.ai.request_snapshot import get_request_snapshot

    snap = get_request_snapshot(user_id)
    if snap is not None:
        debts = sorted(
            snap.active_debts(),
            key=lambda d: (d.due_date, d.id),
        )
        payments = snap.debt_payments
    else:
        debts = (
            Debt.query.filter_by(user_id=user_id, status="active")
            .order_by(Debt.due_date.asc(), Debt.id.asc())
            .all()
        )
        payments = DebtPayment.query.filter_by(user_id=user_id).all()
    by_debt = defaultdict(list)
    for payment in payments:
        by_debt[payment.debt_id].append(payment)

    inputs = []
    details = []
    total_outstanding = ZERO
    total_original = ZERO
    total_opening = ZERO
    total_paid_principal = ZERO
    total_paid_interest = ZERO
    total_paid = ZERO
    monthly_obligations = ZERO
    overdue = []
    schedule = []
    for debt in debts:
        debt_payments = by_debt.get(debt.id, [])
        metrics = debt_metrics(debt, debt_payments, today=today)
        outstanding = metrics["outstanding"]
        if outstanding <= 0:
            continue
        emi = q2(debt.emi_amount)
        minimum = q2(debt.minimum_payment)
        min_payment = emi if emi > 0 else minimum
        rate = q3(debt.annual_interest_rate)
        total_outstanding += outstanding
        total_original += q2(debt.original_principal)
        total_opening += q2(debt.opening_outstanding_balance)
        total_paid_principal += metrics["principal_paid"]
        total_paid_interest += metrics["interest_paid"]
        total_paid += metrics["total_paid"]
        monthly_obligations += min_payment
        entry = {
            "id": debt.id,
            "name": debt.lender_name,
            "loan_type": debt.loan_type,
            "balance": outstanding,
            "annual_rate": rate,
            "min_payment": min_payment,
            "interest_method": debt.interest_method,
            "due_date": debt.due_date,
        }
        inputs.append(entry)
        details.append(
            {
                "debt_id": debt.id,
                "lender": debt.lender_name,
                "loan_type": debt.loan_type,
                "outstanding": _money(outstanding),
                "opening_balance": _money(metrics["opening_balance"]),
                "original_principal": _money(debt.original_principal),
                "annual_interest_rate": str(rate),
                "interest_method": debt.interest_method,
                "monthly_obligation": _money(min_payment),
                "obligation_basis": "EMI" if emi > 0 else "minimum payment" if minimum > 0 else "not recorded",
                "overdue": metrics["overdue"],
                "due_date": debt.due_date.isoformat(),
                "progress_percent": round(metrics["progress_percent"], 2),
                "principal_paid": _money(metrics["principal_paid"]),
                "interest_paid": _money(metrics["interest_paid"]),
                "remaining_installments_estimate": metrics["remaining_installments"],
            }
        )
        if metrics["overdue"]:
            overdue.append(
                {
                    "debt_id": debt.id,
                    "lender": debt.lender_name,
                    "loan_type": debt.loan_type,
                    "due_date": debt.due_date.isoformat(),
                    "days_overdue": (today - debt.due_date).days,
                    "outstanding": _money(outstanding),
                    "recorded_payment": _money(min_payment),
                }
            )
        if debt.due_date <= today + timedelta(days=45):
            schedule.append(
                {
                    "debt_id": debt.id,
                    "lender": debt.lender_name,
                    "loan_type": debt.loan_type,
                    "due_date": debt.due_date.isoformat(),
                    "amount": _money(min_payment),
                    "outstanding": _money(outstanding),
                    "overdue": debt.due_date < today,
                }
            )
    schedule.sort(key=lambda item: item["due_date"])
    return {
        "inputs": inputs,
        "details": details,
        "overdue": overdue,
        "upcoming_schedule": schedule,
        "total_outstanding": q2(total_outstanding),
        "total_original": q2(total_original),
        "total_opening": q2(total_opening),
        "total_paid_principal": q2(total_paid_principal),
        "total_paid_interest": q2(total_paid_interest),
        "total_paid": q2(total_paid),
        "monthly_obligations": q2(monthly_obligations),
    }


def _simulate_existing_schedule(inputs, today, max_months=600):
    """Pay each debt's own recorded installment independently (no rollover)."""

    if not inputs:
        return {
            "method": "existing",
            "method_label": "Existing recorded schedule",
            "months": 0,
            "debt_free_date": today,
            "total_interest": ZERO,
            "total_paid": ZERO,
            "order": [],
            "insufficient": False,
            "negative_amortization": False,
            "error": None,
            "schedule": [],
        }
    working = [
        {
            "id": item["id"],
            "name": item["name"],
            "balance": q2(item["balance"]),
            "rate": q3(item["annual_rate"]),
            "payment": q2(item["min_payment"]),
        }
        for item in inputs
    ]
    if any(item["payment"] <= 0 for item in working):
        return {
            "method": "existing",
            "method_label": "Existing recorded schedule",
            "months": None,
            "debt_free_date": None,
            "total_interest": None,
            "total_paid": None,
            "order": [item["name"] for item in working],
            "insufficient": True,
            "negative_amortization": True,
            "error": "One or more active debts have no recorded EMI or minimum payment; cannot estimate the existing schedule.",
            "schedule": [],
        }
    monthly_interest = sum(
        (q2(item["balance"] * item["rate"] / Decimal("1200")) for item in working),
        ZERO,
    )
    total_payment_pool = sum((item["payment"] for item in working), ZERO)
    if total_payment_pool <= monthly_interest:
        return {
            "method": "existing",
            "method_label": "Existing recorded schedule",
            "months": None,
            "debt_free_date": None,
            "total_interest": None,
            "total_paid": None,
            "order": [item["name"] for item in working],
            "insufficient": True,
            "negative_amortization": True,
            "error": "Recorded minimum payments do not cover accruing monthly interest (negative amortization).",
            "schedule": [],
        }
    months = 0
    total_interest = ZERO
    total_paid = ZERO
    schedule = []
    while any(item["balance"] > 0 for item in working) and months < max_months:
        months += 1
        month_interest = ZERO
        month_paid = ZERO
        for item in working:
            if item["balance"] <= 0:
                continue
            interest = q2(item["balance"] * item["rate"] / Decimal("1200"))
            item["balance"] = q2(item["balance"] + interest)
            pay = min(item["payment"], item["balance"])
            item["balance"] = q2(item["balance"] - pay)
            month_interest += interest
            month_paid += pay
        total_interest += month_interest
        total_paid += month_paid
        schedule.append(
            {
                "month": months,
                "date": add_months(today, months).isoformat(),
                "payment": _money(month_paid),
                "interest": _money(month_interest),
                "remaining_balance": _money(
                    sum((item["balance"] for item in working), ZERO)
                ),
            }
        )
    if any(item["balance"] > 0 for item in working):
        return {
            "method": "existing",
            "method_label": "Existing recorded schedule",
            "months": None,
            "debt_free_date": None,
            "total_interest": None,
            "total_paid": None,
            "order": [item["name"] for item in working],
            "insufficient": True,
            "negative_amortization": False,
            "error": "Existing recorded payments do not clear the debt within the 600-month simulation limit.",
            "schedule": schedule,
        }
    return {
        "method": "existing",
        "method_label": "Existing recorded schedule",
        "months": months,
        "debt_free_date": add_months(today, months),
        "total_interest": q2(total_interest),
        "total_paid": q2(total_paid),
        "order": [item["name"] for item in working],
        "insufficient": False,
        "negative_amortization": False,
        "error": None,
        "schedule": schedule,
    }


def _format_plan(plan, baseline, extra_monthly, penalty=ZERO):
    months = plan.get("months")
    baseline_months = baseline.get("months") if baseline else None
    months_saved = (
        baseline_months - months
        if baseline_months is not None and months is not None
        else None
    )
    total_interest = plan.get("total_interest")
    baseline_interest = baseline.get("total_interest") if baseline else None
    interest_saved = (
        q2(baseline_interest - total_interest)
        if baseline_interest is not None and total_interest is not None
        else None
    )
    total_paid = plan.get("total_paid")
    total_with_penalty = (
        q2(total_paid + penalty) if total_paid is not None else None
    )
    return {
        "method": plan.get("method"),
        "method_label": plan.get("method_label"),
        "extra_monthly": _money(extra_monthly),
        "months": months,
        "debt_free_date": plan.get("debt_free_date").isoformat()
        if plan.get("debt_free_date")
        else None,
        "months_saved_vs_existing": months_saved,
        "total_interest": _money(total_interest)
        if total_interest is not None
        else None,
        "interest_saved_vs_existing": _money(interest_saved)
        if interest_saved is not None
        else None,
        "total_estimated_repayment": _money(total_with_penalty)
        if total_with_penalty is not None
        else None,
        "prepayment_penalty_applied": _money(penalty),
        "order": plan.get("order", []),
        "monthly_payment_pool": _money(plan.get("monthly_budget", ZERO))
        if plan.get("monthly_budget") is not None
        else _money(
            sum((item.get("min_payment", ZERO) for item in []), ZERO)
        ),
        "insufficient": bool(plan.get("insufficient")),
        "negative_amortization": bool(plan.get("negative_amortization")),
        "error": plan.get("error"),
        "monthly_cash_flow_impact_due_to_extra": _money(extra_monthly),
        "schedule_preview": plan.get("schedule", [])[:6],
        "assumptions": plan.get("assumptions", ASSUMPTIONS),
    }


def debt_intelligence(
    user_id,
    today=None,
    extra_monthly=None,
    custom_extra_monthly=None,
    prepayment_penalty=ZERO,
    include_savings=True,
    savings_payload=None,
):
    today = today or today_ist()
    snapshot = _debt_inputs(user_id, today)
    inputs = snapshot["inputs"]
    obligations = snapshot["monthly_obligations"]
    base_plan_existing = _simulate_existing_schedule(inputs, today)
    snowball = build_repayment_plan(
        inputs, extra_monthly=ZERO, method="snowball", today=today
    )
    avalanche = build_repayment_plan(
        inputs, extra_monthly=ZERO, method="avalanche", today=today
    )
    penalty = q2(prepayment_penalty or ZERO)
    if penalty < 0:
        raise ValueError("Prepayment penalty cannot be negative.")

    if savings_payload is not None:
        savings = savings_payload
    else:
        savings = (
            savings_intelligence(user_id, today=today, include_trend=False)
            if include_savings
            else None
        )
    savings_capacity = (
        Decimal(savings["estimated_savings_capacity"]) if savings else None
    )
    average_income = (
        Decimal(savings["average_received_income"]) if savings else None
    )

    baseline_formatted = _format_plan(
        base_plan_existing, base_plan_existing, ZERO, penalty=ZERO
    )
    baseline_formatted["method"] = "existing"
    baseline_formatted["method_label"] = "Existing recorded schedule"
    baseline_formatted["monthly_payment_pool"] = _money(obligations)
    snowball_formatted = _format_plan(
        snowball, base_plan_existing, ZERO, penalty=penalty
    )
    avalanche_formatted = _format_plan(
        avalanche, base_plan_existing, ZERO, penalty=penalty
    )

    extra_list = list(EXTRA_SCENARIOS)
    if extra_monthly is not None:
        val = q2(extra_monthly)
        if val < 0:
            raise ValueError("Additional monthly repayment cannot be negative.")
        if val not in extra_list:
            extra_list.append(val)
    if custom_extra_monthly is not None:
        val = q2(custom_extra_monthly)
        if val < 0:
            raise ValueError("Additional monthly repayment cannot be negative.")
        if val not in extra_list:
            extra_list.append(val)
    extra_list.sort()

    additional_scenarios = []
    for extra in extra_list:
        plan = build_repayment_plan(
            inputs, extra_monthly=extra, method="avalanche", today=today
        )
        formatted = _format_plan(plan, base_plan_existing, extra, penalty=penalty)
        formatted["remaining_monthly_savings_capacity"] = (
            _money(savings_capacity - extra)
            if savings_capacity is not None
            else None
        )
        formatted["savings_capacity_sufficient"] = (
            savings_capacity >= extra if savings_capacity is not None else None
        )
        additional_scenarios.append(formatted)

    dti = None
    if average_income is not None and average_income > 0:
        dti = round(float(obligations / average_income * 100), 2)
    baseline_interest = base_plan_existing.get("total_interest")
    baseline_months = base_plan_existing.get("months")
    interest_burden = None
    if (
        baseline_interest is not None
        and baseline_months
        and average_income is not None
        and average_income > 0
    ):
        lifetime_income = average_income * Decimal(baseline_months)
        if lifetime_income > 0:
            interest_burden = round(float(baseline_interest / lifetime_income * 100), 2)

    debt_to_income_band = None
    if dti is not None:
        if dti <= 15:
            debt_to_income_band = "Low"
        elif dti <= 36:
            debt_to_income_band = "Moderate"
        elif dti <= 50:
            debt_to_income_band = "High"
        else:
            debt_to_income_band = "Very High"

    total_progress = (
        round(
            min(
                max(
                    float(
                        snapshot["total_paid_principal"]
                        / snapshot["total_opening"]
                        * 100
                    ),
                    0.0,
                ),
                100.0,
            ),
            2,
        )
        if snapshot["total_opening"] > 0
        else 0.0
    )

    return {
        "as_of_date": today.isoformat(),
        "calculation_version": CALCULATION_VERSION,
        "active_loan_count": len(inputs),
        "total_outstanding_principal": _money(snapshot["total_outstanding"]),
        "monthly_emi_obligations": _money(obligations),
        "total_original_principal": _money(snapshot["total_original"]),
        "total_principal_paid": _money(snapshot["total_paid_principal"]),
        "total_interest_paid": _money(snapshot["total_paid_interest"]),
        "total_amount_paid": _money(snapshot["total_paid"]),
        "repayment_progress_percent": total_progress,
        "debt_to_income_percent": dti,
        "debt_to_income_band": debt_to_income_band,
        "interest_burden_percent_of_estimated_income": interest_burden,
        "overdue_installments": snapshot["overdue"],
        "overdue_count": len(snapshot["overdue"]),
        "upcoming_repayment_schedule": snapshot["upcoming_schedule"],
        "debts": snapshot["details"],
        "baseline_existing_schedule": baseline_formatted,
        "comparison": {
            "existing": baseline_formatted,
            "snowball": snowball_formatted,
            "avalanche": avalanche_formatted,
            "additional_monthly_scenarios": additional_scenarios,
        },
        "selected_extra_monthly_scenario": next(
            (
                item
                for item in additional_scenarios
                if extra_monthly is not None
                and Decimal(item["extra_monthly"]) == q2(extra_monthly)
            ),
            None,
        ),
        "savings_capacity": _money(savings_capacity)
        if savings_capacity is not None
        else None,
        "priority_recommendation": (
            "Avalanche targets the highest recorded interest rate first; Snowball targets the smallest balance first. "
            "Compare both simulated outcomes above; no payment is initiated automatically."
            if inputs
            else "No active outstanding debt is recorded."
        ),
        "assumptions": ASSUMPTIONS,
        "note": "No additional borrowing, speculative trading, guaranteed returns, or automatic payments are suggested or performed.",
    }
