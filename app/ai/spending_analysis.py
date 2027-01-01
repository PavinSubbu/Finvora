"""Evidence-based spending pattern analysis for Phase 10D."""

import calendar
from collections import defaultdict
from datetime import date, timedelta
from decimal import Decimal, ROUND_HALF_UP

from app.ai.financial_context import format_inr
from app.ai.language_parser import today_ist
from app.ai.pattern_engine import (
    build_monthly_series,
    detect_recurring_patterns,
    is_discretionary,
    normalize_title,
)
from app.utils.database import db
from app.models import AIAlertPreference, Expense
from app.services.planning import ZERO, add_months, financial_year_bounds, q2

TWO_PLACES = Decimal("0.01")
PRESETS = (
    "current_month",
    "previous_month",
    "last_3_months",
    "last_6_months",
    "last_12_months",
    "current_financial_year",
    "custom",
)


def _money(value):
    return f"{q2(value):.2f}"


def _pct(numerator, denominator):
    if denominator is None or q2(denominator) <= 0:
        return None
    return round(float(q2(numerator) / q2(denominator) * Decimal("100")), 2)


def _safe_shift_year(value):
    try:
        return value.replace(year=value.year - 1)
    except ValueError:
        return value.replace(year=value.year - 1, day=28)


def resolve_analysis_period(preset=None, start_date=None, end_date=None, today=None):
    today = today or today_ist()
    preset = preset or "current_month"
    if preset not in PRESETS:
        preset = "current_month"
    if preset == "custom":
        if not isinstance(start_date, date) or not isinstance(end_date, date):
            raise ValueError("Custom range requires valid start and end dates.")
        if start_date > end_date:
            raise ValueError("Start date must be on or before end date.")
        if (end_date - start_date).days > 3660:
            raise ValueError("Custom date range is too large.")
        start, end = start_date, end_date
    elif preset == "current_month":
        start = date(today.year, today.month, 1)
        end = min(today, date(today.year, today.month, calendar.monthrange(today.year, today.month)[1]))
    elif preset == "previous_month":
        prev = add_months(date(today.year, today.month, 1), -1)
        start = prev
        end = date(prev.year, prev.month, calendar.monthrange(prev.year, prev.month)[1])
    elif preset == "last_3_months":
        start = add_months(date(today.year, today.month, 1), -2)
        end = today
    elif preset == "last_6_months":
        start = add_months(date(today.year, today.month, 1), -5)
        end = today
    elif preset == "last_12_months":
        start = add_months(date(today.year, today.month, 1), -11)
        end = today
    else:  # current_financial_year (April-March)
        fy_start, _ = financial_year_bounds(today.year if today.month >= 4 else today.year - 1)
        start = fy_start
        end = today
    days = max(1, (end - start).days + 1)
    return {
        "preset": preset,
        "start_date": start,
        "end_date": end,
        "days": days,
    }


def comparison_period(period):
    start = period["start_date"]
    end = period["end_date"]
    preset = period["preset"]
    if preset == "current_month":
        prev_start = add_months(date(start.year, start.month, 1), -1)
        prev_last = calendar.monthrange(prev_start.year, prev_start.month)[1]
        prev_end = date(prev_start.year, prev_start.month, min(end.day, prev_last))
        return {
            "preset": "previous_month_equivalent",
            "start_date": prev_start,
            "end_date": prev_end,
            "days": max(1, (prev_end - prev_start).days + 1),
        }
    if preset == "previous_month":
        prev_start = add_months(date(start.year, start.month, 1), -1)
        prev_last = calendar.monthrange(prev_start.year, prev_start.month)[1]
        prev_end = date(prev_start.year, prev_start.month, prev_last)
        return {
            "preset": "month_before",
            "start_date": prev_start,
            "end_date": prev_end,
            "days": max(1, (prev_end - prev_start).days + 1),
        }
    days = period["days"]
    comp_end = start - timedelta(days=1)
    comp_start = comp_end - timedelta(days=days - 1)
    return {
        "preset": "preceding_equivalent",
        "start_date": comp_start,
        "end_date": comp_end,
        "days": days,
    }


