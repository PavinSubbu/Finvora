"""SQLAlchemy analytics queries, filter validation, and CSV export helpers."""

import calendar
import csv
import io
from datetime import date, datetime
from sqlalchemy import func

from app.utils.database import db
from app.models import CATEGORIES, Expense

MONTH_CHOICES = [
    (month_num, calendar.month_name[month_num]) for month_num in range(1, 13)
]


def parse_report_filters(args):
    """Parse and validate report query parameters.

    Returns (filters_dict, warnings_list).
    """
    raw_start = args.get("start_date", "").strip()
    raw_end = args.get("end_date", "").strip()
    raw_category = args.get("category", "").strip()
    raw_month = args.get("month", "").strip()
    raw_year = args.get("year", "").strip()
    raw_query = args.get("q", "").strip()[:100]

    warnings = []
    start_date = None
    end_date = None
    category = ""
    month = None
    year = None

    if raw_start:
        try:
            start_date = date.fromisoformat(raw_start)
        except ValueError:
            warnings.append("Invalid Start Date ignored. Please use YYYY-MM-DD format.")
            raw_start = ""

    if raw_end:
        try:
            end_date = date.fromisoformat(raw_end)
        except ValueError:
            warnings.append("Invalid End Date ignored. Please use YYYY-MM-DD format.")
            raw_end = ""

    if start_date and end_date and start_date > end_date:
        warnings.append(
            "Start Date cannot be after End Date. Date range filter was cleared."
        )
        start_date = None
        end_date = None
        raw_start = ""
        raw_end = ""

    if raw_category:
        if raw_category in CATEGORIES:
            category = raw_category
        else:
            warnings.append("Invalid category filter ignored.")

    if raw_month:
        try:
            parsed_month = int(raw_month)
            if 1 <= parsed_month <= 12:
                month = parsed_month
            else:
                warnings.append("Month must be between 1 and 12.")
        except ValueError:
            warnings.append("Invalid month filter ignored.")

    if raw_year:
        try:
            parsed_year = int(raw_year)
            if 1900 <= parsed_year <= 2100:
                year = parsed_year
            else:
                warnings.append("Year must be between 1900 and 2100.")
        except ValueError:
            warnings.append("Invalid year filter ignored.")

    # If the user selects a month without picking a year, default to current year.
    if month is not None and year is None:
        year = date.today().year

    filters = {
        "start_date": start_date,
        "end_date": end_date,
        "category": category,
        "month": month,
        "year": year,
        "q": raw_query,
        "raw": {
            "start_date": raw_start,
            "end_date": raw_end,
            "category": category,
            "month": str(month) if month is not None else "",
            "year": str(year) if year is not None else "",
            "q": raw_query,
        },
    }
    return filters, warnings


def build_filter_conditions(filters, user_id):
    """Build ownership-scoped SQLAlchemy filter conditions from report filters."""
    conditions = [Expense.user_id == user_id]

    if filters["start_date"]:
        conditions.append(Expense.date >= filters["start_date"])
    if filters["end_date"]:
        conditions.append(Expense.date <= filters["end_date"])
    if filters["category"]:
        conditions.append(Expense.category == filters["category"])
    if filters.get("q"):
        escaped_q = (
            filters["q"]
            .replace("\\", "\\\\")
            .replace("%", "\\%")
            .replace("_", "\\_")
        )
        conditions.append(Expense.title.ilike(f"%{escaped_q}%", escape="\\"))

    if filters["year"] is not None and filters["month"] is not None:
        _, last_day = calendar.monthrange(filters["year"], filters["month"])
        month_start = date(filters["year"], filters["month"], 1)
        month_end = date(filters["year"], filters["month"], last_day)
        conditions.append(Expense.date >= month_start)
        conditions.append(Expense.date <= month_end)
    elif filters["year"] is not None:
        conditions.append(Expense.date >= date(filters["year"], 1, 1))
        conditions.append(Expense.date <= date(filters["year"], 12, 31))

    return conditions


def get_available_years(user_id):
    """Return sorted descending years present for a user, including current year."""
    min_date, max_date = db.session.query(
        func.min(Expense.date), func.max(Expense.date)
    ).filter(Expense.user_id == user_id).one()
    current_year = date.today().year
    if min_date is None or max_date is None:
        return [current_year]

    min_year = min(min_date.year, current_year)
    max_year = max(max_date.year, current_year)
    return list(range(max_year, min_year - 1, -1))


