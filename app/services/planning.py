"""Phase 9 financial calculations: EMI, savings, debt, planner, date helpers.

All monetary arithmetic uses Decimal with explicit rounding. Functions here are
pure (no database access) so they can be verified independently in tests.
"""

import calendar
import math
from datetime import date, timedelta
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP, localcontext

TWO_PLACES = Decimal("0.01")
THREE_PLACES = Decimal("0.001")
ZERO = Decimal("0.00")
MAX_MONEY = Decimal("1000000000.00")
MAX_TENURE_MONTHS = 600
MAX_RATE = Decimal("100.000")


def q2(value):
    if value is None:
        return ZERO
    if not isinstance(value, Decimal):
        try:
            value = Decimal(str(value))
        except (InvalidOperation, ValueError):
            value = ZERO
    return value.quantize(TWO_PLACES, rounding=ROUND_HALF_UP)


def q3(value):
    if value is None:
        return Decimal("0.000")
    if not isinstance(value, Decimal):
        try:
            value = Decimal(str(value))
        except (InvalidOperation, ValueError):
            value = Decimal("0.000")
    return value.quantize(THREE_PLACES, rounding=ROUND_HALF_UP)


def to_decimal(value):
    if value is None:
        return ZERO
    if isinstance(value, Decimal):
        return value
    try:
        return Decimal(str(value))
    except (InvalidOperation, ValueError):
        return ZERO


def parse_money(raw_value, allow_zero=False):
    """Parse a form money value. Returns (Decimal | None, error | None)."""
    text = (raw_value or "").strip().replace(",", "").replace("₹", "")
    if not text:
        return None, "Amount is required."
    if len(text) > 20:
        return None, "Amount is too large."
    try:
        dec = Decimal(text)
    except InvalidOperation:
        return None, "Please enter a valid numeric amount."
    if not dec.is_finite():
        return None, "Please enter a valid numeric amount."
    if dec < 0:
        return None, "Amount cannot be negative."
    if dec == 0 and not allow_zero:
        return None, "Amount must be greater than zero."
    if dec > MAX_MONEY:
        return None, "Amount must be 1,000,000,000 or less."
    if dec.as_tuple().exponent < -2:
        return None, "Use at most two decimal places."
    return q2(dec), None


def parse_rate(raw_value, allow_zero=True):
    text = (raw_value or "").strip().replace("%", "")
    if not text:
        return Decimal("0.000"), None
    if len(text) > 10:
        return None, "Interest rate is too large."
    try:
        dec = Decimal(text)
    except InvalidOperation:
        return None, "Please enter a valid interest rate."
    if not dec.is_finite():
        return None, "Please enter a valid interest rate."
    if dec < 0:
        return None, "Interest rate cannot be negative."
    if dec > MAX_RATE:
        return None, "Interest rate must be 100% or less."
    if dec.as_tuple().exponent < -3:
        return None, "Use at most three decimal places for the rate."
    return q3(dec), None


def add_months(target_date, months):
    """Add calendar months, clamping day to the last day of the target month."""
    if target_date is None:
        return None
    total = target_date.year * 12 + (target_date.month - 1) + int(months)
    year, zero_month = divmod(total, 12)
    month = zero_month + 1
    day = min(target_date.day, calendar.monthrange(year, month)[1])
    return date(year, month, day)


def advance_frequency(target_date, frequency):
    """Advance a date by a recurring frequency."""
    if frequency == "weekly":
        return target_date + timedelta(days=7)
    if frequency == "monthly":
        return add_months(target_date, 1)
    if frequency == "quarterly":
        return add_months(target_date, 3)
    if frequency == "yearly":
        return add_months(target_date, 12)
    return add_months(target_date, 1)