def _load_rows(user_id, start_date, end_date):
    from app.ai.request_snapshot import get_request_snapshot

    snap = get_request_snapshot(user_id)
    if snap is not None:
        return snap.expense_rows_between(start=start_date, end=end_date)
    rows = (
        Expense.query.filter(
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
            "payment_method": row.payment_method or "Cash",
        }
        for row in rows
    ]


def _total(rows):
    return q2(sum((row["amount"] for row in rows), ZERO))


def _category_map(rows):
    result = defaultdict(lambda: ZERO)
    for row in rows:
        result[row["category"]] += row["amount"]
    return result


def _weekday_weekend(rows, start, end):
    daily = defaultdict(lambda: ZERO)
    for row in rows:
        daily[row["date"]] += row["amount"]
    weekday_total = weekend_total = ZERO
    weekday_days = weekend_days = 0
    cursor = start
    while cursor <= end:
        amount = daily.get(cursor, ZERO)
        if cursor.weekday() >= 5:
            weekend_days += 1
            weekend_total += amount
        else:
            weekday_days += 1
            weekday_total += amount
        cursor += timedelta(days=1)
    return {
        "weekday_total": _money(weekday_total),
        "weekend_total": _money(weekend_total),
        "weekday_days": weekday_days,
        "weekend_days": weekend_days,
        "weekday_average": _money(weekday_total / Decimal(weekday_days)) if weekday_days else "0.00",
        "weekend_average": _money(weekend_total / Decimal(weekend_days)) if weekend_days else "0.00",
        "weekend_share_percent": _pct(weekend_total, weekday_total + weekend_total),
    }


def _daily_trend(rows, start, end):
    daily = defaultdict(lambda: ZERO)
    counts = defaultdict(int)
    for row in rows:
        daily[row["date"]] += row["amount"]
        counts[row["date"]] += 1
    output = []
    cursor = start
    max_days = 400
    while cursor <= end and len(output) < max_days:
        output.append(
            {
                "date": cursor.isoformat(),
                "amount": _money(daily.get(cursor, ZERO)),
                "count": counts.get(cursor, 0),
                "weekday": cursor.weekday(),
            }
        )
        cursor += timedelta(days=1)
    return output


def _weekly_trend(rows, start, end):
    weekly = defaultdict(lambda: ZERO)
    counts = defaultdict(int)
    for row in rows:
        week_start = row["date"] - timedelta(days=row["date"].weekday())
        weekly[week_start] += row["amount"]
        counts[week_start] += 1
    output = []
    for week_start in sorted(weekly):
        output.append(
            {
                "week_start": week_start.isoformat(),
                "amount": _money(weekly[week_start]),
                "count": counts[week_start],
            }
        )
    present_weeks = set(weekly)
    cursor = start - timedelta(days=start.weekday())
    last_week = end - timedelta(days=end.weekday())
    while cursor <= last_week and len(output) < 60:
        if cursor not in present_weeks:
            output.append(
                {
                    "week_start": cursor.isoformat(),
                    "amount": "0.00",
                    "count": 0,
                }
            )
        cursor += timedelta(days=7)
    output.sort(key=lambda item: item["week_start"])
    return output


def _streaks(rows, start, end):
    active = {row["date"] for row in rows}
    longest = 0
    current_run = 0
    cursor = start
    while cursor <= end:
        if cursor in active:
            current_run += 1
            longest = max(longest, current_run)
        else:
            current_run = 0
        cursor += timedelta(days=1)
    # Current streak ending on the period end date.
    current = 0
    cursor = end
    while cursor >= start and cursor in active:
        current += 1
        cursor -= timedelta(days=1)
    return {"current_streak_days": current, "longest_streak_days": longest}


