"""Downloadable CSV/PDF reports for Phase 9 (user-scoped)."""

import calendar
import csv
import io
import os
from collections import defaultdict
from datetime import date, datetime, timedelta
from decimal import Decimal

from sqlalchemy import func

from app.utils.database import db
from app.models import (
    CATEGORIES,
    INCOME_CATEGORIES,
    Debt,
    DebtPayment,
    Expense,
    Income,
    SavingsGoal,
    SavingsTransaction,
)
from app.services.planning import (
    ZERO,
    add_months,
    calculate_emi,
    debt_metrics,
    q2,
    savings_goal_metrics,
    shift_month,
)

REPORT_TYPES = {
    "income": "Income Report",
    "expenses": "Expense Report",
    "savings": "Savings Report",
    "debts": "Debt Report",
    "emi": "EMI Schedule Report",
    "monthly": "Monthly Summary Report",
    "yearly": "Yearly Summary Report",
}

SUPPORTED_FORMATS = ("csv", "pdf", "xlsx")


def parse_phase9_filters(args):
    """Parse report date/category filters and return (filters, warnings)."""
    warnings = []
    start_raw = (args.get("start_date") or "").strip()
    end_raw = (args.get("end_date") or "").strip()
    category = (args.get("category") or "").strip()
    start_date = None
    end_date = None
    if start_raw:
        try:
            start_date = date.fromisoformat(start_raw)
        except ValueError:
            warnings.append("Invalid start date ignored. Use YYYY-MM-DD format.")
            start_raw = ""
    if end_raw:
        try:
            end_date = date.fromisoformat(end_raw)
        except ValueError:
            warnings.append("Invalid end date ignored. Use YYYY-MM-DD format.")
            end_raw = ""
    if start_date and end_date and start_date > end_date:
        warnings.append("Start date cannot be after end date; date range cleared.")
        start_date = end_date = None
        start_raw = end_raw = ""
    if category:
        if len(category) > 60 or any(ord(ch) < 32 for ch in category):
            warnings.append("Invalid category filter ignored.")
            category = ""
    return {
        "start_date": start_date,
        "end_date": end_date,
        "category": category,
        "raw": {
            "start_date": start_raw,
            "end_date": end_raw,
            "category": category,
        },
    }, warnings


def _csv_safe(value):
    text = "" if value is None else str(value)
    if text.startswith(("=", "+", "-", "@", "\t", "\r")):
        return "'" + text
    return text


def _date_text(value):
    if isinstance(value, (date, datetime)):
        return value.isoformat()[:10]
    return value


def _period_label(start_date, end_date):
    if start_date and end_date:
        return f"{start_date.isoformat()} to {end_date.isoformat()}"
    if start_date:
        return f"From {start_date.isoformat()}"
    if end_date:
        return f"Up to {end_date.isoformat()}"
    return "All available records"


def _format_period_bound(start_date, end_date):
    label = _period_label(start_date, end_date)
    return label


def _income_rows(user_id, filters):
    query = Income.query.filter(Income.user_id == user_id)
    if filters["start_date"]:
        query = query.filter(Income.income_date >= filters["start_date"])
    if filters["end_date"]:
        query = query.filter(Income.income_date <= filters["end_date"])
    if filters["category"]:
        query = query.filter(Income.category == filters["category"])
    rows = query.order_by(Income.income_date.asc(), Income.id.asc()).all()
    data_rows = []
    received = ZERO
    expected = ZERO
    for row in rows:
        amount = q2(row.amount)
        if row.income_status == "expected":
            expected += amount
        else:
            received += amount
        data_rows.append(
            [
                row.income_date,
                row.title,
                row.category,
                row.income_status,
                row.payment_method,
                amount,
                row.description,
            ]
        )
    summary = [
        ("Total received income", received),
        ("Total expected income", expected),
        ("Total income entries", len(rows)),
    ]
    return {
        "sections": [
            {
                "title": "Income Transactions",
                "headers": [
                    "Date",
                    "Title",
                    "Category",
                    "Status",
                    "Payment Method",
                    "Amount (INR)",
                    "Description",
                ],
                "rows": data_rows,
                "numeric_columns": [5],
            }
        ],
        "summary": summary,
    }


