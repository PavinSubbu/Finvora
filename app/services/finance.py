"""Decimal-safe financial and budget calculations."""

from calendar import monthrange
from datetime import date
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP

from app.utils.database import db
from app.models import Budget, CATEGORIES, CURRENCIES

TWO_PLACES = Decimal("0.01")
ONE_PLACE = Decimal("0.1")
MAX_BUDGET_AMOUNT = Decimal("1000000000.00")


def to_decimal(value):
    """Convert a numeric value to a 2-decimal Decimal without float drift."""
    if value is None:
        return Decimal("0.00")
    if isinstance(value, Decimal):
        dec = value
    else:
        try:
            dec = Decimal(str(value))
        except (InvalidOperation, ValueError):
            return Decimal("0.00")
    return dec.quantize(TWO_PLACES, rounding=ROUND_HALF_UP)


def parse_decimal_amount(raw_value, allow_zero=True):
    """Parse a budget/expense amount from a form string.

    Returns (Decimal | None, error_message | None).
    """
    text = (raw_value or "").strip().replace(",", "")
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
    if dec > MAX_BUDGET_AMOUNT:
        return None, "Amount must be 1,000,000,000 or less."
    if dec.as_tuple().exponent < -2:
        return None, "Use at most two decimal places."
    return dec.quantize(TWO_PLACES, rounding=ROUND_HALF_UP), None


def _format_indian_digits(integer_str):
    """Format a non-negative integer digit string using Indian 3-2-2 grouping."""
    if len(integer_str) <= 3:
        return integer_str
    last3 = integer_str[-3:]
    rest = integer_str[:-3]
    groups = []
    while len(rest) > 2:
        groups.insert(0, rest[-2:])
        rest = rest[:-2]
    if rest:
        groups.insert(0, rest)
    return ",".join(groups + [last3])


def format_money(value, currency="INR"):
    """Format a numeric value with sign before symbol and Indian grouping for INR."""
    amount = to_decimal(value)
    negative = amount < 0
    abs_amount = abs(amount)
    symbol = CURRENCIES.get(currency, "₹")
    sign = "-" if negative else ""
    if currency == "INR":
        whole, _, frac = f"{abs_amount:.2f}".partition(".")
        return f"{sign}{symbol}{_format_indian_digits(whole)}.{frac}"
    return f"{sign}{symbol}{abs_amount:,.2f}"


def budget_status(budget_amount, spent_amount):
    """Return utilization, remaining balance, and color band for a budget.

    Bands: below 70% green, 70%-<90% yellow, 90%-100% orange, above 100% red.
    A zero/unset budget is handled safely without division by zero.
    """
    spent = to_decimal(spent_amount)
    if budget_amount is None:
        budget = Decimal("0.00")
    else:
        budget = to_decimal(budget_amount)

    if budget <= 0:
        return {
            "has_budget": False,
            "budget": budget,
            "spent": spent,
            "remaining": None,
            "utilization": None,
            "progress_percent": 0.0,
            "band": "unset",
            "color": "secondary",
            "label": "No budget set",
            "overspent": spent > 0,
            "overspent_by": spent if spent > 0 else Decimal("0.00"),
            "alert": None,
            "monthly_budget": budget,
        }

    remaining = (budget - spent).quantize(TWO_PLACES, rounding=ROUND_HALF_UP)
    raw_utilization = (spent / budget) * Decimal("100")
    utilization = raw_utilization.quantize(TWO_PLACES, rounding=ROUND_HALF_UP)

    if raw_utilization < Decimal("70"):
        band, color, label = "safe", "green", "On track"
    elif raw_utilization < Decimal("90"):
        band, color, label = "watch", "yellow", "Watch spending"
    elif raw_utilization <= Decimal("100"):
        band, color, label = "warning", "orange", "Near limit"
    else:
        band, color, label = "over", "red", "Over budget"

    overspent = spent > budget
    alert = None
    if overspent:
        alert = (
            f"You have exceeded your monthly budget by "
            f"{format_money(spent - budget)}."
        )
    elif utilization >= Decimal("90"):
        alert = (
            "You have used "
            f"{utilization}% of your monthly budget. "
            f"{format_money(remaining)} remaining."
        )

    return {
        "has_budget": True,
        "budget": budget,
        "spent": spent,
        "remaining": remaining,
        "utilization": utilization,
        "progress_percent": float(min(max(utilization, Decimal("0")), Decimal("100"))),
        "band": band,
        "color": color,
        "label": label,
        "overspent": overspent,
        "overspent_by": (spent - budget) if overspent else Decimal("0.00"),
        "alert": alert,
        "monthly_budget": budget,
    }


def month_date_range(year, month):
    _, last_day = monthrange(year, month)
    return date(year, month, 1), date(year, month, last_day)


def get_budget(user_id, year, month, category=""):
    return Budget.query.filter_by(
        user_id=user_id, year=year, month=month, category=category
    ).first()


def get_period_budgets(user_id, year, month):
    """Return {category: Budget} for one user's month; '' key is overall."""
    rows = Budget.query.filter_by(user_id=user_id, year=year, month=month).all()
    return {row.category: row for row in rows}


def budget_form_rows(user_id, year, month, category_spending):
    """Build overall + category budget display rows using Decimal arithmetic."""
    budgets = get_period_budgets(user_id, year, month)
    overall_budget = budgets.get("")
    overall_spent = sum(
        (to_decimal(amount) for amount in category_spending.values()),
        Decimal("0.00"),
    )
    overall = budget_status(
        overall_budget.amount if overall_budget else None, overall_spent
    )
    categories = []
    for category in CATEGORIES:
        row = budgets.get(category)
        spent = to_decimal(category_spending.get(category, 0))
        status = budget_status(row.amount if row else None, spent)
        status["category"] = category
        status["configured"] = row is not None
        categories.append(status)
    return overall, categories


def upsert_budget(user_id, year, month, category, amount):
    """Create/update a budget row; returns (row, created)."""
    budget = get_budget(user_id, year, month, category)
    created = budget is None
    if created:
        budget = Budget(
            user_id=user_id,
            year=year,
            month=month,
            category=category,
            amount=amount,
        )
        db.session.add(budget)
    else:
        budget.amount = amount
    db.session.commit()
    return budget, created