def build_reports_data(filters, user_id):
    """Compute user-scoped financial summary, monthly analytics, and chart series."""
    conditions = build_filter_conditions(filters, user_id)

    # 1. Financial summary in one SQL aggregate query.
    total_raw, tx_count, _, _ = (
        db.session.query(
            func.coalesce(func.sum(Expense.amount), 0.0),
            func.count(Expense.id),
            func.max(Expense.amount),
            func.min(Expense.amount),
        )
        .filter(*conditions)
        .one()
    )
    total_spending = round(float(total_raw or 0.0), 2)
    transaction_count = int(tx_count or 0)

    base_query = Expense.query.filter(*conditions)
    highest_expense = (
        base_query.order_by(Expense.amount.desc(), Expense.date.desc()).first()
        if transaction_count > 0
        else None
    )
    lowest_expense = (
        base_query.order_by(Expense.amount.asc(), Expense.date.desc()).first()
        if transaction_count > 0
        else None
    )

    financial_summary = {
        "total_spending": total_spending,
        "transaction_count": transaction_count,
        "highest_expense": highest_expense,
        "lowest_expense": lowest_expense,
    }

    # 2. Category breakdown via SQL GROUP BY.
    category_rows = (
        db.session.query(
            Expense.category,
            func.coalesce(func.sum(Expense.amount), 0.0),
            func.count(Expense.id),
        )
        .filter(*conditions)
        .group_by(Expense.category)
        .all()
    )

    category_breakdown = []
    for cat_name, cat_total_raw, cat_count in category_rows:
        cat_total = round(float(cat_total_raw or 0.0), 2)
        pct = round((cat_total / total_spending) * 100, 1) if total_spending > 0 else 0.0
        category_breakdown.append(
            {
                "category": cat_name,
                "total": cat_total,
                "count": int(cat_count),
                "percentage": pct,
            }
        )
    category_breakdown.sort(key=lambda item: item["total"], reverse=True)

    # 3. Aggregate daily and monthly totals in SQL so large reports do not load
    # every matching expense row into Python memory.
    daily_rows = (
        db.session.query(
            Expense.date,
            func.coalesce(func.sum(Expense.amount), 0.0),
        )
        .filter(*conditions)
        .group_by(Expense.date)
        .order_by(Expense.date.asc())
        .all()
    )

    daily_trend = {
        "labels": [day.strftime("%b %d, %Y") for day, _ in daily_rows],
        "totals": [round(float(total or 0.0), 2) for _, total in daily_rows],
    }

    monthly_rows_raw = (
        db.session.query(
            func.extract("year", Expense.date),
            func.extract("month", Expense.date),
            func.coalesce(func.sum(Expense.amount), 0.0),
            func.count(Expense.id),
        )
        .filter(*conditions)
        .group_by(
            func.extract("year", Expense.date),
            func.extract("month", Expense.date),
        )
        .order_by(
            func.extract("year", Expense.date),
            func.extract("month", Expense.date),
        )
        .all()
    )

    monthly_totals = {}
    monthly_counts = {}
    for year_value, month_value, month_total, month_count in monthly_rows_raw:
        year_num = int(year_value)
        month_num = int(month_value)
        monthly_totals[(year_num, month_num)] = float(month_total or 0.0)
        monthly_counts[(year_num, month_num)] = int(month_count or 0)

    sorted_months = sorted(monthly_totals.keys())
    monthly_rows = []
    prev_total = None

    for year_num, month_num in sorted_months:
        m_total = round(monthly_totals[(year_num, month_num)], 2)
        m_count = monthly_counts[(year_num, month_num)]
        label = datetime(year_num, month_num, 1).strftime("%b %Y")
        change_pct = None
        if prev_total is not None and prev_total > 0:
            change_pct = round(((m_total - prev_total) / prev_total) * 100, 1)
        monthly_rows.append(
            {
                "key": f"{year_num:04d}-{month_num:02d}",
                "label": label,
                "total": m_total,
                "count": m_count,
                "change_pct": change_pct,
            }
        )
        prev_total = m_total

    monthly_chart = {
        "labels": [row["label"] for row in monthly_rows],
        "totals": [row["total"] for row in monthly_rows],
    }

    highest_month = (
        max(monthly_rows, key=lambda row: row["total"]) if monthly_rows else None
    )
    average_monthly = (
        round(sum(row["total"] for row in monthly_rows) / len(monthly_rows), 2)
        if monthly_rows
        else 0.0
    )

    current_today = date.today()
    current_month_total = round(
        monthly_totals.get((current_today.year, current_today.month), 0.0), 2
    )

    monthly_analytics = {
        "active_months_count": len(monthly_rows),
        "current_month_total": current_month_total,
        "highest_month": highest_month,
        "average_monthly": average_monthly,
        "rows": list(reversed(monthly_rows)),  # Newest month first in table.
    }

    category_chart = {
        "labels": [item["category"] for item in category_breakdown],
        "totals": [item["total"] for item in category_breakdown],
        "percentages": [item["percentage"] for item in category_breakdown],
    }

    chart_payload = {
        "monthly": monthly_chart,
        "category": category_chart,
        "daily": daily_trend,
    }

    return {
        "financial_summary": financial_summary,
        "monthly_analytics": monthly_analytics,
        "category_breakdown": category_breakdown,
        "chart_payload": chart_payload,
    }


def _csv_safe(value):
    """Prevent spreadsheet formula injection in exported text fields."""
    text = str(value or "")
    if text.startswith(("=", "+", "-", "@", "\t", "\r")):
        return "'" + text
    return text


def generate_expenses_csv(filters, user_id):
    """Return CSV string containing a user's filtered expenses."""
    conditions = build_filter_conditions(filters, user_id)
    rows = (
        db.session.query(
            Expense.date,
            Expense.title,
            Expense.category,
            Expense.amount,
            Expense.description,
        )
        .filter(*conditions)
        .order_by(Expense.date.desc(), Expense.id.desc())
        .yield_per(500)
    )

    output = io.StringIO()
    writer = csv.writer(output)
    writer.writerow(["date", "title", "category", "amount", "description"])

    for exp_date, title, category, amount, description in rows:
        writer.writerow(
            [
                exp_date.isoformat(),
                _csv_safe(title),
                _csv_safe(category),
                f"{amount:.2f}",
                _csv_safe(description),
            ]
        )

    return output.getvalue()