def _expense_rows(user_id, filters):
    query = Expense.query.filter(Expense.user_id == user_id)
    if filters["start_date"]:
        query = query.filter(Expense.date >= filters["start_date"])
    if filters["end_date"]:
        query = query.filter(Expense.date <= filters["end_date"])
    if filters["category"]:
        query = query.filter(Expense.category == filters["category"])
    rows = query.order_by(Expense.date.asc(), Expense.id.asc()).all()
    data_rows = [[row.date, row.title, row.category, q2(row.amount), row.description] for row in rows]
    total = q2(sum((q2(row.amount) for row in rows), ZERO))
    return {
        "sections": [
            {
                "title": "Expense Transactions",
                "headers": ["Date", "Title", "Category", "Amount (INR)", "Description"],
                "rows": data_rows,
                "numeric_columns": [3],
            }
        ],
        "summary": [("Total recorded expenses", total), ("Total entries", len(rows))],
    }


def _savings_rows(user_id, filters):
    goals = (
        SavingsGoal.query.filter_by(user_id=user_id)
        .order_by(SavingsGoal.id.asc())
        .all()
    )
    goal_map = {goal.id: goal for goal in goals}
    if filters["category"]:
        matched_goals = [
            goal
            for goal in goals
            if goal.goal_name.lower() == filters["category"].lower()
        ]
    else:
        matched_goals = goals
    tx_query = SavingsTransaction.query.filter_by(user_id=user_id)
    if filters["start_date"]:
        tx_query = tx_query.filter(
            SavingsTransaction.transaction_date >= filters["start_date"]
        )
    if filters["end_date"]:
        tx_query = tx_query.filter(
            SavingsTransaction.transaction_date <= filters["end_date"]
        )
    if filters["category"]:
        goal_ids = [goal.id for goal in matched_goals]
        tx_query = tx_query.filter(SavingsTransaction.goal_id.in_(goal_ids or [-1]))
    transactions = tx_query.order_by(
        SavingsTransaction.transaction_date.asc(), SavingsTransaction.id.asc()
    ).all()
    tx_rows = []
    contributions = ZERO
    withdrawals = ZERO
    for tx in transactions:
        amount = q2(tx.amount)
        if tx.transaction_type == "withdrawal":
            withdrawals += amount
        else:
            contributions += amount
        goal = goal_map.get(tx.goal_id)
        tx_rows.append(
            [
                tx.transaction_date,
                goal.goal_name if goal else "(deleted goal)",
                tx.transaction_type.title(),
                amount,
                tx.notes,
            ]
        )
    all_transactions = SavingsTransaction.query.filter_by(user_id=user_id).all()
    by_goal = defaultdict(list)
    for tx in all_transactions:
        by_goal[tx.goal_id].append(tx)
    goal_rows = []
    for goal in matched_goals:
        metrics = savings_goal_metrics(goal, by_goal.get(goal.id, []))
        goal_rows.append(
            [
                goal.goal_name,
                goal.status.title(),
                goal.priority.title(),
                metrics["target"],
                metrics["saved"],
                metrics["remaining"],
                f"{metrics['completion_pct']}%",
                goal.target_date or "-",
            ]
        )
    return {
        "sections": [
            {
                "title": "Savings Transactions",
                "headers": ["Date", "Goal", "Type", "Amount (INR)", "Notes"],
                "rows": tx_rows,
                "numeric_columns": [3],
            },
            {
                "title": "Savings Goal Progress",
                "headers": [
                    "Goal",
                    "Status",
                    "Priority",
                    "Target (INR)",
                    "Saved (INR)",
                    "Remaining (INR)",
                    "Progress",
                    "Target Date",
                ],
                "rows": goal_rows,
                "numeric_columns": [3, 4, 5],
            },
        ],
        "summary": [
            ("Total contributions", contributions),
            ("Total withdrawals", withdrawals),
            ("Net savings in period", q2(contributions - withdrawals)),
        ],
    }