def _frequent_descriptions(rows):
    grouped = defaultdict(lambda: {"count": 0, "total": ZERO, "title": ""})
    for row in rows:
        key = normalize_title(row["title"]) or normalize_title(row["description"])
        if not key:
            continue
        grouped[key]["count"] += 1
        grouped[key]["total"] += row["amount"]
        if not grouped[key]["title"]:
            grouped[key]["title"] = row["title"] or row["description"]
    ranked = sorted(
        grouped.values(), key=lambda item: (item["count"], item["total"]), reverse=True
    )
    return [
        {
            "description": item["title"],
            "count": item["count"],
            "total": _money(item["total"]),
            "average": _money(item["total"] / Decimal(item["count"])),
        }
        for item in ranked[:10]
    ]


def _discretionary_categories_for(user_id):
    from app.ai.request_snapshot import get_request_snapshot

    snap = get_request_snapshot(user_id)
    pref = (
        snap.alert_preference
        if snap is not None
        else AIAlertPreference.query.filter_by(user_id=user_id).first()
    )
    if pref is None:
        from app.ai.pattern_engine import DEFAULT_DISCRETIONARY_CATEGORIES

        return list(DEFAULT_DISCRETIONARY_CATEGORIES)
    from app.ai.pattern_engine import parse_discretionary_categories

    return parse_discretionary_categories(pref.discretionary_categories_json)


