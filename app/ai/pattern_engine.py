"""Reusable helpers for monthly series, recurrence and discretionary categories."""

import json
import re
from collections import defaultdict
from datetime import date
from decimal import Decimal, ROUND_HALF_UP
from statistics import median

from app.services.planning import add_months, q2

ZERO = Decimal("0.00")
DEFAULT_DISCRETIONARY_CATEGORIES = ("Shopping", "Others")


def month_key(value):
    return (value.year, value.month)


def month_start(year, month):
    return date(year, month, 1)


def shift_month_key(key, offset):
    year, month = key
    index = year * 12 + (month - 1) + offset
    return index // 12, index % 12 + 1


def build_monthly_series(expense_rows, today=None, months=24):
    """Build contiguous monthly totals ending at the current month.

    Months before the first recorded expense are not invented. Zero-spend
    months between the first record and the current month are retained and
    marked as zero-observed gaps. Returns rows oldest -> newest plus metadata.
    """

    today = today or date.today()
    current_key = (today.year, today.month)
    rows = [
        row
        for row in expense_rows
        if row["date"] <= today and month_key(row["date"]) <= current_key
    ]
    if not rows:
        return {
            "series": [],
            "complete_months": [],
            "current_month_total": ZERO,
            "first_month": None,
            "observed_months": 0,
            "has_history": False,
        }

    first_key = min(month_key(row["date"]) for row in rows)
    totals = defaultdict(lambda: ZERO)
    counts = defaultdict(int)
    category_totals = defaultdict(lambda: defaultdict(lambda: ZERO))
    for row in rows:
        key = month_key(row["date"])
        amount = q2(row["amount"])
        totals[key] += amount
        counts[key] += 1
        category_totals[key][row.get("category") or "Others"] += amount

    # Bound history to `months` including current month.
    earliest_allowed = shift_month_key(current_key, -(months - 1))
    start_key = max(first_key, earliest_allowed)
    series = []
    key = start_key
    while key <= current_key:
        is_current = key == current_key
        series.append(
            {
                "year": key[0],
                "month": key[1],
                "label": f"{key[0]}-{key[1]:02d}",
                "date": date(key[0], key[1], 1),
                "total": q2(totals[key]),
                "count": counts[key],
                "observed": counts[key] > 0,
                "partial": is_current,
                "category_totals": {
                    cat: q2(val) for cat, val in category_totals[key].items()
                },
            }
        )
        key = shift_month_key(key, 1)

    current_total = q2(totals[current_key]) if current_key >= first_key else ZERO
    complete = [row for row in series if not row["partial"]]
    observed_complete = sum(1 for row in complete if row["observed"])
    return {
        "series": series,
        "complete_months": complete,
        "current_month_total": current_total,
        "first_month": start_key,
        "observed_months": observed_complete,
        "has_history": observed_complete > 0,
    }


def normalize_title(title):
    text = re.sub(r"[^a-z0-9 ]+", " ", (title or "").lower())
    return re.sub(r"\s+", " ", text).strip()


def detect_recurring_patterns(expense_rows, min_occurrences=3):
    """Detect subscription-like monthly expense patterns from history."""

    grouped = defaultdict(list)
    for row in expense_rows:
        key = normalize_title(row.get("title") or "")
        if not key:
            continue
        grouped[key].append(row)
    patterns = []
    for key, rows in grouped.items():
        months = sorted({month_key(row["date"]) for row in rows})
        if len(rows) < min_occurrences or len(months) < min_occurrences:
            continue
        monthly_gaps = 0
        for index in range(1, len(months)):
            prev = months[index - 1]
            curr = months[index]
            gap = (curr[0] - prev[0]) * 12 + (curr[1] - prev[1])
            if gap == 1:
                monthly_gaps += 1
        if not months or monthly_gaps < max(1, len(months) - 2):
            continue
        amounts = [q2(row["amount"]) for row in rows]
        med = q2(median(amounts))
        if med <= 0:
            continue
        latest = max(rows, key=lambda r: r["date"])
        latest_amount = q2(latest["amount"])
        median_day = int(median([row["date"].day for row in rows]))
        patterns.append(
            {
                "key": key,
                "title": latest.get("title") or key.title(),
                "category": latest.get("category") or "Others",
                "frequency": "monthly",
                "occurrences": len(rows),
                "months_seen": len(months),
                "median_amount": med,
                "latest_amount": latest_amount,
                "typical_day": max(1, median_day),
                "last_date": latest["date"],
                "price_increase": latest_amount > (med * Decimal("1.10")),
                "price_change": q2(latest_amount - med),
            }
        )
    patterns.sort(key=lambda item: item["median_amount"], reverse=True)
    return patterns


def parse_discretionary_categories(raw):
    if isinstance(raw, str):
        try:
            raw = json.loads(raw)
        except (ValueError, TypeError):
            raw = None
    if not isinstance(raw, (list, tuple)):
        return list(DEFAULT_DISCRETIONARY_CATEGORIES)
    cleaned = []
    for item in raw:
        if isinstance(item, str) and item.strip() and item.strip() not in cleaned:
            cleaned.append(item.strip()[:50])
    return cleaned or list(DEFAULT_DISCRETIONARY_CATEGORIES)


def is_discretionary(expense, discretionary_categories):
    """Never classify unlisted categories as discretionary by default."""

    category = expense.get("category") or "Others"
    return category in set(discretionary_categories)