def iter_recurring_dates(start_date, frequency, end_date=None, through_date=None, limit=240):
    """Yield due dates for a recurring schedule, newest-safe and bounded.

    Monthly/quarterly/yearly dates preserve the original day-of-month anchor
    (clamping only in shorter months), so a schedule starting on Jan 31 yields
    Feb 28, Mar 31, Apr 30 instead of drifting permanently to the 28th.
    """
    if start_date is None:
        return
    horizon = through_date
    if end_date is not None and (horizon is None or end_date < horizon):
        horizon = end_date
    if horizon is None:
        horizon = start_date
    step = 0
    while step < limit:
        if frequency == "weekly":
            current = start_date + timedelta(days=7 * step)
        elif frequency == "monthly":
            current = add_months(start_date, step)
        elif frequency == "quarterly":
            current = add_months(start_date, 3 * step)
        elif frequency == "yearly":
            current = add_months(start_date, 12 * step)
        else:
            current = add_months(start_date, step)
        if current > horizon or (end_date is not None and current > end_date):
            break
        yield current
        step += 1


def financial_year_for(target_date):
    """Indian financial year (April-March) starting year for a date."""
    if target_date.month >= 4:
        return target_date.year
    return target_date.year - 1


def financial_year_bounds(fy_start_year):
    """Return inclusive (start_date, end_date) for an Indian financial year."""
    return date(fy_start_year, 4, 1), date(fy_start_year + 1, 3, 31)


def shift_month(year, month, offset):
    total = year * 12 + (month - 1) + offset
    new_year, zero_month = divmod(total, 12)
    return new_year, zero_month + 1


def parse_analytics_filters(args, today=None):
    """Parse analytics period presets and date range filters.

    Supported periods: current_month, previous_month, last_3_months,
    last_6_months, last_12_months, current_fy, custom. Returns
    (filters, warnings); invalid input falls back safely.
    """
    today = today or date.today()
    period = (args.get("period") or "current_month").strip().lower()
    allowed = {
        "current_month",
        "previous_month",
        "last_3_months",
        "last_6_months",
        "last_12_months",
        "current_fy",
        "custom",
    }
    warnings = []
    if period not in allowed:
        warnings.append("Invalid period filter ignored.")
        period = "current_month"

    start_date = None
    end_date = None
    raw_start = (args.get("start_date") or "").strip()
    raw_end = (args.get("end_date") or "").strip()

    def month_bounds(year, month):
        last = calendar.monthrange(year, month)[1]
        return date(year, month, 1), date(year, month, last)

    if period == "current_month":
        start_date, end_date = month_bounds(today.year, today.month)
    elif period == "previous_month":
        py, pm = shift_month(today.year, today.month, -1)
        start_date, end_date = month_bounds(py, pm)
    elif period in {"last_3_months", "last_6_months", "last_12_months"}:
        count = {"last_3_months": 3, "last_6_months": 6, "last_12_months": 12}[period]
        sy, sm = shift_month(today.year, today.month, -(count - 1))
        start_date = date(sy, sm, 1)
        end_date = today
    elif period == "current_fy":
        start_date, end_date = financial_year_bounds(financial_year_for(today))
    elif period == "custom":
        if raw_start:
            try:
                start_date = date.fromisoformat(raw_start)
            except ValueError:
                warnings.append("Invalid start date ignored. Use YYYY-MM-DD.")
                raw_start = ""
        if raw_end:
            try:
                end_date = date.fromisoformat(raw_end)
            except ValueError:
                warnings.append("Invalid end date ignored. Use YYYY-MM-DD.")
                raw_end = ""
        if start_date and end_date and start_date > end_date:
            warnings.append("Start date cannot be after end date; range was cleared.")
            start_date = None
            end_date = None
            raw_start = raw_end = ""

    labels = {
        "current_month": "Current Month",
        "previous_month": "Previous Month",
        "last_3_months": "Last 3 Months",
        "last_6_months": "Last 6 Months",
        "last_12_months": "Last 12 Months",
        "current_fy": "Current Financial Year (Apr-Mar)",
        "custom": "Custom Range",
    }
    return {
        "period": period,
        "period_label": labels[period],
        "start_date": start_date,
        "end_date": end_date,
        "raw_start": raw_start,
        "raw_end": raw_end,
    }, warnings