def _debt_rows(user_id, filters):
    debts = (
        Debt.query.filter_by(user_id=user_id).order_by(Debt.id.asc()).all()
    )
    if filters["category"]:
        debts = [d for d in debts if d.loan_type == filters["category"]]
    debt_ids = [d.id for d in debts]
    payments = (
        DebtPayment.query.filter(
            DebtPayment.user_id == user_id,
            DebtPayment.debt_id.in_(debt_ids or [-1]),
        )
    )
    if filters["start_date"]:
        payments = payments.filter(DebtPayment.payment_date >= filters["start_date"])
    if filters["end_date"]:
        payments = payments.filter(DebtPayment.payment_date <= filters["end_date"])
    payments = payments.order_by(DebtPayment.payment_date.asc(), DebtPayment.id.asc()).all()
    all_payments_by_debt = defaultdict(list)
    for payment in DebtPayment.query.filter_by(user_id=user_id).all():
        all_payments_by_debt[payment.debt_id].append(payment)
    debt_map = {debt.id: debt for debt in debts}

    debt_rows = []
    total_outstanding = ZERO
    total_interest = ZERO
    for debt in debts:
        metrics = debt_metrics(debt, all_payments_by_debt.get(debt.id, []))
        total_outstanding += metrics["outstanding"]
        total_interest += metrics["interest_paid"]
        debt_rows.append(
            [
                debt.lender_name,
                debt.loan_type,
                debt.interest_method.replace("_", " ").title(),
                debt.status.title(),
                q2(debt.original_principal),
                q2(debt.opening_outstanding_balance),
                metrics["outstanding"],
                metrics["interest_paid"],
                q2(debt.emi_amount),
                q2(debt.minimum_payment),
                debt.due_date,
            ]
        )
    payment_rows = []
    for payment in payments:
        debt = debt_map.get(payment.debt_id)
        payment_rows.append(
            [
                payment.payment_date,
                debt.lender_name if debt else "(deleted debt)",
                payment.payment_type.replace("_", " ").title(),
                q2(payment.principal_component),
                q2(payment.interest_component),
                q2(payment.amount),
                payment.notes,
            ]
        )
    return {
        "sections": [
            {
                "title": "Debt Summary",
                "headers": [
                    "Lender",
                    "Loan Type",
                    "Interest Method",
                    "Status",
                    "Original Principal (INR)",
                    "Opening Balance (INR)",
                    "Outstanding (INR)",
                    "Interest Paid (INR)",
                    "EMI (INR)",
                    "Minimum Payment (INR)",
                    "Next Due Date",
                ],
                "rows": debt_rows,
                "numeric_columns": [4, 5, 6, 7, 8, 9],
            },
            {
                "title": "Repayment History",
                "headers": [
                    "Date",
                    "Lender",
                    "Type",
                    "Principal (INR)",
                    "Interest (INR)",
                    "Amount (INR)",
                    "Notes",
                ],
                "rows": payment_rows,
                "numeric_columns": [3, 4, 5],
            },
        ],
        "summary": [
            ("Total outstanding debt", total_outstanding),
            ("Total interest paid", total_interest),
            ("Debt accounts", len(debts)),
        ],
    }


def _emi_schedule_rows(user_id, filters):
    debts = Debt.query.filter_by(user_id=user_id).order_by(Debt.id.asc()).all()
    if filters["category"]:
        debts = [d for d in debts if d.loan_type == filters["category"]]
    all_payments = DebtPayment.query.filter_by(user_id=user_id).all()
    by_debt = defaultdict(list)
    for payment in all_payments:
        by_debt[payment.debt_id].append(payment)
    schedule_rows = []
    total_interest = ZERO
    total_payment = ZERO
    for debt in debts:
        if debt.interest_method == "revolving" or debt.loan_type == "Credit Card":
            continue
        metrics = debt_metrics(debt, by_debt.get(debt.id, []))
        outstanding = metrics["outstanding"]
        if outstanding <= 0:
            continue
        remaining_months = metrics["remaining_installments"] or debt.tenure_months
        remaining_months = max(int(remaining_months or 1), 1)
        try:
            calc = calculate_emi(
                outstanding,
                debt.annual_interest_rate,
                remaining_months,
                start_date=filters["start_date"] or date.today(),
            )
        except ValueError:
            continue
        for row in calc["schedule"]:
            due = row["due_date"]
            if filters["start_date"] and due and due < filters["start_date"]:
                continue
            if filters["end_date"] and due and due > filters["end_date"]:
                continue
            total_interest += row["interest_component"]
            total_payment += row["payment"]
            schedule_rows.append(
                [
                    debt.lender_name,
                    row["period"],
                    row["due_date"],
                    row["opening_balance"],
                    row["principal_component"],
                    row["interest_component"],
                    row["payment"],
                    row["closing_balance"],
                ]
            )
    return {
        "sections": [
            {
                "title": "Estimated EMI Amortization Schedule",
                "headers": [
                    "Lender",
                    "Period",
                    "Due Date",
                    "Opening Balance (INR)",
                    "Principal (INR)",
                    "Interest (INR)",
                    "Payment (INR)",
                    "Closing Balance (INR)",
                ],
                "rows": schedule_rows,
                "numeric_columns": [3, 4, 5, 6, 7],
            }
        ],
        "summary": [
            ("Estimated total interest", total_interest),
            ("Estimated total repayment", total_payment),
            ("Schedule rows", len(schedule_rows)),
        ],
    }