def analyze_spending(
    user_id,
    preset="current_month",
    start_date=None,
    end_date=None,
    discretionary_categories=None,
    today=None,
):
    """Return comprehensive owner-scoped spending patterns and insights."""

    today = today or today_ist()
    period = resolve_analysis_period(preset, start_date, end_date, today)
    comp = comparison_period(period)
    rows = _load_rows(user_id, period["start_date"], period["end_date"])
    comp_rows = _load_rows(user_id, comp["start_date"], comp["end_date"])
    # Broader history for trends/recurrence (24 months ending period end).
    history_start = add_months(date(period["end_date"].year, period["end_date"].month, 1), -23)
    history_rows = _load_rows(user_id, history_start, period["end_date"])
    if start_date and start_date < history_start:
        history_start = start_date
        history_rows = _load_rows(user_id, history_start, period["end_date"])

    total = _total(rows)
    comp_total = _total(comp_rows)
    categories = _category_map(rows)
    comp_categories = _category_map(comp_rows)

    category_breakdown = []
    for category, amount in sorted(categories.items(), key=lambda item: item[1], reverse=True):
        prev_amount = comp_categories.get(category, ZERO)
        delta = q2(amount - prev_amount)
        category_breakdown.append(
            {
                "category": category,
                "amount": _money(amount),
                "percent_of_total": _pct(amount, total),
                "comparison_amount": _money(prev_amount),
                "change_amount": _money(delta),
                "change_percent": _pct(delta, prev_amount),
                "direction": "increase" if delta > 0 else "decrease" if delta < 0 else "unchanged",
            }
        )

    category_changes = sorted(
        [item for item in category_breakdown if Decimal(item["change_amount"]) != 0],
        key=lambda item: abs(Decimal(item["change_amount"])),
        reverse=True,
    )

    yoy_start = _safe_shift_year(period["start_date"])
    yoy_end = _safe_shift_year(period["end_date"])
    yoy_rows = _load_rows(user_id, yoy_start, yoy_end)
    yoy_total = _total(yoy_rows)

    daily = _daily_trend(rows, period["start_date"], period["end_date"])
    active_days = sum(1 for item in daily if Decimal(item["amount"]) > 0)
    zero_days = len(daily) - active_days
    highest_days = sorted(
        [item for item in daily if Decimal(item["amount"]) > 0],
        key=lambda item: Decimal(item["amount"]),
        reverse=True,
    )[:5]

    discretionary_set = (
        set(discretionary_categories)
        if discretionary_categories is not None
        else set(_discretionary_categories_for(user_id))
    )
    discretionary_rows = [
        row for row in rows if is_discretionary(row, discretionary_set)
    ]
    discretionary_total = _total(discretionary_rows)

    history_monthly = build_monthly_series(
        [row for row in history_rows if row["date"] <= period["end_date"]],
        today=min(period["end_date"], today),
        months=24,
    )
    monthly_trend = [
        {
            "year": item["year"],
            "month": item["month"],
            "label": item["label"],
            "amount": _money(item["total"]),
            "observed": item["observed"],
            "partial": item["partial"],
        }
        for item in history_monthly["series"]
    ]
    patterns = detect_recurring_patterns(
        [row for row in history_rows if row["date"] <= period["end_date"]],
    )
    recurring_payload = [
        {
            "title": pattern["title"],
            "category": pattern["category"],
            "median_amount": _money(pattern["median_amount"]),
            "latest_amount": _money(pattern["latest_amount"]),
            "occurrences": pattern["occurrences"],
            "typical_day": pattern["typical_day"],
            "price_increase": pattern["price_increase"],
            "price_change": _money(pattern["price_change"]),
        }
        for pattern in patterns
    ]
    subscriptions = [
        item for item in recurring_payload if item["category"] in ("Bills", "Others")
    ]

    month_over_month = None
    if len(monthly_trend) >= 2:
        curr_month = Decimal(monthly_trend[-1]["amount"])
        prev_month = Decimal(monthly_trend[-2]["amount"])
        delta = q2(curr_month - prev_month)
        month_over_month = {
            "current": monthly_trend[-1]["label"],
            "previous": monthly_trend[-2]["label"],
            "current_amount": _money(curr_month),
            "previous_amount": _money(prev_month),
            "change_amount": _money(delta),
            "change_percent": _pct(delta, prev_month),
            "current_is_partial": monthly_trend[-1]["partial"],
            "basis": "Current month is partial; use equivalent elapsed-period insight for like-for-like comparison.",
        }

    weekday = _weekday_weekend(rows, period["start_date"], period["end_date"])
    streaks = _streaks(rows, period["start_date"], period["end_date"])
    frequent = _frequent_descriptions(rows)

    # Evidence-based insights; every insight includes date range + calculation basis.
    insights = []
    period_range = {
        "start_date": period["start_date"].isoformat(),
        "end_date": period["end_date"].isoformat(),
    }
    comp_range = {
        "start_date": comp["start_date"].isoformat(),
        "end_date": comp["end_date"].isoformat(),
    }
    if comp_rows or rows:
        delta = q2(total - comp_total)
        direction = "increased" if delta > 0 else "decreased" if delta < 0 else "was unchanged"
        insights.append(
            {
                "type": "total_change",
                "title": "Overall spending comparison",
                "text": (
                    f"Total spending {direction} by {format_inr(abs(delta))} compared with "
                    f"the comparison period ({comp_range['start_date']} to {comp_range['end_date']})."
                    if delta != 0
                    else f"Total spending was unchanged at {format_inr(total)} compared with the comparison period."
                ),
                "date_range": period_range,
                "evidence": {
                    "current_total": _money(total),
                    "comparison_total": _money(comp_total),
                    "change_amount": _money(delta),
                    "change_percent": _pct(delta, comp_total),
                    "comparison_date_range": comp_range,
                    "calculation_basis": "Sum of all user expenses in each equal-length date window.",
                },
            }
        )
    for item in category_changes[:3]:
        word = "increased" if Decimal(item["change_amount"]) > 0 else "decreased"
        insights.append(
            {
                "type": "category_change",
                "title": f"{item['category']} spending {word}",
                "text": (
                    f"Your {item['category'].lower()} spending {word} by "
                    f"{format_inr(abs(Decimal(item['change_amount'])))} compared with "
                    f"the same-length comparison period ({comp_range['start_date']} to {comp_range['end_date']})."
                ),
                "date_range": period_range,
                "evidence": {
                    "category": item["category"],
                    "current_amount": item["amount"],
                    "comparison_amount": item["comparison_amount"],
                    "change_amount": item["change_amount"],
                    "change_percent": item["change_percent"],
                    "comparison_date_range": comp_range,
                    "calculation_basis": "Category totals compared across equal-length elapsed periods.",
                },
            }
        )
    if rows:
        insights.append(
            {
                "type": "weekend_pattern",
                "title": "Weekend vs weekday spending",
                "text": (
                    f"Weekend spending was {format_inr(Decimal(weekday['weekend_total']))} "
                    f"({weekday['weekend_share_percent'] or 0:.2f}% of period spending) across "
                    f"{weekday['weekend_days']} weekend day(s)."
                ),
                "date_range": period_range,
                "evidence": {
                    **weekday,
                    "calculation_basis": "Expenses grouped by Saturday/Sunday vs Monday-Friday, including zero-spend days in averages.",
                },
            }
        )
    if discretionary_total > 0:
        insights.append(
            {
                "type": "potential_discretionary",
                "title": "Potential discretionary spending",
                "text": (
                    f"{format_inr(discretionary_total)} was recorded in your configured discretionary "
                    f"categories ({', '.join(sorted(discretionary_set)) or 'none'})."
                ),
                "date_range": period_range,
                "evidence": {
                    "discretionary_total": _money(discretionary_total),
                    "percent_of_total": _pct(discretionary_total, total),
                    "categories": sorted(discretionary_set),
                    "calculation_basis": "Only categories explicitly configured as discretionary are included; essential spending is never auto-labelled.",
                },
            }
        )
    price_increases = [item for item in recurring_payload if item["price_increase"]]
    for item in price_increases[:3]:
        insights.append(
            {
                "type": "subscription_price_increase",
                "title": "Recurring price increase",
                "text": (
                    f"{item['title']} latest amount {format_inr(Decimal(item['latest_amount']))} "
                    f"is above its median {format_inr(Decimal(item['median_amount']))}."
                ),
                "date_range": {
                    "start_date": history_start.isoformat(),
                    "end_date": period["end_date"].isoformat(),
                },
                "evidence": {
                    **item,
                    "calculation_basis": "Latest recurring occurrence compared with the median of prior occurrences over available history.",
                },
            }
        )

    return {
        "period": {
            "preset": period["preset"],
            "start_date": period["start_date"].isoformat(),
            "end_date": period["end_date"].isoformat(),
            "days": period["days"],
        },
        "comparison_period": {
            "preset": comp["preset"],
            **comp_range,
            "days": comp["days"],
        },
        "total_expense": _money(total),
        "transaction_count": len(rows),
        "active_days": active_days,
        "zero_spending_days": zero_days,
        "average_transaction": _money(total / Decimal(len(rows))) if rows else "0.00",
        "average_per_active_day": _money(total / Decimal(active_days)) if active_days else "0.00",
        "spending_frequency_per_week": round(
            len(rows) / max(period["days"] / 7.0, 1e-9), 2
        )
        if period["days"]
        else 0.0,
        "comparison_total": _money(comp_total),
        "comparison_change": _money(total - comp_total),
        "comparison_percent": _pct(total - comp_total, comp_total),
        "year_over_year": {
            "start_date": yoy_start.isoformat(),
            "end_date": yoy_end.isoformat(),
            "amount": _money(yoy_total),
            "change_amount": _money(total - yoy_total),
            "change_percent": _pct(total - yoy_total, yoy_total),
        },
        "category_breakdown": category_breakdown,
        "largest_categories": category_breakdown[:5],
        "category_changes": category_changes,
        "daily_trend": daily,
        "weekly_trend": _weekly_trend(rows, period["start_date"], period["end_date"]),
        "monthly_trend": monthly_trend,
        "month_over_month": month_over_month,
        "weekday_weekend": weekday,
        "highest_spending_days": highest_days,
        "frequent_descriptions": frequent,
        "recurring_payments": recurring_payload,
        "subscription_like": subscriptions,
        "streaks": streaks,
        "discretionary": {
            "categories": sorted(discretionary_set),
            "total": _money(discretionary_total),
            "percent_of_total": _pct(discretionary_total, total),
            "count": len(discretionary_rows),
            "basis": "Configurable category classification; essential spending is never auto-labelled unnecessary.",
        },
        "insights": insights,
        "has_data": bool(rows or history_rows),
    }