def calculate_emi(principal, annual_rate, tenure_months, start_date=None):
    """Calculate reducing-balance EMI and amortization schedule.

    Uses EMI = P * r * (1+r)^n / ((1+r)^n - 1), where r = annual_rate / 1200.
    Zero-interest loans use P / n. The final installment is adjusted to clear
    the remaining balance exactly (with consistent 2-decimal rounding).
    """
    principal = q2(principal)
    annual_rate = q3(annual_rate)
    tenure_months = int(tenure_months)
    if principal <= 0:
        raise ValueError("Principal must be greater than zero.")
    if tenure_months < 1 or tenure_months > MAX_TENURE_MONTHS:
        raise ValueError(f"Tenure must be between 1 and {MAX_TENURE_MONTHS} months.")
    if annual_rate < 0 or annual_rate > MAX_RATE:
        raise ValueError("Interest rate must be between 0% and 100%.")

    zero_interest = annual_rate == 0
    with localcontext() as ctx:
        ctx.prec = 50
        if zero_interest:
            monthly_emi = (principal / Decimal(tenure_months)).quantize(
                TWO_PLACES, rounding=ROUND_HALF_UP
            )
            daily_rate = Decimal("0")
        else:
            monthly_rate = annual_rate / Decimal("1200")
            factor = (Decimal(1) + monthly_rate) ** tenure_months
            monthly_emi = (
                principal * monthly_rate * factor / (factor - Decimal(1))
            ).quantize(TWO_PLACES, rounding=ROUND_HALF_UP)
            daily_rate = monthly_rate

    schedule = []
    opening = principal
    total_interest = ZERO
    total_principal = ZERO
    total_payment = ZERO
    for period in range(1, tenure_months + 1):
        interest = (
            (opening * daily_rate).quantize(TWO_PLACES, rounding=ROUND_HALF_UP)
            if not zero_interest
            else ZERO
        )
        if period == tenure_months:
            principal_component = opening
            payment = (principal_component + interest).quantize(
                TWO_PLACES, rounding=ROUND_HALF_UP
            )
            closing = ZERO
        else:
            principal_component = (monthly_emi - interest).quantize(
                TWO_PLACES, rounding=ROUND_HALF_UP
            )
            if principal_component < 0:
                principal_component = ZERO
            if principal_component > opening:
                principal_component = opening
            payment = (principal_component + interest).quantize(
                TWO_PLACES, rounding=ROUND_HALF_UP
            )
            closing = (opening - principal_component).quantize(
                TWO_PLACES, rounding=ROUND_HALF_UP
            )
        due_date = add_months(start_date, period) if start_date else None
        schedule.append(
            {
                "period": period,
                "due_date": due_date,
                "opening_balance": opening,
                "principal_component": principal_component,
                "interest_component": interest,
                "payment": payment,
                "closing_balance": closing,
            }
        )
        total_interest += interest
        total_principal += principal_component
        total_payment += payment
        opening = closing
        if closing == 0 and period < tenure_months:
            # Guard against extremely low rates causing early clearing by rounding.
            pass

    return {
        "principal": principal,
        "annual_interest_rate": annual_rate,
        "tenure_months": tenure_months,
        "monthly_emi": monthly_emi,
        "total_interest": q2(total_interest),
        "total_principal": q2(total_principal),
        "total_payment": q2(total_payment),
        "zero_interest": zero_interest,
        "start_date": start_date,
        "first_due_date": schedule[0]["due_date"] if schedule else None,
        "completion_date": schedule[-1]["due_date"] if schedule else None,
        "schedule": schedule,
    }