def _monthly_summary_rows(user_id, filters, today=None):
    today = today or date.today()
    start = filters["start_date"]
    end = filters["end_date"]
    if start is None and end is None:
        sy, sm = shift_month(today.year, today.month, -11)
        start = date(sy, sm, 1)
        end = today
    elif start is None:
        start = date(end.year, end.month, 1)
    elif end is None:
        end = today if start <= today else start
    if start > end:
        start = date(end.year, end.month, 1)

    keys = []
    year, month = start.year, start.month
    while (year, month) <= (end.year, end.month) and len(keys) < 120:
        keys.append((year, month))
        year, month = shift_month(year, month, 1)

    incomes = Income.query.filter(
        Income.user_id == user_id,
        Income.income_status == "received",
        Income.income_date >= start,
        Income.income_date <= end,
    ).all()
    expenses = Expense.query.filter(
        Expense.user_id == user_id, Expense.date >= start, Expense.date <= end
    ).all()
    debt_payments = DebtPayment.query.filter(
        DebtPayment.user_id == user_id,
        DebtPayment.payment_date >= start,
        DebtPayment.payment_date <= end,
    ).all()
    savings_tx = SavingsTransaction.query.filter(
        SavingsTransaction.user_id == user_id,
        SavingsTransaction.transaction_date >= start,
        SavingsTransaction.transaction_date <= end,
    ).all()

    buckets = {
        key: {
            "income": ZERO,
            "expenses": ZERO,
            "interest": ZERO,
            "principal": ZERO,
            "contrib": ZERO,
            "withdraw": ZERO,
        }
        for key in keys
    }
    for row in incomes:
        key = (row.income_date.year, row.income_date.month)
        if key in buckets:
            buckets[key]["income"] += q2(row.amount)
    for row in expenses:
        key = (row.date.year, row.date.month)
        if key in buckets:
            buckets[key]["expenses"] += q2(row.amount)
    for row in debt_payments:
        key = (row.payment_date.year, row.payment_date.month)
        if key in buckets:
            buckets[key]["interest"] += q2(row.interest_component)
            buckets[key]["principal"] += q2(row.principal_component)
    for row in savings_tx:
        key = (row.transaction_date.year, row.transaction_date.month)
        if key in buckets:
            if row.transaction_type == "withdrawal":
                buckets[key]["withdraw"] += q2(row.amount)
            else:
                buckets[key]["contrib"] += q2(row.amount)

    rows = []
    totals = defaultdict(lambda: ZERO)
    for key in keys:
        bucket = buckets[key]
        net = q2(
            bucket["income"]
            - bucket["expenses"]
            - bucket["interest"]
            - bucket["principal"]
            - (bucket["contrib"] - bucket["withdraw"])
        )
        rows.append(
            [
                f"{calendar.month_abbr[key[1]]} {key[0]}",
                bucket["income"],
                bucket["expenses"],
                bucket["interest"],
                bucket["principal"],
                bucket["contrib"],
                bucket["withdraw"],
                net,
            ]
        )
        for field in ("income", "expenses", "interest", "principal", "contrib", "withdraw"):
            totals[field] += bucket[field]
        totals["net"] += net
    summary = [
        ("Total income", totals["income"]),
        ("Total recorded expenses", totals["expenses"]),
        ("Total debt interest", totals["interest"]),
        ("Total debt principal", totals["principal"]),
        ("Net savings contributions", q2(totals["contrib"] - totals["withdraw"])),
        ("Net cash flow", totals["net"]),
    ]
    return {
        "sections": [
            {
                "title": "Monthly Financial Summary",
                "headers": [
                    "Month",
                    "Income (INR)",
                    "Expenses (INR)",
                    "Debt Interest (INR)",
                    "Debt Principal (INR)",
                    "Savings Contributions (INR)",
                    "Savings Withdrawals (INR)",
                    "Net Cash Flow (INR)",
                ],
                "rows": rows,
                "numeric_columns": [1, 2, 3, 4, 5, 6, 7],
            }
        ],
        "summary": summary,
        "overridden_period": _period_label(start, end),
    }