def savings_goal_metrics(goal, transactions, today=None):
    """Compute saved balance, completion, required monthly saving, ETA."""
    today = today or date.today()
    target = q2(goal.target_amount)
    saved = ZERO
    contribution_total = ZERO
    withdrawal_total = ZERO
    tx_list = []
    for tx in transactions:
        amount = q2(tx.amount)
        if tx.transaction_type == "withdrawal":
            saved -= amount
            withdrawal_total += amount
        else:
            saved += amount
            contribution_total += amount
        tx_list.append(tx)
    saved = q2(saved)
    if saved < 0:
        saved = ZERO
    remaining = q2(max(target - saved, ZERO))
    raw_pct = (saved / target * Decimal("100")) if target > 0 else ZERO
    completion_pct = raw_pct.quantize(Decimal("0.1"), rounding=ROUND_HALF_UP)
    progress_percent = float(min(max(raw_pct, ZERO), Decimal("100")))

    if saved >= target and target > 0:
        status_label = "Completed"
    elif goal.status == "archived":
        status_label = "Archived"
    else:
        status_label = "Active"

    required_monthly = None
    months_to_target = None
    if goal.target_date and remaining > 0:
        months_to_target = max(
            1,
            (goal.target_date.year - today.year) * 12
            + (goal.target_date.month - today.month)
            + (1 if goal.target_date.day > today.day else 0),
        )
        required_monthly = (remaining / Decimal(months_to_target)).quantize(
            TWO_PLACES, rounding=ROUND_HALF_UP
        )

    estimated_completion = None
    if remaining == 0 and target > 0:
        dated = [tx.transaction_date for tx in tx_list if tx.transaction_date]
        estimated_completion = max(dated) if dated else today
    elif tx_list:
        net_total = contribution_total - withdrawal_total
        dated = [tx.transaction_date for tx in tx_list if tx.transaction_date]
        if net_total > 0 and dated:
            first = min(dated)
            months_active = max(
                1,
                (today.year - first.year) * 12
                + (today.month - first.month)
                + 1,
            )
            months_active = min(months_active, 60)
            avg_monthly = net_total / Decimal(months_active)
            if avg_monthly > 0:
                months_needed = int(
                    math.ceil(float(remaining / avg_monthly))
                )
                months_needed = max(1, months_needed)
                estimated_completion = add_months(today, months_needed)

    return {
        "target": target,
        "saved": saved,
        "remaining": remaining,
        "contribution_total": q2(contribution_total),
        "withdrawal_total": q2(withdrawal_total),
        "completion_pct": completion_pct,
        "progress_percent": progress_percent,
        "required_monthly": required_monthly,
        "estimated_completion": estimated_completion,
        "months_to_target": months_to_target,
        "status_label": status_label,
        "completed": saved >= target and target > 0,
    }


def debt_outstanding(debt, payments=()):
    opening = q2(debt.opening_outstanding_balance)
    principal_paid = sum(
        (q2(payment.principal_component) for payment in payments), ZERO
    )
    return q2(max(opening - principal_paid, ZERO))


def debt_metrics(debt, payments=(), today=None):
    """Return outstanding, interest paid, installments, due/overdue indicators."""
    today = today or date.today()
    payments = list(payments)
    opening = q2(debt.opening_outstanding_balance)
    principal_paid = sum(
        (q2(payment.principal_component) for payment in payments), ZERO
    )
    interest_paid = sum(
        (q2(payment.interest_component) for payment in payments), ZERO
    )
    total_paid = sum((q2(payment.amount) for payment in payments), ZERO)
    outstanding = q2(max(opening - principal_paid, ZERO))
    emi_count = sum(1 for payment in payments if payment.payment_type == "emi")
    remaining_installments = max(int(debt.tenure_months or 0) - emi_count, 0)
    monthly_rate = q3(debt.annual_interest_rate) / Decimal("1200")
    monthly_interest = (
        (outstanding * monthly_rate).quantize(TWO_PLACES, rounding=ROUND_HALF_UP)
        if debt.interest_method != "revolving"
        else ZERO
    )
    progress_pct = (
        float(min(max(principal_paid / opening * 100, Decimal("0")), Decimal("100")))
        if opening > 0
        else 0.0
    )
    active = debt.status == "active"
    overdue = bool(active and outstanding > 0 and debt.due_date < today)
    return {
        "outstanding": outstanding,
        "opening_balance": opening,
        "principal_paid": q2(principal_paid),
        "interest_paid": q2(interest_paid),
        "total_paid": q2(total_paid),
        "remaining_installments": remaining_installments,
        "emi_count": emi_count,
        "monthly_interest": monthly_interest,
        "next_due_date": debt.due_date if active and outstanding > 0 else None,
        "overdue": overdue,
        "progress_percent": progress_pct,
        "payment_count": len(payments),
        "active": active,
    }


def calculate_payment_breakdown(debt, amount, payment_type, outstanding):
    """Split a repayment into interest and principal components.

    Returns (principal, interest) as Decimals. Raises ValueError for invalid
    overpayments or negative components. Revolving credit cards do not use EMI
    amortization: recorded payments reduce principal directly.
    """
    amount = q2(amount)
    outstanding = q2(outstanding)
    if amount <= 0:
        raise ValueError("Payment amount must be greater than zero.")
    if outstanding <= 0:
        raise ValueError("This debt has no outstanding balance.")
    if payment_type == "extra_principal":
        if amount > outstanding:
            raise ValueError("Extra principal payment cannot exceed outstanding balance.")
        return amount, ZERO
    if payment_type in {"settlement"}:
        if amount > outstanding:
            raise ValueError("Payment exceeds outstanding balance.")
        return amount, ZERO
    if debt.interest_method == "revolving" or q3(debt.annual_interest_rate) == 0:
        if amount > outstanding:
            raise ValueError("Payment cannot exceed the outstanding balance.")
        if q3(debt.annual_interest_rate) == 0:
            return amount, ZERO
        return amount, ZERO
    monthly_rate = q3(debt.annual_interest_rate) / Decimal("1200")
    if debt.interest_method == "flat_rate":
        interest_due = (
            q2(debt.original_principal) * monthly_rate
        ).quantize(TWO_PLACES, rounding=ROUND_HALF_UP)
    else:
        interest_due = (outstanding * monthly_rate).quantize(
            TWO_PLACES, rounding=ROUND_HALF_UP
        )
    if amount <= interest_due:
        # Entire payment covers interest; principal does not reduce.
        return ZERO, amount
    interest = interest_due
    principal = q2(amount - interest)
    if principal > outstanding:
        # Payment includes more than outstanding + interest.
        raise ValueError("Payment exceeds outstanding balance plus accrued interest.")
    return principal, interest