def _yearly_summary_rows(user_id, filters):
    start = filters["start_date"]
    end = filters["end_date"]
    income_query = Income.query.filter(
        Income.user_id == user_id, Income.income_status == "received"
    )
    expense_query = Expense.query.filter(Expense.user_id == user_id)
    debt_query = DebtPayment.query.filter(DebtPayment.user_id == user_id)
    savings_query = SavingsTransaction.query.filter(
        SavingsTransaction.user_id == user_id
    )
    if start:
        income_query = income_query.filter(Income.income_date >= start)
        expense_query = expense_query.filter(Expense.date >= start)
        debt_query = debt_query.filter(DebtPayment.payment_date >= start)
        savings_query = savings_query.filter(
            SavingsTransaction.transaction_date >= start
        )
    if end:
        income_query = income_query.filter(Income.income_date <= end)
        expense_query = expense_query.filter(Expense.date <= end)
        debt_query = debt_query.filter(DebtPayment.payment_date <= end)
        savings_query = savings_query.filter(
            SavingsTransaction.transaction_date <= end
        )
    buckets = defaultdict(
        lambda: {
            "income": ZERO,
            "expenses": ZERO,
            "interest": ZERO,
            "principal": ZERO,
            "contrib": ZERO,
            "withdraw": ZERO,
        }
    )
    for row in income_query.all():
        buckets[row.income_date.year]["income"] += q2(row.amount)
    for row in expense_query.all():
        buckets[row.date.year]["expenses"] += q2(row.amount)
    for row in debt_query.all():
        buckets[row.payment_date.year]["interest"] += q2(row.interest_component)
        buckets[row.payment_date.year]["principal"] += q2(row.principal_component)
    for row in savings_query.all():
        if row.transaction_type == "withdrawal":
            buckets[row.transaction_date.year]["withdraw"] += q2(row.amount)
        else:
            buckets[row.transaction_date.year]["contrib"] += q2(row.amount)

    years = sorted(buckets.keys())
    if not years:
        years = [date.today().year]
    rows = []
    totals = defaultdict(lambda: ZERO)
    for year in years:
        bucket = buckets[year]
        net = q2(
            bucket["income"]
            - bucket["expenses"]
            - bucket["interest"]
            - bucket["principal"]
            - (bucket["contrib"] - bucket["withdraw"])
        )
        rows.append(
            [
                str(year),
                bucket["income"],
                bucket["expenses"],
                bucket["interest"],
                bucket["principal"],
                bucket["contrib"],
                bucket["withdraw"],
                net,
            ]
        )
        for field in ("income", "expenses", "interest", "principal", "contrib", "withdraw"):
            totals[field] += bucket[field]
        totals["net"] += net
    summary = [
        ("Total income", totals["income"]),
        ("Total recorded expenses", totals["expenses"]),
        ("Total debt interest", totals["interest"]),
        ("Total debt principal", totals["principal"]),
        ("Net savings contributions", q2(totals["contrib"] - totals["withdraw"])),
        ("Net cash flow", totals["net"]),
    ]
    return {
        "sections": [
            {
                "title": "Yearly Financial Summary",
                "headers": [
                    "Year",
                    "Income (INR)",
                    "Expenses (INR)",
                    "Debt Interest (INR)",
                    "Debt Principal (INR)",
                    "Savings Contributions (INR)",
                    "Savings Withdrawals (INR)",
                    "Net Cash Flow (INR)",
                ],
                "rows": rows,
                "numeric_columns": [1, 2, 3, 4, 5, 6, 7],
            }
        ],
        "summary": summary,
    }