def build_repayment_plan(debts, extra_monthly=ZERO, method="avalanche", today=None, max_months=600):
    """Simulate debt snowball/avalanche payoff.

    `debts` is a list of dicts with keys: id, name, balance, annual_rate,
    min_payment. Returns plan with order, months, debt-free date, total
    interest, schedule and insufficiency/negative-amortization flags.
    """
    today = today or date.today()
    extra = q2(extra_monthly)
    if extra < 0:
        raise ValueError("Additional monthly repayment cannot be negative.")
    method = method if method in {"snowball", "avalanche"} else "avalanche"

    normalized = []
    for raw_index, raw in enumerate(debts):
        balance = q2(raw.get("balance", 0))
        if balance <= 0:
            continue
        rate = q3(raw.get("annual_rate", 0))
        min_payment = q2(raw.get("min_payment", 0))
        normalized.append(
            {
                "id": raw.get("id"),
                "_key": raw.get("id") if raw.get("id") is not None else f"debt-{raw_index}",
                "name": raw.get("name") or "Debt",
                "starting_balance": balance,
                "balance": balance,
                "annual_rate": rate,
                "min_payment": min_payment,
            }
        )

    if not normalized:
        return {
            "method": method,
            "method_label": "Debt Snowball" if method == "snowball" else "Debt Avalanche",
            "order": [],
            "months": 0,
            "debt_free_date": today,
            "total_interest": ZERO,
            "total_paid": ZERO,
            "schedule": [],
            "per_debt": [],
            "insufficient": False,
            "negative_amortization": False,
            "assumptions": [
                "No active debts with an outstanding balance were supplied.",
            ],
            "error": None,
        }

    def priority_key(item):
        if method == "snowball":
            return (item["starting_balance"], str(item["_key"]))
        return (-item["annual_rate"], item["starting_balance"], str(item["_key"]))

    initial_order = sorted(normalized, key=priority_key)
    order_names = [item["name"] for item in initial_order]

    total_monthly_pool = sum((item["min_payment"] for item in normalized), ZERO) + extra
    # Detect obvious insufficiency / negative amortization.
    initial_monthly_interest = sum(
        (q2(item["balance"] * item["annual_rate"] / Decimal("1200")) for item in normalized),
        ZERO,
    )
    negative_amortization = False
    insufficient = False
    if total_monthly_pool <= 0:
        insufficient = True
    if total_monthly_pool <= initial_monthly_interest:
        insufficient = True
        negative_amortization = True
    for item in normalized:
        if item["min_payment"] < 0:
            insufficient = True
        if item["min_payment"] > 0 and item["min_payment"] <= q2(
            item["balance"] * item["annual_rate"] / Decimal("1200")
        ) and extra <= 0:
            # Minimum payment may not even cover interest on this debt.
            pass

    remaining_count = len(normalized)
    months = 0
    total_interest = ZERO
    total_paid = ZERO
    schedule_rows = []
    first_month_breakdown = []
    per_debt_interest = {item["_key"]: ZERO for item in normalized}
    per_debt_paid = {item["_key"]: ZERO for item in normalized}

    if not insufficient:
        while remaining_count > 0 and months < max_months:
            months += 1
            month_date = add_months(today, months)
            month_interest = ZERO
            month_principal = ZERO
            month_paid = ZERO
            for item in normalized:
                item["_min_paid"] = ZERO
                item["_extra_paid"] = ZERO
            # 1. Accrue interest.
            for item in normalized:
                if item["balance"] <= 0:
                    continue
                interest = q2(
                    item["balance"] * item["annual_rate"] / Decimal("1200")
                )
                item["balance"] = q2(item["balance"] + interest)
                item["_interest"] = interest
                month_interest += interest
                per_debt_interest[item["_key"]] += interest
            # 2. Reserve minimum payments on all active debts.
            pool = total_monthly_pool
            month_allocations = []
            for item in normalized:
                if item["balance"] <= 0:
                    continue
                pay = min(item["min_payment"], item["balance"])
                if pay > pool:
                    pay = pool
                if pay > 0:
                    item["balance"] = q2(item["balance"] - pay)
                    pool -= pay
                    month_paid += pay
                    per_debt_paid[item["_key"]] += pay
                    item["_min_paid"] = pay
                else:
                    item["_min_paid"] = ZERO
                month_allocations.append(
                    {
                        "debt_name": item["name"],
                        "minimum_paid": item.get("_min_paid", ZERO),
                        "extra_paid": ZERO,
                        "total_paid": item.get("_min_paid", ZERO),
                        "ending_balance": item["balance"],
                    }
                )
                item["_extra_paid"] = ZERO
            # 3. Allocate remaining pool to the priority debt(s).
            while pool > 0:
                active = [item for item in normalized if item["balance"] > 0]
                if not active:
                    break
                target = sorted(active, key=priority_key)[0]
                pay = min(pool, target["balance"])
                target["balance"] = q2(target["balance"] - pay)
                pool -= pay
                month_paid += pay
                per_debt_paid[target["_key"]] += pay
                target["_extra_paid"] = target.get("_extra_paid", ZERO) + pay

            allocation_index = 0
            for item in normalized:
                if item["balance"] <= 0 and item.get("_min_paid", ZERO) <= 0 and item.get("_extra_paid", ZERO) <= 0:
                    continue
                if allocation_index < len(month_allocations):
                    alloc = month_allocations[allocation_index]
                    alloc["extra_paid"] = item.get("_extra_paid", ZERO)
                    alloc["total_paid"] = q2(
                        alloc["minimum_paid"] + alloc["extra_paid"]
                    )
                    alloc["ending_balance"] = item["balance"]
                    allocation_index += 1

            month_principal = q2(month_paid - month_interest)
            total_interest += month_interest
            total_paid += month_paid
            skeleton = {
                "month": months,
                "date": month_date,
                "payment": q2(month_paid),
                "interest": q2(month_interest),
                "principal": month_principal,
                "remaining_balance": q2(
                    sum((item["balance"] for item in normalized), ZERO)
                ),
                "allocations": month_allocations,
            }
            schedule_rows.append(skeleton)
            if months == 1:
                first_month_breakdown = month_allocations
            remaining_count = sum(1 for item in normalized if item["balance"] > 0)
            if remaining_count == 0:
                break
        if remaining_count > 0:
            insufficient = True
    debt_free_date = (
        add_months(today, months) if not insufficient and remaining_count == 0 else None
    )
    if insufficient:
        months = None
        debt_free_date = None

    per_debt = []
    for item in normalized:
        per_debt.append(
            {
                "id": item["id"],
                "name": item["name"],
                "starting_balance": item["starting_balance"],
                "annual_rate": item["annual_rate"],
                "min_payment": item["min_payment"],
                "interest_estimate": q2(per_debt_interest[item["_key"]]),
                "paid_estimate": q2(per_debt_paid[item["_key"]]),
            }
        )

    return {
        "method": method,
        "method_label": "Debt Snowball" if method == "snowball" else "Debt Avalanche",
        "order": order_names,
        "months": months,
        "debt_free_date": debt_free_date,
        "total_interest": q2(total_interest),
        "total_paid": q2(total_paid),
        "schedule": schedule_rows,
        "first_month_breakdown": first_month_breakdown,
        "per_debt": per_debt,
        "insufficient": insufficient,
        "negative_amortization": negative_amortization,
        "monthly_budget": q2(total_monthly_pool),
        "assumptions": [
            "Monthly EMIs/minimum payments stay constant until each debt is paid.",
            "Interest is calculated monthly on the outstanding balance (reducing balance).",
            "Freed-up minimum payments are rolled into the next priority debt.",
            "No new borrowing, fees, taxes, or rate changes are assumed.",
            "Estimates are illustrative and are not a guarantee of lender outcomes.",
        ],
        "error": (
            "The monthly repayment budget does not cover accruing interest; increase "
            "the budget or minimum payments to avoid negative amortization."
            if insufficient
            else None
        ),
    }


def reminder_interval_label(due_date, today=None):
    """Return the reminder window label for a due date."""
    if due_date is None:
        return None
    today = today or date.today()
    days = (due_date - today).days
    if days < 0:
        return "Overdue"
    if days == 0:
        return "Due today"
    if days == 1:
        return "Due in 1 day"
    if days <= 3:
        return "Due in 3 days"
    if days <= 7:
        return "Due in 7 days"
    return None


def next_reminder_date(due_date, frequency):
    if frequency == "weekly":
        return due_date + timedelta(days=7)
    if frequency == "monthly":
        return add_months(due_date, 1)
    if frequency == "quarterly":
        return add_months(due_date, 3)
    if frequency == "yearly":
        return add_months(due_date, 12)
    return None


def should_trigger_reminder(due_date, today=None):
    today = today or date.today()
    return (today - due_date).days >= -7