def build_report_data(report_type, filters, user_id, user_name, today=None):
    """Build report sections + summary for the requested report type."""
    today = today or date.today()
    if report_type not in REPORT_TYPES:
        raise ValueError("Unsupported report type.")
    if report_type == "income":
        content = _income_rows(user_id, filters)
    elif report_type == "expenses":
        content = _expense_rows(user_id, filters)
    elif report_type == "savings":
        content = _savings_rows(user_id, filters)
    elif report_type == "debts":
        content = _debt_rows(user_id, filters)
    elif report_type == "emi":
        content = _emi_schedule_rows(user_id, filters)
    elif report_type == "monthly":
        content = _monthly_summary_rows(user_id, filters, today=today)
    else:
        content = _yearly_summary_rows(user_id, filters)

    period_label = content.get("overridden_period") or _format_period_bound(
        filters["start_date"], filters["end_date"]
    )
    generated_at = datetime.now()
    return {
        "report_type": report_type,
        "title": REPORT_TYPES[report_type],
        "user_name": user_name,
        "period_label": period_label,
        "start_date": filters["start_date"],
        "end_date": filters["end_date"],
        "category": filters["category"],
        "generated_at": generated_at,
        "generated_display": generated_at.strftime("%d %b %Y, %I:%M %p"),
        "sections": content["sections"],
        "summary": content["summary"],
    }


def _format_csv_value(value):
    if value is None:
        return ""
    if isinstance(value, Decimal):
        return f"{value:.2f}"
    if isinstance(value, (date, datetime)):
        return value.isoformat()[:10]
    return _csv_safe(value)


def build_report_xlsx(report_data):
    """Serialize report data to OOXML .xlsx with formula-injection protection."""
    from app.services.xlsx_export import build_report_xlsx as _build_xlsx

    return _build_xlsx(report_data)


def build_report_csv(report_data):
    """Serialize report data to CSV with formula-injection protection."""
    output = io.StringIO()
    writer = csv.writer(output)
    writer.writerow([_csv_safe(report_data["title"])])
    writer.writerow(["User", _csv_safe(report_data["user_name"])])
    writer.writerow(["Report period", _csv_safe(report_data["period_label"])])
    writer.writerow(["Generated", _csv_safe(report_data["generated_display"])])
    if report_data.get("category"):
        writer.writerow(["Category filter", _csv_safe(report_data["category"])])
    writer.writerow([])
    for section in report_data["sections"]:
        writer.writerow([_csv_safe(section["title"])])
        writer.writerow([_csv_safe(header) for header in section["headers"]])
        for row in section["rows"]:
            writer.writerow([_format_csv_value(cell) for cell in row])
        if not section["rows"]:
            writer.writerow(["No records found for the selected period."])
        writer.writerow([])
    writer.writerow(["Summary"])
    for label, value in report_data["summary"]:
        if isinstance(value, Decimal):
            writer.writerow([_csv_safe(label), f"{value:.2f}"])
        else:
            writer.writerow([_csv_safe(label), _csv_safe(value)])
    return output.getvalue()


# ---------------------------------------------------------------------------
# PDF report generation (ReportLab + bundled DejaVu font for the ₹ glyph)
# ---------------------------------------------------------------------------

_FONTS_READY = False


def _font_paths():
    base = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "static", "fonts")
    regular = os.path.join(base, "DejaVuSans.ttf")
    bold = os.path.join(base, "DejaVuSans-Bold.ttf")
    if not os.path.exists(regular):
        regular = "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"
    if not os.path.exists(bold):
        bold = "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"
    return regular, bold


def _register_fonts():
    global _FONTS_READY
    if _FONTS_READY:
        return "ReportSans", "ReportSans-Bold"
    from reportlab.pdfbase import pdfmetrics
    from reportlab.pdfbase.ttfonts import TTFont

    regular, bold = _font_paths()
    if os.path.exists(regular) and os.path.exists(bold):
        try:
            pdfmetrics.registerFont(TTFont("ReportSans", regular))
            pdfmetrics.registerFont(TTFont("ReportSans-Bold", bold))
            _FONTS_READY = True
            return "ReportSans", "ReportSans-Bold"
        except Exception:
            pass
    return "Helvetica", "Helvetica-Bold"


def _format_pdf_money(value):
    amount = q2(value)
    return f"₹{amount:,.2f}"


def build_report_pdf(report_data):
    """Return PDF bytes for a report, including ₹ symbol and page numbers."""
    from reportlab.lib import colors
    from reportlab.lib.pagesizes import A4, landscape
    from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
    from reportlab.lib.units import mm
    from reportlab.pdfgen import canvas as pdfcanvas
    from reportlab.platypus import (
        Paragraph,
        SimpleDocTemplate,
        Spacer,
        Table,
        TableStyle,
    )
    from xml.sax.saxutils import escape

    regular_font, bold_font = _register_fonts()
    styles = getSampleStyleSheet()
    title_style = ParagraphStyle(
        "ReportTitle",
        parent=styles["Title"],
        fontName=bold_font,
        fontSize=17,
        leading=21,
        textColor=colors.HexColor("#0f172a"),
        alignment=0,
        spaceAfter=4,
    )
    meta_style = ParagraphStyle(
        "ReportMeta",
        parent=styles["Normal"],
        fontName=regular_font,
        fontSize=8.5,
        leading=12,
        textColor=colors.HexColor("#475569"),
    )
    section_style = ParagraphStyle(
        "ReportSection",
        parent=styles["Heading2"],
        fontName=bold_font,
        fontSize=10.5,
        leading=14,
        textColor=colors.HexColor("#312e81"),
        spaceBefore=8,
        spaceAfter=4,
    )
    body_style = ParagraphStyle(
        "ReportBody",
        parent=styles["Normal"],
        fontName=regular_font,
        fontSize=7.2,
        leading=9.4,
        textColor=colors.HexColor("#0f172a"),
    )
    header_style = ParagraphStyle(
        "ReportHeader",
        parent=body_style,
        fontName=bold_font,
        textColor=colors.white,
    )
    total_style = ParagraphStyle(
        "ReportTotal",
        parent=body_style,
        fontName=bold_font,
        fontSize=8.5,
        leading=11,
    )
    empty_style = ParagraphStyle(
        "ReportEmpty",
        parent=meta_style,
        fontName=regular_font,
        fontStyle="italic",
    )

    buffer = io.BytesIO()
    page_size = landscape(A4)
    doc = SimpleDocTemplate(
        buffer,
        pagesize=page_size,
        leftMargin=12 * mm,
        rightMargin=12 * mm,
        topMargin=13 * mm,
        bottomMargin=15 * mm,
        title=report_data["title"],
        author="Cloud Expense Tracker",
    )
    available_width = page_size[0] - doc.leftMargin - doc.rightMargin
    story = []
    story.append(Paragraph(escape(report_data["title"]), title_style))
    meta_bits = [
        f"<b>User:</b> {escape(str(report_data['user_name']))}",
        f"<b>Report period:</b> {escape(report_data['period_label'])}",
        f"<b>Generated:</b> {escape(report_data['generated_display'])}",
    ]
    if report_data.get("category"):
        meta_bits.append(f"<b>Category filter:</b> {escape(report_data['category'])}")
    story.append(Paragraph(" &nbsp;|&nbsp; ".join(meta_bits), meta_style))
    story.append(Spacer(1, 5 * mm))

    for section in report_data["sections"]:
        story.append(Paragraph(escape(section["title"]), section_style))
        headers = section["headers"]
        numeric_columns = set(section.get("numeric_columns") or [])
        if not section["rows"]:
            story.append(
                Paragraph("No records found for the selected period.", empty_style)
            )
            story.append(Spacer(1, 3 * mm))
            continue
        table_data = [
            [Paragraph(escape(str(header)), header_style) for header in headers]
        ]
        for row in section["rows"]:
            rendered = []
            for index, cell in enumerate(row):
                if index in numeric_columns and isinstance(cell, Decimal):
                    text = escape(_format_pdf_money(cell))
                elif isinstance(cell, Decimal):
                    text = escape(f"{cell:.2f}")
                elif cell is None:
                    text = "-"
                else:
                    text = escape(str(_date_text(cell)))
                rendered.append(Paragraph(text, body_style))
            table_data.append(rendered)
        col_width = available_width / max(len(headers), 1)
        table = Table(table_data, repeatRows=1, colWidths=[col_width] * len(headers))
        table.setStyle(
            TableStyle(
                [
                    ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#312e81")),
                    ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
                    ("VALIGN", (0, 0), (-1, -1), "TOP"),
                    ("GRID", (0, 0), (-1, -1), 0.25, colors.HexColor("#cbd5e1")),
                    ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, colors.HexColor("#f8fafc")]),
                    ("LEFTPADDING", (0, 0), (-1, -1), 3),
                    ("RIGHTPADDING", (0, 0), (-1, -1), 3),
                    ("TOPPADDING", (0, 0), (-1, -1), 2.5),
                    ("BOTTOMPADDING", (0, 0), (-1, -1), 2.5),
                    ("ALIGN", (0, 0), (-1, 0), "LEFT"),
                ]
            )
        )
        story.append(table)
        story.append(Spacer(1, 3 * mm))

    story.append(Paragraph("Summary &amp; Totals", section_style))
    summary_rows = []
    for label, value in report_data["summary"]:
        if isinstance(value, Decimal):
            display = _format_pdf_money(value)
        else:
            display = str(value)
        summary_rows.append(
            [
                Paragraph(escape(str(label)), total_style),
                Paragraph(escape(display), total_style),
            ]
        )
    if summary_rows:
        summary_table = Table(
            summary_rows, colWidths=[available_width * 0.45, available_width * 0.55]
        )
        summary_table.setStyle(
            TableStyle(
                [
                    ("GRID", (0, 0), (-1, -1), 0.25, colors.HexColor("#cbd5e1")),
                    ("BACKGROUND", (0, 0), (0, -1), colors.HexColor("#eef2ff")),
                    ("LEFTPADDING", (0, 0), (-1, -1), 4),
                    ("RIGHTPADDING", (0, 0), (-1, -1), 4),
                    ("TOPPADDING", (0, 0), (-1, -1), 3),
                    ("BOTTOMPADDING", (0, 0), (-1, -1), 3),
                ]
            )
        )
        story.append(summary_table)
    story.append(Spacer(1, 5 * mm))
    story.append(
        Paragraph(
            "Generated by Cloud Expense Tracker. Figures are based on recorded data and estimates are illustrative.",
            meta_style,
        )
    )

    class NumberedCanvas(pdfcanvas.Canvas):
        def __init__(self, *args, **kwargs):
            pdfcanvas.Canvas.__init__(self, *args, **kwargs)
            self._saved_page_states = []

        def showPage(self):
            self._saved_page_states.append(dict(self.__dict__))
            self._startPage()

        def save(self):
            page_count = len(self._saved_page_states)
            for state in self._saved_page_states:
                self.__dict__.update(state)
                self._draw_footer(page_count)
                pdfcanvas.Canvas.showPage(self)
            pdfcanvas.Canvas.save(self)

        def _draw_footer(self, page_count):
            self.saveState()
            self.setFont(regular_font, 8)
            self.setFillColor(colors.HexColor("#64748b"))
            footer_left = f"{report_data['title']} | {report_data['user_name']}"
            footer_right = f"Generated {report_data['generated_display']} | Page {self._pageNumber} of {page_count}"
            self.drawString(doc.leftMargin, 8 * mm, footer_left)
            self.drawRightString(
                page_size[0] - doc.rightMargin, 8 * mm, footer_right
            )
            self.setStrokeColor(colors.HexColor("#e2e8f0"))
            self.setLineWidth(0.4)
            self.line(
                doc.leftMargin,
                10.5 * mm,
                page_size[0] - doc.rightMargin,
                10.5 * mm,
            )
            self.restoreState()

    doc.build(story, canvasmaker=NumberedCanvas)
    return buffer.getvalue()
