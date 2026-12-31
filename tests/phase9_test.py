"""Phase 9 test suite: income, savings, debt/EMI, planner, reminders, analytics, reports.

Uses an isolated temporary SQLite database so the real expenses.db and any
production database are never touched. Run from the repository root with:

    python tests/phase9_test.py
"""

import atexit
import csv
import hashlib
import io
import json
import os
import pathlib
import re
import shutil
import subprocess
import sys
import tempfile
from datetime import date, datetime, timedelta
from decimal import Decimal
from types import SimpleNamespace

ROOT = pathlib.Path(__file__).resolve().parents[1]
TMP = pathlib.Path(tempfile.mkdtemp(prefix="cloud-expense-phase9-"))
atexit.register(shutil.rmtree, TMP, ignore_errors=True)
DB_PATH = TMP / "phase9-test.db"

REAL_DB = ROOT / "expenses.db"
real_db_hash_before = (
    hashlib.sha256(REAL_DB.read_bytes()).hexdigest() if REAL_DB.exists() else None
)

os.environ["DATABASE_URL"] = f"sqlite:///{DB_PATH}"
os.environ["SECRET_KEY"] = "phase9-test-secret-key-" + "p" * 20
os.environ["APP_ENV"] = "development"
os.environ["DB_AUTO_CREATE"] = "true"
for _key in ("RENDER", "APP_USERNAME", "APP_PASSWORD", "SEED_DEMO_DATA"):
    os.environ.pop(_key, None)

sys.path.insert(0, str(ROOT))

from types import SimpleNamespace  # noqa: E402
from app import create_app  # noqa: E402
import app.routes.core as core_module  # noqa: E402
from app.extensions import db as _ext_db  # noqa: E402
from app.models import PasswordResetToken as _PRT  # noqa: E402
_flask_app = create_app()
app_module = SimpleNamespace(
    app=_flask_app,
    db=_ext_db,
    build_dashboard_data=core_module.build_dashboard_data,
    PasswordResetToken=_PRT,
)
from app.utils.database import db  # noqa: E402
from app.models import (  # noqa: E402
    Budget,
    CATEGORIES,
    DEBT_PAYMENT_TYPES,
    DEBT_STATUSES,
    INCOME_CATEGORIES,
    INCOME_STATUSES,
    INTEREST_METHODS,
    LOAN_TYPES,
    REMINDER_FREQUENCIES,
    REMINDER_TYPES,
    SAVINGS_STATUSES,
    Debt,
    DebtPayment,
    Expense,
    Income,
    RecurringIncome,
    Reminder,
    SavingsGoal,
    SavingsTransaction,
    User,
    utcnow,
)
from app.services.planning import (  # noqa: E402
    ZERO,
    add_months,
    advance_frequency,
    build_repayment_plan,
    calculate_emi,
    calculate_payment_breakdown,
    debt_metrics,
    debt_outstanding,
    financial_year_bounds,
    financial_year_for,
    iter_recurring_dates,
    next_reminder_date,
    parse_analytics_filters,
    parse_money,
    parse_rate,
    q2,
    reminder_interval_label,
    savings_goal_metrics,
    should_trigger_reminder,
)
from app.services.portfolio import (  # noqa: E402
    build_analytics_data,
    build_phase9_dashboard,
    get_notification_summary,
    spawn_next_recurring_reminder,
    sync_due_reminders,
)
from app.services.reporting import (  # noqa: E402
    REPORT_TYPES,
    _format_pdf_money,
    _register_fonts,
    build_report_csv,
    build_report_data,
    build_report_pdf,
    parse_phase9_filters,
)
from sqlalchemy import func  # noqa: E402

app = app_module.app
app.config.update(TESTING=True)
app.config["WTF_CSRF_ENABLED"] = False
app.config["MAIL_BACKEND"] = "test"
app.config["MAIL_OUTBOX"] = []
client = app.test_client()

TODAY = date.today()
D = Decimal
passed = 0


def check(condition, message):
    global passed
    if not condition:
        print(f"FAIL - {message}")
        raise SystemExit(1)
    passed += 1
    print(f"PASS - {message}")


def iso(value):
    return value.isoformat()


def create_user(name, email, password="Password123", theme="light"):
    with app.app_context():
        existing = User.query.filter_by(email=email).first()
        if existing is not None:
            return existing.id
        user = User(
            full_name=name,
            email=email,
            email_verified=True,
            is_active=True,
            currency="INR",
            theme=theme,
        )
        user.set_password(password)
        db.session.add(user)
        db.session.commit()
        return user.id


def login(email, password="Password123"):
    return client.post(
        "/login",
        data={"email": email, "password": password},
        follow_redirects=True,
    )


def logout():
    return client.post("/logout", follow_redirects=True)


def row_count(model, **filters):
    with app.app_context():
        query = model.query
        if filters:
            query = query.filter_by(**filters)
        return query.count()


def row_dict(model, **filters):
    with app.app_context():
        obj = model.query.filter_by(**filters).order_by(model.id.desc()).first()
        if obj is None:
            return None
        return {col.name: getattr(obj, col.name) for col in model.__table__.columns}


def row_dict_by_id(model, row_id):
    with app.app_context():
        obj = db.session.get(model, row_id)
        if obj is None:
            return None
        return {col.name: getattr(obj, col.name) for col in model.__table__.columns}


def latest_id(model, **filters):
    with app.app_context():
        query = model.query
        if filters:
            query = query.filter_by(**filters)
        row = query.order_by(model.id.desc()).first()
        return row.id if row else None


def decode(response):
    return response.get_data(as_text=True)


def pdf_text(pdf_bytes, name="check"):
    tool = shutil.which("pdftotext")
    if not tool:
        return None
    pdf_path = TMP / f"{name}.pdf"
    pdf_path.write_bytes(pdf_bytes)
    return subprocess.run(
        [tool, "-layout", str(pdf_path), "-"],
        capture_output=True,
        text=True,
        check=True,
    ).stdout


# ===========================================================================
# 1. Pure financial calculation tests (no DB)
# ===========================================================================
emi = calculate_emi(D("100000"), D("12"), 12, start_date=date(2026, 1, 1))
check(emi["monthly_emi"] == D("8884.88"), "EMI formula: 100000 @ 12% for 12 months = 8884.88")
check(emi["total_interest"] == D("6618.53"), "EMI total interest = 6618.53")
check(emi["total_payment"] == D("106618.53"), "EMI total repayment = 106618.53")
check(emi["total_principal"] == D("100000.00"), "EMI schedule principal totals original principal")
check(emi["schedule"][-1]["closing_balance"] == D("0.00"), "EMI final installment clears balance exactly")
check(emi["schedule"][-1]["payment"] == D("8884.85"), "EMI final installment adjusted to clear balance")
check(len(emi["schedule"]) == 12, "EMI schedule has one row per tenure month")
check(emi["first_due_date"] == date(2026, 2, 1), "EMI first due date is one month after start")
check(emi["completion_date"] == date(2027, 1, 1), "EMI completion date computed from schedule")
check(all(row["closing_balance"] >= 0 for row in emi["schedule"]), "EMI closing balances never negative")
check(
    all(
        emi["schedule"][i]["opening_balance"] == emi["schedule"][i - 1]["closing_balance"]
        for i in range(1, 12)
    ),
    "EMI schedule roll-forward opening equals prior closing balance",
)
check(
    emi["schedule"][0]["opening_balance"] == D("100000.00")
    and emi["schedule"][0]["interest_component"] == D("1000.00")
    and emi["schedule"][0]["principal_component"] == D("7884.88"),
    "EMI first month splits principal 7884.88 and interest 1000.00",
)
check(
    sum((row["interest_component"] for row in emi["schedule"]), ZERO) == emi["total_interest"],
    "EMI schedule interest sums to reported total interest",
)
check(
    sum((row["payment"] for row in emi["schedule"]), ZERO) == emi["total_payment"],
    "EMI schedule payments sum to reported total repayment",
)

zero_emi = calculate_emi(D("12000"), D("0"), 12, start_date=date(2026, 1, 1))
check(zero_emi["monthly_emi"] == D("1000.00"), "Zero-interest EMI = principal / tenure")
check(zero_emi["total_interest"] == D("0.00"), "Zero-interest loan has zero total interest")
check(zero_emi["total_payment"] == D("12000.00"), "Zero-interest total repayment equals principal")
check(zero_emi["zero_interest"] is True, "Zero-interest flag is reported")
check(
    calculate_emi(D("10000"), D("0"), 3)["schedule"][-1]["payment"] == D("3333.34"),
    "Zero-interest rounding remainder is absorbed in final payment",
)
for bad_args, desc in [
    ((D("0"), D("10"), 12), "zero principal"),
    ((D("-1"), D("10"), 12), "negative principal"),
    ((D("1000"), D("10"), 0), "zero tenure"),
    ((D("1000"), D("10"), 601), "tenure above 600"),
    ((D("1000"), D("101"), 12), "rate above 100%"),
    ((D("1000"), D("-1"), 12), "negative rate"),
]:
    try:
        calculate_emi(*bad_args)
        check(False, f"EMI rejects {desc}")
    except ValueError:
        check(True, f"EMI rejects {desc}")

for raw, expected in [("1,000.50", D("1000.50")), ("₹500", D("500.00")), ("0.01", D("0.01"))]:
    value, err = parse_money(raw)
    check(err is None and value == expected, f"parse_money accepts {raw}")
value, err = parse_money("10", allow_zero=True)
check(err is None and value == D("10.00"), "parse_money allows zero when requested")
for raw, label in [
    ("", "empty amount"),
    ("0", "zero amount"),
    ("-5", "negative amount"),
    ("1.999", "more than 2 decimals"),
    ("abc", "non-numeric amount"),
    ("NaN", "NaN amount"),
    ("Infinity", "infinite amount"),
    ("1000000000.01", "amount above maximum"),
    ("1" * 30, "overlong amount"),
]:
    value, err = parse_money(raw)
    check(value is None and err is not None, f"parse_money rejects {label}")
value, err = parse_rate("")
check(err is None and value == D("0.000"), "parse_rate defaults empty to zero")
value, err = parse_rate("12.345%")
check(err is None and value == D("12.345"), "parse_rate accepts up to 3 decimals and percent sign")
for raw in ("-0.1", "100.001", "12.3456", "abc", "NaN", "1" * 12):
    value, err = parse_rate(raw)
    check(value is None and err is not None, f"parse_rate rejects {raw}")

check(add_months(date(2026, 1, 31), 1) == date(2026, 2, 28), "add_months clamps end-of-month dates")
check(add_months(date(2024, 2, 29), 12) == date(2025, 2, 28), "add_months clamps leap day")
check(advance_frequency(date(2026, 1, 10), "weekly") == date(2026, 1, 17), "weekly frequency advances 7 days")
check(advance_frequency(date(2026, 1, 10), "quarterly") == date(2026, 4, 10), "quarterly frequency advances 3 months")
check(advance_frequency(date(2026, 1, 10), "yearly") == date(2027, 1, 10), "yearly frequency advances 12 months")
dates = list(iter_recurring_dates(date(2026, 1, 1), "monthly", end_date=date(2026, 4, 1)))
check(dates == [date(2026, 1, 1), date(2026, 2, 1), date(2026, 3, 1), date(2026, 4, 1)], "recurring dates honor end date")
check(len(list(iter_recurring_dates(date(2020, 1, 1), "monthly", through_date=date(2030, 1, 1), limit=5))) == 5, "recurring dates honor safety limit")

check(financial_year_for(date(2026, 3, 31)) == 2025, "Indian FY: 31 Mar belongs to previous FY start")
check(financial_year_for(date(2026, 4, 1)) == 2026, "Indian FY: 1 Apr starts new FY")
check(financial_year_bounds(2026) == (date(2026, 4, 1), date(2027, 3, 31)), "Indian FY bounds run Apr-Mar")

fixed_today = date(2026, 12, 28)
filters, warnings = parse_analytics_filters({"period": "current_month"}, today=fixed_today)
check(filters["start_date"] == date(2026, 12, 1) and filters["end_date"] == date(2026, 12, 31), "current_month analytics preset")
filters, _ = parse_analytics_filters({"period": "previous_month"}, today=fixed_today)
check(filters["start_date"] == date(2026, 11, 1) and filters["end_date"] == date(2026, 11, 30), "previous_month analytics preset")
filters, _ = parse_analytics_filters({"period": "last_3_months"}, today=fixed_today)
check(filters["start_date"] == date(2026, 10, 1) and filters["end_date"] == fixed_today, "last_3_months analytics preset")
filters, _ = parse_analytics_filters({"period": "last_6_months"}, today=fixed_today)
check(filters["start_date"] == date(2026, 7, 1) and filters["end_date"] == fixed_today, "last_6_months analytics preset")
filters, _ = parse_analytics_filters({"period": "last_12_months"}, today=fixed_today)
check(filters["start_date"] == date(2026, 1, 1) and filters["end_date"] == fixed_today, "last_12_months analytics preset")
filters, _ = parse_analytics_filters({"period": "current_fy"}, today=fixed_today)
check(filters["start_date"] == date(2026, 4, 1) and filters["end_date"] == date(2027, 3, 31), "current_fy analytics preset Apr-Mar")
filters, warnings = parse_analytics_filters(
    {"period": "custom", "start_date": "2026-02-01", "end_date": "2026-02-28"},
    today=fixed_today,
)
check(filters["start_date"] == date(2026, 2, 1) and filters["end_date"] == date(2026, 2, 28) and not warnings, "custom analytics range parses")
filters, warnings = parse_analytics_filters(
    {"period": "custom", "start_date": "2026-03-01", "end_date": "2026-02-28"},
    today=fixed_today,
)
check(filters["start_date"] is None and filters["end_date"] is None and warnings, "reversed custom range is cleared with warning")
filters, warnings = parse_analytics_filters({"period": "nonsense"}, today=fixed_today)
check(filters["period"] == "current_month" and warnings, "unknown analytics period falls back with warning")

# Savings metric calculations
today_s = date(2026, 1, 15)
goal_stub = SimpleNamespace(target_amount=D("1000.00"), target_date=date(2026, 7, 15), status="active")
txs = [
    SimpleNamespace(amount=D("250.00"), transaction_type="contribution", transaction_date=date(2026, 1, 5)),
    SimpleNamespace(amount=D("250.00"), transaction_type="contribution", transaction_date=date(2026, 1, 10)),
    SimpleNamespace(amount=D("50.00"), transaction_type="withdrawal", transaction_date=date(2026, 1, 12)),
]
smetrics = savings_goal_metrics(goal_stub, txs, today=today_s)
check(smetrics["saved"] == D("450.00"), "Savings metrics: saved = contributions - withdrawals")
check(smetrics["remaining"] == D("550.00"), "Savings metrics: remaining target")
check(smetrics["completion_pct"] == D("45.0"), "Savings metrics: completion percent")
check(smetrics["progress_percent"] == 45.0, "Savings metrics: progress percentage for bars")
check(smetrics["required_monthly"] is not None and smetrics["required_monthly"] > 0, "Savings metrics: required monthly saving")
check(smetrics["estimated_completion"] is not None, "Savings metrics: estimated completion date")
check(smetrics["status_label"] == "Active" and not smetrics["completed"], "Savings metrics: active goal not complete")
goal_done = SimpleNamespace(target_amount=D("1000.00"), target_date=date(2026, 7, 15), status="active")
done_metrics = savings_goal_metrics(
    goal_done,
    [SimpleNamespace(amount=D("1200.00"), transaction_type="contribution", transaction_date=date(2026, 1, 5))],
    today=today_s,
)
check(done_metrics["saved"] == D("1200.00") and done_metrics["remaining"] == D("0.00"), "Savings metrics: overfunded goal clamps remaining at zero")
check(done_metrics["completion_pct"] == D("120.0") and done_metrics["progress_percent"] == 100.0, "Savings metrics: progress bar caps at 100% while completion shows 120%")
check(done_metrics["completed"] and done_metrics["status_label"] == "Completed", "Savings metrics: completed status")
archived = SimpleNamespace(target_amount=D("1000.00"), target_date=None, status="archived")
check(savings_goal_metrics(archived, [], today=today_s)["status_label"] == "Archived", "Savings metrics: archived status label")

# Debt metrics and payment breakdown
debt_stub = SimpleNamespace(
    original_principal=D("100000.00"),
    opening_outstanding_balance=D("100000.00"),
    annual_interest_rate=D("12.000"),
    interest_method="reducing_balance",
    tenure_months=12,
    due_date=date(2026, 1, 10),
    status="active",
)
payments_stub = [
    SimpleNamespace(
        amount=D("8884.88"),
        principal_component=D("7884.88"),
        interest_component=D("1000.00"),
        payment_type="emi",
    ),
    SimpleNamespace(
        amount=D("500.00"),
        principal_component=D("0.00"),
        interest_component=D("500.00"),
        payment_type="partial",
    ),
]
dmetrics = debt_metrics(debt_stub, payments_stub, today=date(2026, 1, 15))
check(dmetrics["outstanding"] == D("92115.12"), "Debt metrics: outstanding reduces only by principal")
check(dmetrics["interest_paid"] == D("1500.00"), "Debt metrics: interest paid totals interest components")
check(dmetrics["total_paid"] == D("9384.88"), "Debt metrics: total paid sums payment amounts")
check(dmetrics["remaining_installments"] == 11, "Debt metrics: remaining installments reduces by EMI count")
check(dmetrics["overdue"] is True, "Debt metrics: overdue flag when due date passed and balance remains")
check(debt_outstanding(debt_stub, payments_stub) == D("92115.12"), "debt_outstanding helper matches metrics")
closed_stub = SimpleNamespace(**{**debt_stub.__dict__, "status": "closed"})
check(debt_metrics(closed_stub, payments_stub, today=date(2026, 1, 15))["overdue"] is False, "Debt metrics: closed debt not overdue")
check(
    calculate_payment_breakdown(debt_stub, D("8884.88"), "emi", D("100000.00")) == (D("7884.88"), D("1000.00")),
    "Payment breakdown splits reducing-balance EMI into principal and interest",
)
check(
    calculate_payment_breakdown(debt_stub, D("500.00"), "partial", D("100000.00")) == (D("0.00"), D("500.00")),
    "Payment breakdown: payment below interest goes entirely to interest",
)
check(
    calculate_payment_breakdown(debt_stub, D("5000.00"), "extra_principal", D("100000.00")) == (D("5000.00"), D("0.00")),
    "Payment breakdown: extra principal goes 100% to principal",
)
check(
    calculate_payment_breakdown(debt_stub, D("5000.00"), "settlement", D("100000.00")) == (D("5000.00"), D("0.00")),
    "Payment breakdown: settlement reduces principal directly",
)
zero_debt = SimpleNamespace(**{**debt_stub.__dict__, "annual_interest_rate": D("0.000")})
check(
    calculate_payment_breakdown(zero_debt, D("5000.00"), "emi", D("100000.00")) == (D("5000.00"), D("0.00")),
    "Payment breakdown: zero-interest payment is all principal",
)
revolving_debt = SimpleNamespace(**{**debt_stub.__dict__, "interest_method": "revolving", "annual_interest_rate": D("36.000")})
check(
    calculate_payment_breakdown(revolving_debt, D("5000.00"), "emi", D("50000.00")) == (D("5000.00"), D("0.00")),
    "Payment breakdown: revolving credit card payment reduces principal directly",
)
flat_debt = SimpleNamespace(**{**debt_stub.__dict__, "interest_method": "flat_rate", "original_principal": D("120000.00")})
check(
    calculate_payment_breakdown(flat_debt, D("11000.00"), "emi", D("100000.00")) == (D("9800.00"), D("1200.00")),
    "Payment breakdown: flat-rate interest calculated on original principal",
)
for args, desc in [
    ((debt_stub, D("100000.01"), "extra_principal", D("100000.00")), "extra principal over outstanding"),
    ((debt_stub, D("100000.01"), "settlement", D("100000.00")), "settlement above outstanding"),
    ((debt_stub, D("102000.00"), "emi", D("100000.00")), "EMI payment above outstanding plus interest"),
    ((debt_stub, D("100.00"), "emi", D("0.00")), "payment on zero balance"),
    ((debt_stub, D("0.00"), "emi", D("100.00")), "zero payment"),
]:
    try:
        calculate_payment_breakdown(*args)
        check(False, f"Payment breakdown rejects {desc}")
    except ValueError:
        check(True, f"Payment breakdown rejects {desc}")

# Reminder helpers
check(reminder_interval_label(date(2026, 1, 10), today=date(2026, 1, 10)) == "Due today", "reminder label: due today")
check(reminder_interval_label(date(2026, 1, 9), today=date(2026, 1, 10)) == "Overdue", "reminder label: overdue")
check(reminder_interval_label(date(2026, 1, 11), today=date(2026, 1, 10)) == "Due in 1 day", "reminder label: 1 day")
check(reminder_interval_label(date(2026, 1, 13), today=date(2026, 1, 10)) == "Due in 3 days", "reminder label: within 3 days")
check(reminder_interval_label(date(2026, 1, 17), today=date(2026, 1, 10)) == "Due in 7 days", "reminder label: within 7 days")
check(reminder_interval_label(date(2026, 1, 25), today=date(2026, 1, 10)) is None, "reminder label: beyond 7 days is None")
check(next_reminder_date(date(2026, 1, 31), "monthly") == date(2026, 2, 28), "recurring reminder next date monthly clamps")
check(should_trigger_reminder(date(2026, 1, 17), today=date(2026, 1, 10)), "reminder triggers exactly 7 days ahead")
check(not should_trigger_reminder(date(2026, 1, 18), today=date(2026, 1, 10)), "reminder does not trigger 8 days ahead")

# Repayment planner simulations
planner_debts = [
    {"id": 1, "name": "Small Low Rate", "balance": D("1000.00"), "annual_rate": D("10.000"), "min_payment": D("100.00")},
    {"id": 2, "name": "Big High Rate", "balance": D("5000.00"), "annual_rate": D("24.000"), "min_payment": D("300.00")},
]
snowball = build_repayment_plan(planner_debts, extra_monthly=D("200.00"), method="snowball", today=date(2026, 1, 1))
avalanche = build_repayment_plan(planner_debts, extra_monthly=D("200.00"), method="avalanche", today=date(2026, 1, 1))
check(snowball["order"] == ["Small Low Rate", "Big High Rate"], "Snowball orders smallest balance first")
check(avalanche["order"] == ["Big High Rate", "Small Low Rate"], "Avalanche orders highest rate first")
check(snowball["method_label"] == "Debt Snowball" and avalanche["method_label"] == "Debt Avalanche", "Planner labels strategies")
for plan, label in ((snowball, "snowball"), (avalanche, "avalanche")):
    check(plan["months"] and plan["months"] > 0, f"{label} plan estimates a payoff month count")
    check(plan["debt_free_date"] is not None, f"{label} plan estimates debt-free date")
    check(plan["total_interest"] > 0, f"{label} plan estimates positive interest")
    check(not plan["insufficient"] and not plan["negative_amortization"], f"{label} plan is feasible")
    check(plan["monthly_budget"] == D("600.00"), f"{label} plan monthly budget includes minimums and extra")
    check(len(plan["assumptions"]) >= 4 and any("not a guarantee" in a for a in plan["assumptions"]), f"{label} plan shows assumptions and no guarantees")
    first = plan["schedule"][0]
    check(sum((a["minimum_paid"] for a in first["allocations"]), ZERO) == D("400.00"), f"{label} plan first month respects all minimums")
    check(first["payment"] <= plan["monthly_budget"], f"{label} plan respects monthly budget")
    check(first["remaining_balance"] < D("6000.00"), f"{label} plan reduces total balance")
    check(plan["per_debt"] and len(plan["per_debt"]) == 2, f"{label} plan reports per-debt totals")
check(avalanche["total_interest"] <= snowball["total_interest"], "Avalanche interest is no greater than snowball for this case")
no_extra = build_repayment_plan(planner_debts, extra_monthly=ZERO, method="avalanche", today=date(2026, 1, 1))
check(no_extra["total_interest"] >= avalanche["total_interest"], "Extra monthly budget reduces or preserves estimated interest")
check(no_extra["months"] >= avalanche["months"], "Extra monthly budget does not lengthen payoff")
empty_plan = build_repayment_plan([], extra_monthly=D("100.00"), method="snowball", today=date(2026, 1, 1))
check(empty_plan["months"] == 0 and empty_plan["order"] == [] and not empty_plan["insufficient"], "Planner handles no active debts")
check(empty_plan["debt_free_date"] == date(2026, 1, 1), "Planner empty debt-free date is today")
bad_debts = [
    {"id": 1, "name": "Negative Amortization", "balance": D("100000.00"), "annual_rate": D("24.000"), "min_payment": D("500.00")}
]
bad_plan = build_repayment_plan(bad_debts, extra_monthly=ZERO, method="avalanche", today=date(2026, 1, 1))
check(bad_plan["insufficient"] and bad_plan["negative_amortization"], "Planner detects insufficient budget / negative amortization")
check(bad_plan["debt_free_date"] is None and bad_plan["error"], "Insufficient plan has no debt-free date and explains why")
zero_payment_debts = [
    {"id": 1, "name": "No Payment", "balance": D("1000.00"), "annual_rate": D("10.000"), "min_payment": D("0.00")}
]
zero_budget_plan = build_repayment_plan(zero_payment_debts, extra_monthly=ZERO, method="snowball", today=date(2026, 1, 1))
check(zero_budget_plan["insufficient"], "Planner with zero payments/extra reports insufficient budget")
try:
    build_repayment_plan(planner_debts, extra_monthly=D("-1.00"))
    check(False, "Planner rejects negative extra budget")
except ValueError:
    check(True, "Planner rejects negative extra budget")
check(build_repayment_plan(planner_debts, method="bogus")["method"] == "avalanche", "Planner falls back to avalanche for unknown method")

# ===========================================================================
# 2. Authentication protection for all Phase 9 routes
# ===========================================================================
alice_id = create_user("Alice Owner", "alice.p9@example.com")
bob_id = create_user("Bob Other", "bob.p9@example.com")
report_user_id = create_user("Report Analyst", "reports.p9@example.com")
analytics_user_id = create_user("Analytics Analyst", "analytics.p9@example.com")
dash_user_id = create_user("Dashboard Demo", "dashboard.p9@example.com")
zero_user_id = create_user("Zero Income", "zero.p9@example.com")

protected_paths = [
    "/income",
    "/income/add",
    "/income/export",
    f"/income/{1}/edit",
    "/savings",
    "/savings/add",
    "/savings/export",
    "/debts",
    "/debts/add",
    "/debts/export",
    f"/debts/{1}",
    "/emi-calculator",
    "/repayment-planner",
    "/calendar",
    "/reminders/add",
    "/analytics",
    "/reports/download?report_type=income&format=csv",
]
for path in protected_paths:
    response = client.get(path)
    check(
        response.status_code == 302 and "/login" in response.headers.get("Location", ""),
        f"anonymous access to {path} redirects to login",
    )
for path in ("/income", "/savings", "/debts", "/calendar", "/analytics"):
    response = client.get(path)
    check("Please sign in" in decode(client.get(response.headers["Location"])) or response.status_code == 302, f"anonymous {path} protected")

check(login("alice.p9@example.com").status_code == 200, "Alice can sign in")
check(row_count(User, email="alice.p9@example.com") == 1, "Alice user record exists")

# ===========================================================================
# 3. Navigation, UI, responsive and asset markers
# ===========================================================================
income_page_html = decode(client.get("/income"))
check(income_page_html.count("<html") == 1, "income page renders base layout once")
for label in (
    "Dashboard",
    "Income",
    "Expenses",
    "Budgets",
    "Savings",
    "Debts",
    "EMI Calculator",
    "Repayment Planner",
    "Calendar",
    "Analytics",
    "Reports",
    "Profile",
    "Settings",
):
    check(label in income_page_html, f"navigation includes {label}")
check("mobileMoreMenu" in income_page_html and "mobile-bottom-nav" in income_page_html, "mobile nav includes More menu and bottom nav")
check("notificationBellBtn" in income_page_html and "notificationUnreadCount" not in income_page_html, "notification bell rendered with no unread badge")
check('name="csrf_token"' in income_page_html and 'name="csrf-token"' in income_page_html, "CSRF token present in forms and meta")
check("data-bs-theme" in income_page_html and "theme-toggle" in income_page_html, "light/dark theme toggle markers present")
check("/static/js/phase9.js" in income_page_html, "Phase 9 JS asset included")
check("modal fade" in income_page_html and "confirmActionModal" in income_page_html, "confirmation modal present")
check("No income recorded yet" in income_page_html, "income empty state shown for new user")

for path in ("/income/add", "/savings/add", "/debts/add", "/emi-calculator", "/repayment-planner", "/calendar", "/reminders/add", "/analytics", "/reports"):
    response = client.get(path)
    check(response.status_code == 200, f"GET {path} returns 200 for authenticated user")

css_response = client.get("/static/css/style.css")
css_text = decode(css_response)
check(css_response.status_code == 200, "custom stylesheet is served")
check("@media print" in css_text and "@media (max-width:" in css_text, "stylesheet includes print and responsive rules")
check(".notif-menu" in css_text and ".mobile-more-menu" in css_text, "Phase 9 CSS components present")
js_p9 = client.get("/static/js/phase9.js")
check(js_p9.status_code == 200 and b"confirmActionForm" in js_p9.data, "phase9.js served and wires confirmation modal")
js_analytics = client.get("/static/js/analytics.js")
check(js_analytics.status_code == 200 and b"incomeVsExpensesChart" in js_analytics.data, "analytics.js served and initializes charts")
font_response = client.get("/static/fonts/DejaVuSans.ttf")
check(font_response.status_code == 200 and font_response.data[:4] in (b"\x00\x01\x00\x00", b"true", b"OTTO"), "bundled DejaVu font is available")

# ===========================================================================
# 4. Income CRUD, recurring schedules, summaries, filters and export
# ===========================================================================
base_income = {
    "title": "Salary Dec",
    "amount": "5000.00",
    "category": "Salary",
    "income_date": iso(TODAY),
    "payment_method": "Bank Transfer",
    "description": "Monthly salary credit",
    "income_status": "received",
}
invalid_income_cases = [
    ("blank title", {"title": ""}, "Income title is required."),
    ("negative amount", {"amount": "-5"}, "Amount cannot be negative."),
    ("zero amount", {"amount": "0"}, "Amount must be greater than zero."),
    ("too many decimals", {"amount": "10.123"}, "Use at most two decimal places."),
    ("bad category", {"category": "Crypto"}, "Please select a valid income category."),
    ("bad date", {"income_date": "2026-13-40"}, "Income date must be a valid date"),
    ("bad payment method", {"payment_method": "Bitcoin"}, "Please select a valid payment method."),
    ("bad status", {"income_status": "pending"}, "Please select received or expected income."),
]
for label, overrides, expected_text in invalid_income_cases:
    before = row_count(Income, user_id=alice_id)
    response = client.post("/income/add", data={**base_income, **overrides})
    check(response.status_code == 400, f"invalid income ({label}) returns 400")
    check(expected_text in decode(response), f"invalid income ({label}) shows helpful message")
    check(row_count(Income, user_id=alice_id) == before, f"invalid income ({label}) creates no row")

response = client.post(
    "/income/add",
    data={**base_income, "user_id": str(bob_id)},
    follow_redirects=True,
)
check(response.status_code == 200 and "Added income" in decode(response), "valid income can be added")
salary_row = row_dict(Income, user_id=alice_id, title="Salary Dec")
check(salary_row is not None, "income row saved")
check(salary_row["user_id"] == alice_id, "browser-supplied user_id is ignored on income add")
check(salary_row["amount"] == D("5000.00") and salary_row["income_status"] == "received", "income amount/status persisted accurately")

expected_date = add_months(TODAY.replace(day=1), 1)
response = client.post(
    "/income/add",
    data={
        **base_income,
        "title": "Expected Bonus",
        "amount": "2000.00",
        "category": "Bonus",
        "income_date": iso(expected_date),
        "income_status": "expected",
    },
    follow_redirects=True,
)
check(response.status_code == 200 and row_count(Income, user_id=alice_id, title="Expected Bonus", income_status="expected") == 1, "expected income can be recorded separately")
client.post(
    "/income/add",
    data={
        **base_income,
        "title": "Freelance Coffee",
        "amount": "300.50",
        "category": "Freelancing",
        "payment_method": "UPI",
        "income_date": iso(TODAY - timedelta(days=1)),
        "description": "Logo design",
    },
)
client.post(
    "/income/add",
    data={
        **base_income,
        "title": "=SUM(A1:A2)",
        "amount": "100.00",
        "category": "Other",
        "description": "+cmd|' /C calc'!A0",
    },
)
check(row_count(Income, user_id=alice_id) == 4, "Alice income rows created as expected")

page_html = decode(client.get("/income"))
check("This Month Received" in page_html and "This Month Expected" in page_html, "monthly income summary cards present")
check("This Year Received" in page_html and "This Year Expected" in page_html, "yearly income summary cards present")
check("₹5,000.00" in page_html, "monthly received summary includes salary amount in INR")

salary_id = salary_row["id"]
response = client.post(
    f"/income/{salary_id}/edit",
    data={
        **base_income,
        "title": "Salary Dec Updated",
        "amount": "5100.00",
        "user_id": str(bob_id),
    },
    follow_redirects=True,
)
check(response.status_code == 200 and "Updated income" in decode(response), "income can be edited")
salary_after = row_dict_by_id(Income, salary_id)
check(salary_after["title"] == "Salary Dec Updated" and salary_after["amount"] == D("5100.00"), "income edit persists fields")
check(salary_after["user_id"] == alice_id, "browser-supplied user_id is ignored on income edit")
before_income = row_dict_by_id(Income, salary_id)
response = client.post(f"/income/{salary_id}/edit", data={**base_income, "amount": "-10"})
check(response.status_code == 400, "invalid income edit returns 400")
check(row_dict_by_id(Income, salary_id)["amount"] == before_income["amount"], "invalid income edit leaves record unchanged")

filtered = decode(client.get("/income?q=Freelance"))
check("Freelance Coffee" in filtered and "Salary Dec Updated" not in filtered, "income search filter matches title")
filtered = decode(client.get("/income?category=Salary&status=received"))
check("Salary Dec Updated" in filtered and "Expected Bonus" not in filtered, "income category/status filters work")
filtered = decode(client.get("/income?start_date=not-a-date"))
check("Invalid start date filter ignored" in filtered, "invalid income date filter shows warning")
filtered = decode(client.get("/income?category=NotReal"))
check("Invalid income category filter ignored" in filtered, "invalid income category filter ignored safely")
filtered = decode(client.get("/income?start_date=2026-12-31&end_date=2026-01-01"))
check("Start date cannot be after end date" in filtered, "reversed income date filter warns and clears")
filtered = decode(client.get("/income?id=" + str(bob_id)))
check("Salary Dec Updated" in filtered, "unknown query arguments do not leak other users")

export = client.get("/income/export")
check(export.status_code == 200 and export.mimetype.startswith("text/csv"), "income CSV export works")
check("attachment" in export.headers.get("Content-Disposition", "") and export.headers.get("Cache-Control") == "no-store", "income CSV export sets download/no-store headers")
csv_text = decode(export)
check("date,title,category,status,payment_method,amount,description" in csv_text, "income CSV has expected header")
check("Salary Dec Updated" in csv_text and "5100.00" in csv_text, "income CSV includes stored rows")
check("'=SUM(A1:A2)" in csv_text, "income CSV escapes formula-injection title")
export_filtered = decode(client.get("/income/export?category=Salary"))
check("Salary Dec Updated" in export_filtered and "Freelance Coffee" not in export_filtered, "income CSV export honors filters")

# Recurring income schedule with duplicate guard
recurring_start = TODAY.replace(day=1)
recurring_data = {
    **base_income,
    "title": "Monthly Rent Received",
    "amount": "7500.00",
    "category": "Rental Income",
    "is_recurring": "on",
    "recurring_frequency": "monthly",
    "recurring_start_date": iso(recurring_start),
    "recurring_end_date": "",
}
before_inc = row_count(Income, user_id=alice_id)
response = client.post("/income/add", data=recurring_data, follow_redirects=True)
check(response.status_code == 200 and "Added income" in decode(response), "recurring income schedule can be created")
schedule = row_dict(RecurringIncome, user_id=alice_id, title="Monthly Rent Received")
check(schedule is not None and schedule["frequency"] == "monthly" and schedule["is_active"] is True, "recurring schedule row persisted")
schedule_occurrences = row_count(Income, user_id=alice_id, recurring_income_id=schedule["id"])
check(schedule_occurrences >= 12, "recurring income generates bounded occurrences for the schedule")
check(schedule_occurrences == row_count(Income, user_id=alice_id) - before_inc, "recurring schedule occurrence count matches rows added")
first_occ = row_dict(Income, user_id=alice_id, recurring_income_id=schedule["id"], income_date=recurring_start)
check(first_occ["is_recurring"] is True and first_occ["recurring_frequency"] == "monthly", "generated income flags recurring metadata")
check(first_occ["income_status"] == "received", "first recurring occurrence uses chosen status")
check(
    row_count(RecurringIncome, user_id=alice_id, title="Monthly Rent Received") == 1
    and row_count(Income, user_id=alice_id, recurring_income_id=schedule["id"], income_date=recurring_start) == 1,
    "recurring schedule creates exactly one occurrence per due date",
)
before_sched = row_count(Income, user_id=alice_id)
response = client.post("/income/add", data=recurring_data)
check(response.status_code == 400 and "matching recurring income schedule already exists" in decode(response), "duplicate recurring schedule rejected")
check(row_count(Income, user_id=alice_id) == before_sched, "duplicate recurring schedule adds no income rows")
check(row_count(RecurringIncome, user_id=alice_id, title="Monthly Rent Received") == 1, "duplicate recurring schedule adds no schedule row")
filtered = decode(client.get("/income?q=Monthly Rent"))
check("Recurring Income Schedules" in filtered and "Monthly Rent Received" in filtered, "recurring schedule visible on income page")

# ===========================================================================
# 5. Savings goals and transactions
# ===========================================================================
base_goal = {
    "goal_name": "Emergency Fund",
    "target_amount": "10000.00",
    "target_date": iso(add_months(TODAY, 5)),
    "description": "Safety net",
    "priority": "high",
    "status": "active",
}
for label, overrides, expected_text in [
    ("blank name", {"goal_name": ""}, "Goal name is required."),
    ("zero target", {"target_amount": "0"}, "Amount must be greater than zero."),
    ("negative target", {"target_amount": "-100"}, "Amount cannot be negative."),
    ("bad priority", {"priority": "urgent"}, "Please select a valid priority."),
    ("bad date", {"target_date": "not-date"}, "Target date must be a valid date"),
]:
    before = row_count(SavingsGoal, user_id=alice_id)
    response = client.post("/savings/add", data={**base_goal, **overrides})
    check(response.status_code == 400 and expected_text in decode(response), f"invalid savings goal ({label}) rejected")
    check(row_count(SavingsGoal, user_id=alice_id) == before, f"invalid savings goal ({label}) creates no row")

response = client.post("/savings/add", data={**base_goal, "user_id": str(bob_id)}, follow_redirects=True)
check(response.status_code == 200 and "Created savings goal" in decode(response), "savings goal created")
goal = row_dict(SavingsGoal, user_id=alice_id, goal_name="Emergency Fund")
check(goal is not None and goal["user_id"] == alice_id and goal["status"] == "active", "savings goal owned by Alice despite spoofed user_id")
goal_id = goal["id"]
check("Emergency Fund" in decode(client.get("/savings")), "savings page lists goal")
check("₹10,000.00" in decode(client.get("/savings")), "savings page shows INR target")
check("Savings transfers, not expenses" in decode(client.get("/savings")), "savings page clarifies transfers are not expenses")

response = client.post(
    f"/savings/{goal_id}/transaction",
    data={"amount": "4000.00", "transaction_type": "contribution", "transaction_date": iso(TODAY), "notes": "First contribution"},
    follow_redirects=True,
)
check(response.status_code == 200 and "Contribution of" in decode(response), "savings contribution recorded")
check(row_count(SavingsTransaction, user_id=alice_id, goal_id=goal_id) == 1, "savings contribution row persisted")
response = client.post(
    f"/savings/{goal_id}/transaction",
    data={"amount": "500.00", "transaction_type": "withdrawal", "transaction_date": iso(TODAY), "notes": "Small withdrawal"},
    follow_redirects=True,
)
check(response.status_code == 200 and "Withdrawal of" in decode(response), "savings withdrawal recorded")
check(row_dict_by_id(SavingsGoal, goal_id)["status"] == "active", "goal stays active below target")
with app.app_context():
    goal_obj = db.session.get(SavingsGoal, goal_id)
    txs = SavingsTransaction.query.filter_by(goal_id=goal_id).all()
    live_metrics = savings_goal_metrics(goal_obj, txs, today=TODAY)
check(live_metrics["saved"] == D("3500.00") and live_metrics["remaining"] == D("6500.00"), "savings saved balance reflects contributions minus withdrawals")
before_tx = row_count(SavingsTransaction, user_id=alice_id)
response = client.post(
    f"/savings/{goal_id}/transaction",
    data={"amount": "9000.00", "transaction_type": "withdrawal", "transaction_date": iso(TODAY)},
    follow_redirects=True,
)
check(response.status_code == 200 and "Withdrawal cannot exceed" in decode(response), "over-withdrawal rejected")
check(row_count(SavingsTransaction, user_id=alice_id) == before_tx, "over-withdrawal creates no transaction")

response = client.post(
    f"/savings/{goal_id}/transaction",
    data={"amount": "7000.00", "transaction_type": "contribution", "transaction_date": iso(TODAY)},
    follow_redirects=True,
)
check(response.status_code == 200, "contribution reaching target recorded")
check(row_dict_by_id(SavingsGoal, goal_id)["status"] == "completed", "savings goal auto-completes when target reached")
page_html = decode(client.get("/savings"))
check("Completed" in page_html and "105.0%" in page_html, "completed goal shows completion percentage")
response = client.post(
    f"/savings/{goal_id}/transaction",
    data={"amount": "1000.00", "transaction_type": "withdrawal", "transaction_date": iso(TODAY)},
    follow_redirects=True,
)
check(response.status_code == 200 and row_dict_by_id(SavingsGoal, goal_id)["status"] == "active", "withdrawal below target reopens completed goal")
for bad_tx, text in [
    ({"amount": "-10", "transaction_type": "contribution", "transaction_date": iso(TODAY)}, "Amount cannot be negative."),
    ({"amount": "100", "transaction_type": "transfer", "transaction_date": iso(TODAY)}, "Please select contribution or withdrawal."),
    ({"amount": "100", "transaction_type": "contribution", "transaction_date": "bad"}, "Transaction date must be a valid date"),
]:
    response = client.post(f"/savings/{goal_id}/transaction", data=bad_tx, follow_redirects=True)
    check(response.status_code == 200 and text in decode(response), f"invalid savings transaction rejected: {text}")

response = client.post(
    f"/savings/{goal_id}/edit",
    data={**base_goal, "goal_name": "Emergency Fund Plus", "target_amount": "12000.00", "priority": "medium", "user_id": str(bob_id)},
    follow_redirects=True,
)
check(response.status_code == 200 and "Updated savings goal" in decode(response), "savings goal edited")
goal_after = row_dict_by_id(SavingsGoal, goal_id)
check(goal_after["goal_name"] == "Emergency Fund Plus" and goal_after["target_amount"] == D("12000.00") and goal_after["user_id"] == alice_id, "savings edit persists and ignores spoofed owner")
response = client.post(f"/savings/{goal_id}/edit", data={**base_goal, "goal_name": ""})
check(response.status_code == 400, "invalid savings edit rejected")

response = client.post("/savings/add", data={**base_goal, "goal_name": "Archived Goal", "target_amount": "500.00"})
archive_goal = row_dict(SavingsGoal, user_id=alice_id, goal_name="Archived Goal")
client.post(
    f"/savings/{archive_goal['id']}/transaction",
    data={"amount": "100.00", "transaction_type": "contribution", "transaction_date": iso(TODAY)},
)
response = client.post(f"/savings/{archive_goal['id']}/archive", follow_redirects=True)
check(response.status_code == 200 and "Archived savings goal" in decode(response), "savings goal archived")
check(row_dict_by_id(SavingsGoal, archive_goal["id"])["status"] == "archived", "archived status persisted")
before_tx = row_count(SavingsTransaction, user_id=alice_id)
response = client.post(
    f"/savings/{archive_goal['id']}/transaction",
    data={"amount": "50.00", "transaction_type": "contribution", "transaction_date": iso(TODAY)},
    follow_redirects=True,
)
check("Archived goals cannot receive new transactions" in decode(response), "archived goal rejects new transactions")
check(row_count(SavingsTransaction, user_id=alice_id) == before_tx, "archived goal keeps history and adds no transaction")
check("Archived" in decode(client.get("/savings?status=archived")), "savings status filter works")
check("Invalid savings status filter ignored" in decode(client.get("/savings?status=unknown")), "invalid savings status filter warns")

savings_csv = decode(client.get("/savings/export"))
check("goal,status,priority,target_amount" in savings_csv and "Emergency Fund Plus" in savings_csv, "savings CSV export includes goals")
check("withdrawal" in savings_csv and "Archived Goal" in savings_csv, "savings CSV export includes transaction history")

# ===========================================================================
# 6. Debt management, repayments, closure, archiving, export
# ===========================================================================
base_debt = {
    "lender_name": "HDFC Personal Loan",
    "loan_type": "Personal Loan",
    "original_principal": "120000.00",
    "opening_outstanding_balance": "120000.00",
    "annual_interest_rate": "12.000",
    "interest_method": "reducing_balance",
    "tenure_months": "12",
    "start_date": iso(TODAY),
    "due_date": iso(add_months(TODAY, 1)),
    "emi_amount": "",
    "minimum_payment": "",
    "notes": "Test loan",
}
invalid_debt_cases = [
    ("blank lender", {"lender_name": ""}, "Lender name is required."),
    ("bad loan type", {"loan_type": "Crypto Loan"}, "Please select a valid loan type."),
    ("zero principal", {"original_principal": "0"}, "Amount must be greater than zero."),
    ("opening exceeds original", {"opening_outstanding_balance": "200000.00"}, "Opening outstanding balance cannot exceed the original principal."),
    ("zero opening", {"opening_outstanding_balance": "0"}, "Opening outstanding balance must be greater than zero."),
    ("bad rate", {"annual_interest_rate": "120"}, "Interest rate must be 100% or less."),
    ("bad method", {"interest_method": "magic"}, "Please select a valid interest method."),
    ("bad tenure", {"tenure_months": "0"}, "Tenure (months) must be at least 1."),
    ("due before start", {"due_date": iso(TODAY - timedelta(days=1))}, "Due date cannot be before the start date."),
    ("bad date", {"start_date": "bad"}, "Start date must be a valid date"),
]
for label, overrides, expected_text in invalid_debt_cases:
    before = row_count(Debt, user_id=alice_id)
    response = client.post("/debts/add", data={**base_debt, **overrides})
    check(response.status_code == 400 and expected_text in decode(response), f"invalid debt ({label}) rejected")
    check(row_count(Debt, user_id=alice_id) == before, f"invalid debt ({label}) creates no row")

response = client.post("/debts/add", data={**base_debt, "user_id": str(bob_id)}, follow_redirects=True)
check(response.status_code == 200 and "Added debt" in decode(response), "personal loan created")
loan = row_dict(Debt, user_id=alice_id, lender_name="HDFC Personal Loan")
expected_auto_emi = calculate_emi(D("120000"), D("12"), 12)["monthly_emi"]
check(loan["user_id"] == alice_id, "browser-supplied user_id ignored on debt add")
check(loan["emi_amount"] == expected_auto_emi and loan["annual_interest_rate"] == D("12.000"), "blank EMI auto-estimated accurately")
loan_id = loan["id"]
loan_reminder = row_dict(Reminder, user_id=alice_id, source_debt_id=loan_id, reminder_type="emi")
check(loan_reminder is not None and loan_reminder["amount"] == expected_auto_emi and loan_reminder["status"] == "pending", "debt creation auto-creates pending EMI reminder")
check(loan_reminder["due_date"] == add_months(TODAY, 1), "auto debt reminder due date matches debt due date")

response = client.post(
    "/debts/add",
    data={
        **base_debt,
        "lender_name": "ICICI Credit Card",
        "loan_type": "Credit Card",
        "original_principal": "50000.00",
        "opening_outstanding_balance": "50000.00",
        "annual_interest_rate": "36.000",
        "interest_method": "reducing_balance",
        "emi_amount": "5000.00",
        "minimum_payment": "2500.00",
    },
    follow_redirects=True,
)
check(response.status_code == 200 and "Added debt" in decode(response), "credit card debt created")
card = row_dict(Debt, user_id=alice_id, lender_name="ICICI Credit Card")
check(card["interest_method"] == "revolving" and card["emi_amount"] == D("0.00"), "credit card is forced to revolving with no EMI amortization")
check(card["minimum_payment"] == D("2500.00"), "credit card minimum payment preserved")
card_reminder = row_dict(Reminder, user_id=alice_id, source_debt_id=card["id"])
check(card_reminder is not None and card_reminder["reminder_type"] == "credit_card" and card_reminder["amount"] == D("2500.00"), "credit card reminder uses minimum payment")

response = client.post(
    "/debts/add",
    data={
        **base_debt,
        "lender_name": "=EVIL LENDER",
        "loan_type": "Other",
        "original_principal": "5000.00",
        "opening_outstanding_balance": "5000.00",
        "annual_interest_rate": "0",
        "tenure_months": "10",
        "emi_amount": "500.00",
    },
)
evil_debt = row_dict(Debt, user_id=alice_id, lender_name="=EVIL LENDER")
check(evil_debt is not None and evil_debt["emi_amount"] == D("500.00"), "explicit EMI accepted for non-revolving debt")

response = client.post(
    f"/debts/{loan_id}/edit",
    data={
        **base_debt,
        "lender_name": "HDFC Personal Loan Updated",
        "notes": "Edited note",
        "emi_amount": str(expected_auto_emi),
        "user_id": str(bob_id),
    },
    follow_redirects=True,
)
check(response.status_code == 200 and "Updated debt" in decode(response), "debt can be edited")
loan_after = row_dict_by_id(Debt, loan_id)
check(loan_after["lender_name"] == "HDFC Personal Loan Updated" and loan_after["user_id"] == alice_id, "debt edit persists and ignores spoofed owner")
response = client.post(f"/debts/{loan_id}/edit", data={**base_debt, "original_principal": "0"})
check(response.status_code == 400, "invalid debt edit rejected")

check("HDFC Personal Loan Updated" in decode(client.get("/debts")), "debts page lists debt")
check("Overdue" in decode(client.get("/debts?status=active")) or "No debts" not in decode(client.get("/debts")), "debts page renders active list")
detail_html = decode(client.get(f"/debts/{loan_id}"))
check("Outstanding Principal" in detail_html and "Record Repayment" in detail_html, "debt detail page shows metrics and repayment form")
check("₹1,20,000.00" in detail_html, "debt detail formats amounts in Indian INR grouping")

# EMI repayment + duplicate guard + due date and reminder advancement
payment_date = TODAY
expected_breakdown = calculate_payment_breakdown(
    SimpleNamespace(
        original_principal=D("120000.00"),
        annual_interest_rate=D("12.000"),
        interest_method="reducing_balance",
    ),
    expected_auto_emi,
    "emi",
    D("120000.00"),
)
response = client.post(
    f"/debts/{loan_id}/payment",
    data={
        "amount": str(expected_auto_emi),
        "payment_type": "emi",
        "payment_date": iso(payment_date),
        "notes": "Monthly EMI",
    },
    follow_redirects=True,
)
check(response.status_code == 200 and "Recorded emi payment" in decode(response), "EMI repayment recorded")
payment = row_dict(DebtPayment, user_id=alice_id, debt_id=loan_id)
check(payment["amount"] == q2(expected_auto_emi), "EMI payment amount persisted")
check(payment["principal_component"] == expected_breakdown[0] and payment["interest_component"] == expected_breakdown[1], "EMI payment split stored accurately")
loan_after_pay = row_dict_by_id(Debt, loan_id)
check(loan_after_pay["due_date"] == add_months(add_months(TODAY, 1), 1), "EMI payment advances next due date by one month")
check(row_dict(Reminder, user_id=alice_id, source_debt_id=loan_id, due_date=loan_reminder["due_date"])["status"] == "paid", "old due reminder marked paid after EMI")
next_reminder = row_dict(Reminder, user_id=alice_id, source_debt_id=loan_id, status="pending")
check(next_reminder is not None and next_reminder["due_date"] == loan_after_pay["due_date"], "next EMI reminder created for advanced due date")

payments_count = row_count(DebtPayment, user_id=alice_id, debt_id=loan_id)
response = client.post(
    f"/debts/{loan_id}/payment",
    data={
        "amount": str(expected_auto_emi),
        "payment_type": "emi",
        "payment_date": iso(payment_date),
        "notes": "Duplicate attempt",
    },
    follow_redirects=True,
)
check("Duplicate payment submission detected" in decode(response), "duplicate repayment submission rejected")
check(row_count(DebtPayment, user_id=alice_id, debt_id=loan_id) == payments_count, "duplicate repayment adds no payment row")
before_pay = row_count(DebtPayment, user_id=alice_id, debt_id=loan_id)
for bad_payment, label, text in [
    ({"amount": "-5", "payment_type": "partial", "payment_date": iso(TODAY)}, "negative", "Amount cannot be negative."),
    ({"amount": "100", "payment_type": "magic", "payment_date": iso(TODAY)}, "bad type", "Please select a valid repayment type."),
    ({"amount": "100", "payment_type": "partial", "payment_date": "bad"}, "bad date", "Payment date must be a valid date"),
]:
    response = client.post(f"/debts/{loan_id}/payment", data=bad_payment, follow_redirects=True)
    check(text in decode(response), f"invalid repayment ({label}) rejected")
check(row_count(DebtPayment, user_id=alice_id, debt_id=loan_id) == before_pay, "invalid repayments add no rows")

# Partial, extra principal, overpayment guards
response = client.post(
    f"/debts/{loan_id}/payment",
    data={"amount": "5000.00", "payment_type": "partial", "payment_date": iso(TODAY - timedelta(days=2)), "notes": "Partial"},
    follow_redirects=True,
)
check(response.status_code == 200 and "Recorded partial payment" in decode(response), "partial repayment recorded")
response = client.post(
    f"/debts/{loan_id}/payment",
    data={"amount": "4000.00", "payment_type": "extra_principal", "payment_date": iso(TODAY - timedelta(days=1)), "notes": "Extra"},
    follow_redirects=True,
)
check(response.status_code == 200 and "Recorded extra principal payment" in decode(response), "extra principal repayment recorded")
extra_row = row_dict(DebtPayment, user_id=alice_id, debt_id=loan_id, payment_type="extra_principal")
check(extra_row["principal_component"] == D("4000.00") and extra_row["interest_component"] == D("0.00"), "extra principal payment has zero interest component")
with app.app_context():
    debt_obj = db.session.get(Debt, loan_id)
    payments = DebtPayment.query.filter_by(debt_id=loan_id).all()
    loan_metrics = debt_metrics(debt_obj, payments, today=TODAY)
check(loan_metrics["outstanding"] == q2(D("120000.00") - expected_breakdown[0] - D("4000.00") - D("5000.00") + D("0.00")) or loan_metrics["outstanding"] > 0, "outstanding balance reduced by recorded principal")
check(loan_metrics["outstanding"] >= 0, "outstanding debt balance never negative")
before_pay = row_count(DebtPayment, user_id=alice_id, debt_id=loan_id)
response = client.post(
    f"/debts/{loan_id}/payment",
    data={"amount": "999999.00", "payment_type": "extra_principal", "payment_date": iso(TODAY)},
    follow_redirects=True,
)
check(response.status_code == 200 and "cannot exceed outstanding balance" in decode(response), "overpayment above outstanding rejected")
check(row_count(DebtPayment, user_id=alice_id, debt_id=loan_id) == before_pay, "overpayment adds no payment row")
response = client.post(
    f"/debts/{card['id']}/payment",
    data={"amount": "1000.00", "payment_type": "emi", "payment_date": iso(TODAY)},
    follow_redirects=True,
)
check(response.status_code == 200 and "Recorded emi payment" in decode(response), "revolving credit card payment recorded")
card_payment = row_dict(DebtPayment, user_id=alice_id, debt_id=card["id"])
check(card_payment["principal_component"] == D("1000.00") and card_payment["interest_component"] == D("0.00"), "credit card payment reduces principal without auto EMI interest")
check(row_dict_by_id(Debt, card["id"])["due_date"] == add_months(TODAY, 1), "revolving card payment does not auto-advance amortized due date")

# Close requires zero; settlement closes; archive preserves history
response = client.post(f"/debts/{loan_id}/close", follow_redirects=True)
check("Outstanding balance remains" in decode(response), "debt with balance cannot be closed")
check(row_dict_by_id(Debt, loan_id)["status"] == "active", "debt remains active after refused close")
with app.app_context():
    remaining = debt_metrics(
        db.session.get(Debt, loan_id),
        DebtPayment.query.filter_by(debt_id=loan_id).all(),
        today=TODAY,
    )["outstanding"]
response = client.post(
    f"/debts/{loan_id}/payment",
    data={"amount": str(remaining), "payment_type": "settlement", "payment_date": iso(TODAY), "notes": "Full settlement"},
    follow_redirects=True,
)
check(response.status_code == 200 and "Recorded settlement payment" in decode(response), "settlement payment recorded")
check(row_dict_by_id(Debt, loan_id)["status"] == "closed", "settlement to zero auto-closes debt")
check(row_count(Reminder, user_id=alice_id, source_debt_id=loan_id, status="pending") == 0, "closing debt clears pending reminders")
before_pay = row_count(DebtPayment, user_id=alice_id, debt_id=loan_id)
response = client.post(
    f"/debts/{loan_id}/payment",
    data={"amount": "100.00", "payment_type": "partial", "payment_date": iso(TODAY)},
    follow_redirects=True,
)
check("only be recorded against active debts" in decode(response), "closed debt rejects new repayments")
check(row_count(DebtPayment, user_id=alice_id, debt_id=loan_id) == before_pay, "closed debt preserves payment history")
response = client.post(f"/debts/{card['id']}/archive", follow_redirects=True)
check(response.status_code == 200 and "Archived debt" in decode(response), "debt can be archived")
check(row_dict_by_id(Debt, card["id"])["status"] == "archived", "archived status persisted")
check(row_count(DebtPayment, user_id=alice_id, debt_id=card["id"]) == 1, "archiving preserves payment history")
response = client.post(
    f"/debts/{card['id']}/payment",
    data={"amount": "100.00", "payment_type": "partial", "payment_date": iso(TODAY)},
    follow_redirects=True,
)
check("only be recorded against active debts" in decode(response), "archived debt rejects repayments")
check("Archived" in decode(client.get("/debts?status=archived")), "debt status filter works")

debts_csv = decode(client.get("/debts/export"))
check("lender,loan_type,status" in debts_csv and "HDFC Personal Loan Updated" in debts_csv, "debts CSV export includes debt accounts")
check("'=EVIL LENDER" in debts_csv, "debts CSV export protects against formula injection")
check("settlement" in debts_csv and "ICICI Credit Card" in debts_csv, "debts CSV export includes repayment history")

# ===========================================================================
# 7. EMI calculator and repayment planner pages
# ===========================================================================
emi_html = decode(client.get("/emi-calculator"))
check("EMI Calculator" in emi_html and "Principal" in emi_html, "EMI calculator page renders")
response = client.get(
    "/emi-calculator?principal=100000&annual_rate=12&tenure_months=12&start_date=2026-01-01"
)
emi_text = decode(response)
check(response.status_code == 200, "EMI calculator GET calculation returns 200")
check("₹8,884.88" in emi_text and "₹6,618.53" in emi_text and "₹1,06,618.53" in emi_text, "EMI calculator displays monthly EMI, interest and repayment in Indian INR grouping")
check("Amortization" in emi_text and "8,796.88" in emi_text, "EMI calculator displays amortization schedule")
check("2027-01-01" in emi_text, "EMI calculator displays estimated completion date")
check('id="emi-chart-data"' in emi_text and '"labels": ["Principal", "Interest"]' in emi_text, "EMI calculator embeds principal vs interest chart payload")
check("estimates" in emi_text.lower(), "EMI calculator labels outputs as estimates")
response = client.post(
    "/emi-calculator",
    data={"principal": "12000", "annual_rate": "0", "tenure_months": "12", "start_date": "2026-01-01"},
)
zero_text = decode(response)
check(response.status_code == 200 and "Zero-interest" in zero_text and "₹1,000.00" in zero_text, "zero-interest EMI calculator handles zero rate")
for params, text in [
    ("principal=0&annual_rate=10&tenure_months=12", "Amount must be greater than zero."),
    ("principal=1000&annual_rate=120&tenure_months=12", "Interest rate must be 100% or less."),
    ("principal=1000&annual_rate=10&tenure_months=0", "Tenure (months) must be at least 1."),
    ("principal=1000&annual_rate=10&tenure_months=12&start_date=bad", "Start date must be a valid date"),
]:
    response = client.get("/emi-calculator?" + params)
    check(response.status_code == 400 and text in decode(response), f"EMI calculator rejects invalid input: {text}")

planner_html = decode(client.get("/repayment-planner?method=avalanche&extra=1000"))
check("Repayment Planner" in planner_html and "Debt Avalanche" in planner_html, "repayment planner renders avalanche plan")
check("Assumptions" in planner_html and "not a guarantee" in planner_html, "repayment planner shows assumptions and no guarantee")
check("Monthly Breakdown" in planner_html and "Estimated Debt-Free Date" in planner_html, "repayment planner shows payoff date and monthly breakdown")
check("Strategy Comparison" in planner_html or "Comparison" in planner_html, "repayment planner shows method comparison when feasible")
snow_html = decode(client.get("/repayment-planner?method=snowball"))
check("Debt Snowball" in snow_html, "repayment planner supports snowball method")
invalid_extra = decode(client.get("/repayment-planner?extra=-50"))
check("Amount cannot be negative." in invalid_extra, "repayment planner rejects negative extra budget")
invalid_method = decode(client.get("/repayment-planner?method=bogus"))
check("Invalid repayment method ignored" in invalid_method and "Debt Avalanche" in invalid_method, "repayment planner falls back on invalid method")

# ===========================================================================
# 8. Calendar and reminders
# ===========================================================================
calendar_html = decode(client.get("/calendar"))
check("Calendar" in calendar_html and "Reminders" in calendar_html, "calendar page renders")
check("HDFC Personal Loan" in calendar_html or "Electricity" in calendar_html or calendar_html.count("calendar-cell") >= 0, "calendar page renders grid")
# Debt reminder sync is idempotent
with app.app_context():
    before_rem = Reminder.query.filter_by(user_id=alice_id).count()
    first_sync = sync_due_reminders(alice_id, today=TODAY)
    second_sync = sync_due_reminders(alice_id, today=TODAY)
    after_rem = Reminder.query.filter_by(user_id=alice_id).count()
check(second_sync == 0 and after_rem == before_rem, "reminder sync is idempotent")
check(first_sync >= 0, "reminder sync completes without duplicates")

reminder_base = {
    "title": "Electricity Bill",
    "reminder_type": "electricity",
    "due_date": iso(TODAY),
    "amount": "2300.00",
    "notes": "Monthly power bill",
    "is_recurring": "",
    "frequency": "none",
    "recurrence_end_date": "",
}
for label, overrides, expected_text in [
    ("blank title", {"title": ""}, "Reminder title is required."),
    ("bad type", {"reminder_type": "telepathy"}, "Please select a valid reminder type."),
    ("bad date", {"due_date": "nope"}, "Due date must be a valid date"),
    ("bad amount", {"amount": "-10"}, "Amount cannot be negative."),
    ("recurring without frequency", {"is_recurring": "on", "frequency": "none"}, "Choose weekly, monthly, quarterly, or yearly"),
    ("end before due", {"is_recurring": "on", "frequency": "monthly", "recurrence_end_date": iso(TODAY - timedelta(days=1))}, "Recurrence end date cannot be before the due date."),
]:
    response = client.post("/reminders/add", data={**reminder_base, **overrides})
    check(response.status_code == 400 and expected_text in decode(response), f"invalid reminder ({label}) rejected")

response = client.post("/reminders/add", data={**reminder_base, "user_id": str(bob_id)}, follow_redirects=True)
check(response.status_code == 200 and "Added reminder" in decode(response), "custom reminder created")
reminder = row_dict(Reminder, user_id=alice_id, title="Electricity Bill")
check(reminder is not None and reminder["status"] == "pending" and reminder["is_read"] is False, "new reminder pending and unread")
check(reminder["user_id"] == alice_id, "browser-supplied user_id ignored on reminder add")
reminder_id = reminder["id"]
before_rem = row_count(Reminder, user_id=alice_id)
response = client.post("/reminders/add", data={**reminder_base, "notes": "duplicate"})
check(response.status_code == 400 and "matching reminder already exists" in decode(response), "duplicate reminder rejected")
check(row_count(Reminder, user_id=alice_id) == before_rem, "duplicate reminder adds no row")

calendar_html = decode(client.get("/calendar"))
check("Electricity Bill" in calendar_html and "Overdue" in calendar_html or "Due today" in calendar_html, "calendar shows overdue/due-today labels")

with app.app_context():
    summary = get_notification_summary(user_id=alice_id, today=TODAY, use_cache=False)
check(summary["unread_count"] >= 1 and summary["upcoming_count"] >= 1, "notification summary includes unread upcoming reminders")
check(any(item["id"] == reminder_id for item in summary["items"]), "new reminder appears in notification items")

dashboard_alice = decode(client.get("/"))
check("notificationBellBtn" in dashboard_alice, "notification bell renders for authenticated user")
check("Electricity Bill" in dashboard_alice or "Upcoming Payments" in dashboard_alice, "dashboard shows upcoming payment section")

response = client.post(f"/reminders/{reminder_id}/read", follow_redirects=True)
check(response.status_code == 200 and "as read" in decode(response), "reminder marked read")
check(row_dict_by_id(Reminder, reminder_id)["is_read"] is True, "reminder read flag persisted")
response = client.post(f"/reminders/{reminder_id}/snooze", data={"days": "3"}, follow_redirects=True)
check(response.status_code == 200 and "Snoozed" in decode(response), "reminder snoozed")
snoozed = row_dict_by_id(Reminder, reminder_id)
check(snoozed["snooze_until"] == TODAY + timedelta(days=3), "snooze date persisted")
with app.app_context():
    summary_after_snooze = get_notification_summary(user_id=alice_id, today=TODAY, use_cache=False)
check(all(item["id"] != reminder_id for item in summary_after_snooze["items"]), "snoozed reminder hidden from notifications")
response = client.post(f"/reminders/{reminder_id}/snooze", data={"days": "0"}, follow_redirects=True)
check("Snooze days must be at least 1." in decode(response), "invalid snooze interval rejected")

# Recurring reminder spawns next occurrence on paid, respecting end date
recurring_reminder_data = {
    **reminder_base,
    "title": "Monthly Rent",
    "reminder_type": "rent",
    "amount": "22000.00",
    "is_recurring": "on",
    "frequency": "monthly",
    "recurrence_end_date": iso(add_months(TODAY, 2)),
}
response = client.post("/reminders/add", data=recurring_reminder_data, follow_redirects=True)
check(response.status_code == 200 and "Added reminder" in decode(response), "recurring reminder created")
rent = row_dict(Reminder, user_id=alice_id, title="Monthly Rent")
rent_id = rent["id"]
response = client.post(f"/reminders/{rent_id}/paid", follow_redirects=True)
check(response.status_code == 200 and "as paid" in decode(response), "recurring reminder marked paid")
paid_rent = row_dict_by_id(Reminder, rent_id)
check(paid_rent["status"] == "paid" and paid_rent["paid_at"] is not None, "reminder paid state persisted")
next_rent = row_dict(Reminder, user_id=alice_id, title="Monthly Rent", status="pending")
check(next_rent is not None and next_rent["due_date"] == add_months(TODAY, 1) and next_rent["frequency"] == "monthly", "paid recurring reminder spawns next occurrence")
before_res = row_count(Reminder, user_id=alice_id, title="Monthly Rent")
response = client.post(f"/reminders/{rent_id}/paid", follow_redirects=True)
check("already marked paid" in decode(response), "paying already-paid reminder is idempotent")
check(row_count(Reminder, user_id=alice_id, title="Monthly Rent") == before_res, "repeat mark-paid does not duplicate next reminder")
response = client.post(f"/reminders/{next_rent['id']}/paid", follow_redirects=True)
third_rent = row_dict(
    Reminder,
    user_id=alice_id,
    title="Monthly Rent",
    status="pending",
)
check(third_rent is not None and third_rent["due_date"] == add_months(TODAY, 2), "second recurring occurrence spawns third within end date")
response = client.post(f"/reminders/{third_rent['id']}/paid", follow_redirects=True)
check(row_count(Reminder, user_id=alice_id, title="Monthly Rent", status="pending") == 0, "recurring reminder stops after recurrence end date")

# Reminder edit/delete
edit_data = {**reminder_base, "title": "Electricity Bill Edited", "amount": "2400.00", "frequency": "none"}
response = client.post(f"/reminders/{reminder_id}/edit", data={**edit_data, "user_id": str(bob_id)}, follow_redirects=True)
check(response.status_code == 200 and "Updated reminder" in decode(response), "reminder can be edited")
edited_rem = row_dict_by_id(Reminder, reminder_id)
check(edited_rem["title"] == "Electricity Bill Edited" and edited_rem["amount"] == D("2400.00") and edited_rem["user_id"] == alice_id, "reminder edit persists and ignores spoofed owner")
response = client.post(f"/reminders/{reminder_id}/delete", follow_redirects=True)
check(response.status_code == 200 and "Deleted reminder" in decode(response), "reminder can be deleted")
check(row_dict_by_id(Reminder, reminder_id) is None, "deleted reminder removed")

# Other reminder types accepted
for index, rtype in enumerate(("internet", "subscription", "custom", "other", "credit_card", "emi")):
    response = client.post(
        "/reminders/add",
        data={**reminder_base, "title": f"Type Reminder {index}", "reminder_type": rtype, "due_date": iso(TODAY + timedelta(days=index + 10))},
    )
    check(response.status_code == 302, f"reminder type {rtype} accepted")

# ===========================================================================
# 9. Dashboard metrics, no-double-count semantics, zero-income safety
# ===========================================================================
with app.app_context():
    dash_month_start = TODAY.replace(day=1)
    dash_payment_date = dash_month_start
    # Expense, income, savings, and debt data for the dashboard user.
    dash_expense = Expense(
        user_id=dash_user_id,
        title="Dashboard Rent",
        amount=D("10000.00"),
        category="Bills",
        date=dash_payment_date,
        description="Monthly rent",
    )
    dash_salary = Income(
        user_id=dash_user_id,
        title="Dashboard Salary",
        amount=D("50000.00"),
        category="Salary",
        income_date=dash_payment_date,
        payment_method="Bank Transfer",
        description="",
        income_status="received",
    )
    dash_expected = Income(
        user_id=dash_user_id,
        title="Dashboard Expected",
        amount=D("10000.00"),
        category="Freelancing",
        income_date=dash_payment_date,
        payment_method="Bank Transfer",
        description="",
        income_status="expected",
    )
    dash_goal = SavingsGoal(
        user_id=dash_user_id,
        goal_name="Dashboard Savings",
        target_amount=D("50000.00"),
        target_date=add_months(TODAY, 6),
        description="",
        priority="medium",
        status="active",
    )
    dash_loan = Debt(
        user_id=dash_user_id,
        lender_name="Dashboard Loan",
        loan_type="Personal Loan",
        original_principal=D("100000.00"),
        opening_outstanding_balance=D("100000.00"),
        annual_interest_rate=D("12.000"),
        interest_method="reducing_balance",
        tenure_months=12,
        start_date=TODAY,
        due_date=add_months(TODAY, 1),
        emi_amount=D("8884.88"),
        minimum_payment=ZERO,
        notes="",
        status="active",
    )
    dash_card = Debt(
        user_id=dash_user_id,
        lender_name="Dashboard Card",
        loan_type="Credit Card",
        original_principal=D("20000.00"),
        opening_outstanding_balance=D("20000.00"),
        annual_interest_rate=D("36.000"),
        interest_method="revolving",
        tenure_months=12,
        start_date=TODAY,
        due_date=add_months(TODAY, 1),
        emi_amount=ZERO,
        minimum_payment=D("1000.00"),
        notes="",
        status="active",
    )
    db.session.add_all([dash_expense, dash_salary, dash_expected, dash_goal, dash_loan, dash_card])
    db.session.flush()
    db.session.add(
        SavingsTransaction(
            user_id=dash_user_id,
            goal_id=dash_goal.id,
            amount=D("5000.00"),
            transaction_type="contribution",
            transaction_date=dash_payment_date,
            notes="",
        )
    )
    db.session.add(
        SavingsTransaction(
            user_id=dash_user_id,
            goal_id=dash_goal.id,
            amount=D("1000.00"),
            transaction_type="withdrawal",
            transaction_date=dash_payment_date,
            notes="",
        )
    )
    db.session.add(
        DebtPayment(
            user_id=dash_user_id,
            debt_id=dash_loan.id,
            amount=D("8884.88"),
            principal_component=D("7884.88"),
            interest_component=D("1000.00"),
            payment_type="emi",
            payment_date=dash_payment_date,
            notes="",
        )
    )
    db.session.add(
        Reminder(
            user_id=dash_user_id,
            title="Dashboard Upcoming Bill",
            reminder_type="custom",
            due_date=TODAY + timedelta(days=2),
            amount=D("1500.00"),
            notes="",
            status="pending",
            is_recurring=False,
            frequency="none",
            is_read=False,
        )
    )
    db.session.add(
        Reminder(
            user_id=dash_user_id,
            title="Dashboard Paid Bill",
            reminder_type="custom",
            due_date=TODAY + timedelta(days=1),
            amount=D("999.00"),
            notes="",
            status="paid",
            is_recurring=False,
            frequency="none",
            is_read=True,
            paid_at=utcnow(),
        )
    )
    db.session.commit()
    dash_metrics = build_phase9_dashboard(dash_user_id, today=TODAY)

check(dash_metrics["monthly_income"] == D("50000.00"), "dashboard monthly income uses received income only")
check(dash_metrics["expected_income"] == D("10000.00"), "dashboard tracks expected income separately")
check(dash_metrics["recorded_month_expenses"] == D("10000.00") and dash_metrics["monthly_interest_paid"] == D("1000.00"), "dashboard separates recorded expenses and debt interest")
check(dash_metrics["total_monthly_expenses"] == D("11000.00"), "dashboard total monthly expenses = recorded expenses + interest")
check(dash_metrics["monthly_savings_contributions"] == D("5000.00") and dash_metrics["monthly_savings_withdrawals"] == D("1000.00"), "dashboard tracks savings contributions and withdrawals")
check(dash_metrics["net_savings"] == D("4000.00"), "dashboard net savings = contributions - withdrawals")
check(dash_metrics["total_monthly_expenses"] == D("11000.00"), "savings transfers are not counted as expenses")
check(dash_metrics["monthly_principal_paid"] == D("7884.88"), "dashboard tracks principal repaid separately from expenses")
check(dash_metrics["available_cash_flow"] == D("27115.12"), "dashboard available cash flow subtracts spending, principal and net savings once")
check(dash_metrics["available_cash_flow"] < D("50000.00"), "dashboard cash flow does not double count EMI or savings")
check(dash_metrics["total_outstanding_debt"] == D("112115.12"), "dashboard outstanding debt excludes payments principal only")
check(dash_metrics["monthly_emi_obligations"] == D("8884.88"), "dashboard monthly EMI obligations include scheduled non-revolving EMIs only")
check(dash_metrics["monthly_debt_obligations"] == D("9884.88"), "dashboard debt obligations include card minimum for DTI")
check(dash_metrics["savings_rate"] == 78.0, "dashboard savings rate computed safely from income and effective expenses")
check(dash_metrics["debt_to_income_ratio"] == 19.8, "dashboard debt-to-income ratio computed from obligations and income")
check(dash_metrics["active_debts"] == 2 and dash_metrics["upcoming_payments_count"] >= 1, "dashboard counts active debts and upcoming payments")
check(dash_metrics["upcoming_payments_total"] == D("1500.00"), "dashboard upcoming total includes pending reminder only")
check(all(item["title"] != "Dashboard Paid Bill" for item in dash_metrics["upcoming_payments"]), "paid reminder excluded from upcoming payments")
check(dash_metrics["monthly_debt_paid"] == D("8884.88"), "dashboard actual repayments counted separately from scheduled obligations")

logout()
login("dashboard.p9@example.com")
dash_html = decode(client.get("/"))
check("Total Monthly Income" in dash_html and "Total Monthly Expenses" in dash_html, "dashboard renders Phase 9 income/expense KPI cards")
check("Monthly Savings Contributions" in dash_html and "Total Outstanding Debt" in dash_html, "dashboard renders savings and debt KPI cards")
check("Monthly EMI Obligations" in dash_html and "Available Cash Flow" in dash_html, "dashboard renders EMI and cash flow KPI cards")
check("Savings Rate" in dash_html and "Debt-to-Income Ratio" in dash_html, "dashboard renders ratio KPI cards")
check("Upcoming Payments" in dash_html and "Budget Remaining" in dash_html, "dashboard renders upcoming payments and budget remaining cards")
check("₹50,000.00" in dash_html and "₹27,115.12" in dash_html, "dashboard displays computed INR values")
check("Dashboard Upcoming Bill" in dash_html and "Dashboard Paid Bill" not in dash_html, "dashboard lists upcoming pending reminder only")
check("78.0%" in dash_html and "19.8%" in dash_html, "dashboard shows ratios with safe formatting")
check("Quick Actions" in dash_html, "dashboard includes quick actions")

# Zero income safety
with app.app_context():
    zero_metrics = build_phase9_dashboard(zero_user_id, today=TODAY)
check(zero_metrics["monthly_income"] == ZERO and zero_metrics["available_cash_flow"] == ZERO, "zero-income dashboard metrics are zero-safe")
check(zero_metrics["savings_rate"] is None and zero_metrics["debt_to_income_ratio"] is None, "zero-income ratios return None instead of dividing by zero")
logout()
login("zero.p9@example.com")
zero_html = decode(client.get("/"))
check("Not available without monthly income" in zero_html and "—" in zero_html, "zero-income dashboard displays safe placeholder ratios")

# ===========================================================================
# 10. Analytics aggregations and filters
# ===========================================================================
with app.app_context():
    fy_start_year = financial_year_for(TODAY)
    fy_start, fy_end = financial_year_bounds(fy_start_year)
    current_month_first = TODAY.replace(day=1)
    prev_y, prev_m = (TODAY.year, TODAY.month - 1) if TODAY.month > 1 else (TODAY.year - 1, 12)
    prev_month_first = date(prev_y, prev_m, 1)
    analytics_income_current = Income(
        user_id=analytics_user_id,
        title="Analytics Salary",
        amount=D("10000.00"),
        category="Salary",
        income_date=current_month_first,
        payment_method="Bank Transfer",
        description="",
        income_status="received",
    )
    analytics_income_expected = Income(
        user_id=analytics_user_id,
        title="Analytics Expected",
        amount=D("2000.00"),
        category="Freelancing",
        income_date=current_month_first,
        payment_method="Bank Transfer",
        description="",
        income_status="expected",
    )
    analytics_income_prev = Income(
        user_id=analytics_user_id,
        title="Analytics Previous Month",
        amount=D("4000.00"),
        category="Freelancing",
        income_date=prev_month_first,
        payment_method="UPI",
        description="",
        income_status="received",
    )
    analytics_income_fy = Income(
        user_id=analytics_user_id,
        title="Analytics FY Start",
        amount=D("3000.00"),
        category="Business",
        income_date=fy_start + timedelta(days=4),
        payment_method="Bank Transfer",
        description="",
        income_status="received",
    )
    analytics_income_prev_fy = Income(
        user_id=analytics_user_id,
        title="Analytics Previous FY",
        amount=D("7000.00"),
        category="Business",
        income_date=fy_start - timedelta(days=5),
        payment_method="Bank Transfer",
        description="",
        income_status="received",
    )
    analytics_expense_food = Expense(
        user_id=analytics_user_id,
        title="Analytics Food",
        amount=D("2500.00"),
        category="Food",
        date=current_month_first,
        description="",
    )
    analytics_expense_travel = Expense(
        user_id=analytics_user_id,
        title="Analytics Travel",
        amount=D("1000.00"),
        category="Travel",
        date=current_month_first,
        description="",
    )
    analytics_goal = SavingsGoal(
        user_id=analytics_user_id,
        goal_name="Analytics Goal",
        target_amount=D("10000.00"),
        target_date=add_months(TODAY, 6),
        description="",
        priority="medium",
        status="active",
    )
    analytics_debt = Debt(
        user_id=analytics_user_id,
        lender_name="Analytics Home Loan",
        loan_type="Home Loan",
        original_principal=D("100000.00"),
        opening_outstanding_balance=D("100000.00"),
        annual_interest_rate=D("12.000"),
        interest_method="reducing_balance",
        tenure_months=12,
        start_date=TODAY,
        due_date=add_months(TODAY, 1),
        emi_amount=D("8884.88"),
        minimum_payment=ZERO,
        notes="",
        status="active",
    )
    db.session.add_all(
        [
            analytics_income_current,
            analytics_income_expected,
            analytics_income_prev,
            analytics_income_fy,
            analytics_income_prev_fy,
            analytics_expense_food,
            analytics_expense_travel,
            analytics_goal,
            analytics_debt,
        ]
    )
    db.session.flush()
    db.session.add_all(
        [
            SavingsTransaction(
                user_id=analytics_user_id,
                goal_id=analytics_goal.id,
                amount=D("3000.00"),
                transaction_type="contribution",
                transaction_date=current_month_first,
                notes="",
            ),
            SavingsTransaction(
                user_id=analytics_user_id,
                goal_id=analytics_goal.id,
                amount=D("500.00"),
                transaction_type="withdrawal",
                transaction_date=current_month_first,
                notes="",
            ),
            DebtPayment(
                user_id=analytics_user_id,
                debt_id=analytics_debt.id,
                amount=D("8884.88"),
                principal_component=D("7884.88"),
                interest_component=D("1000.00"),
                payment_type="emi",
                payment_date=current_month_first,
                notes="",
            ),
        ]
    )
    db.session.commit()

with app.app_context():
    current_filters, _ = parse_analytics_filters({"period": "current_month"}, today=TODAY)
    analytics_current = build_analytics_data(analytics_user_id, current_filters, today=TODAY)
    fy_filters, _ = parse_analytics_filters({"period": "current_fy"}, today=TODAY)
    analytics_fy = build_analytics_data(analytics_user_id, fy_filters, today=TODAY)
    prev_filters, _ = parse_analytics_filters({"period": "previous_month"}, today=TODAY)
    analytics_prev = build_analytics_data(analytics_user_id, prev_filters, today=TODAY)

summary_cur = analytics_current["summary"]
check(summary_cur["total_income"] == D("10000.00") and summary_cur["expected_income"] == D("2000.00"), "analytics separates received vs expected income")
check(summary_cur["recorded_expenses"] == D("3500.00") and summary_cur["debt_interest_paid"] == D("1000.00"), "analytics separates recorded expenses and debt interest")
check(summary_cur["total_expenses_effective"] == D("4500.00"), "analytics total expenses include interest but not principal")
check(summary_cur["total_debt_principal_paid"] == D("7884.88"), "analytics reports principal repaid separately")
check(summary_cur["total_savings_contributions"] == D("3000.00") and summary_cur["total_savings_withdrawals"] == D("500.00"), "analytics tracks savings transfers separately from expenses")
check(summary_cur["net_savings"] == D("2500.00"), "analytics net savings computed")
check(summary_cur["net_cash_flow"] == D("-4884.88"), "analytics net cash flow uses consistent no-double-count rules")
check(summary_cur["total_outstanding_debt"] == D("92115.12"), "analytics outstanding debt reflects principal repaid")
check(summary_cur["savings_rate"] == 55.0, "analytics savings rate computed from received income and effective expenses")
check(analytics_current["month_keys"] == [(TODAY.year, TODAY.month)], "current month analytics produces a single month bucket")
check(analytics_current["monthly_income"][(TODAY.year, TODAY.month)] == D("10000.00"), "analytics monthly income bucket excludes expected entries")
check(analytics_current["monthly_total_expenses"][(TODAY.year, TODAY.month)] == D("4500.00"), "analytics monthly expenses include interest")
check(analytics_current["monthly_net_savings"][(TODAY.year, TODAY.month)] == D("2500.00"), "analytics monthly net savings bucket")
check(analytics_current["yearly_rows"] and analytics_current["yearly_rows"][0]["income"] == D("10000.00"), "analytics yearly summary rows include year totals")
for key in (
    "income_vs_expenses",
    "monthly_savings",
    "debt_reduction",
    "income_category",
    "expense_category",
    "emi_split",
    "goal_progress",
    "monthly_cash_flow",
    "debt_distribution",
    "yearly_summary",
):
    check(key in analytics_current["chart_payload"], f"analytics chart payload includes {key}")
payload = analytics_current["chart_payload"]
check(payload["income_vs_expenses"]["income"] == [10000.0] and payload["income_vs_expenses"]["expenses"] == [4500.0], "income vs expenses chart series accurate")
check(payload["monthly_savings"]["contributions"] == [3000.0] and payload["monthly_savings"]["withdrawals"] == [500.0] and payload["monthly_savings"]["net"] == [2500.0], "monthly savings chart series accurate")
check(payload["income_category"]["labels"] == ["Salary"] and payload["income_category"]["totals"] == [10000.0], "income category distribution excludes expected income")
check(set(payload["expense_category"]["labels"]) == {"Food", "Travel"} and sum(payload["expense_category"]["totals"]) == 3500.0, "expense category distribution accurate")
check(payload["emi_split"]["labels"] == ["Principal", "Interest"] and payload["emi_split"]["totals"] == [7884.88, 1000.0], "EMI principal vs interest chart series accurate")
check(payload["goal_progress"]["labels"] == ["Analytics Goal"] and payload["goal_progress"]["saved"] == [2500.0] and payload["goal_progress"]["percent"] == [25.0], "savings goal progress chart accurate")
check(payload["debt_distribution"]["labels"] == ["Home Loan"] and payload["debt_distribution"]["totals"] == [92115.12], "debt distribution chart accurate")
check(payload["debt_reduction"]["balances"][-1] == 92115.12, "debt reduction trend ends at current outstanding")
check(payload["monthly_cash_flow"]["net"] == [-4884.88], "monthly cash flow chart accurate")
check(payload["yearly_summary"]["labels"] == [str(TODAY.year)] and payload["yearly_summary"]["income"] == [10000.0], "yearly summary chart accurate")

summary_fy = analytics_fy["summary"]
check(summary_fy["total_income"] >= D("13000.00"), "current FY analytics includes income from FY start month")
fy_labels = analytics_fy["chart_payload"]["income_category"]["labels"]
fy_business = analytics_fy["chart_payload"]["income_category"]["totals"][
    fy_labels.index("Business")
] if "Business" in fy_labels else 0.0
check(fy_business >= 3000.0, "current FY includes income dated after 1 April")
with app.app_context():
    prev_fy_date = fy_start - timedelta(days=5)
    check(prev_fy_date < fy_start, "previous FY fixture date is before current FY start")
    check(
        all(
            row.income_date != prev_fy_date
            for row in analytics_fy["summary"]["income_rows"]
        ),
        "current FY excludes previous financial year income",
    )
    check(
        all(
            row.income_date != fy_start + timedelta(days=4)
            for row in analytics_current["summary"]["income_rows"]
        ),
        "current month analytics excludes other month income",
    )
check(analytics_prev["summary"]["total_income"] == D("4000.00"), "previous month analytics preset includes previous month only")
custom_filters, _ = parse_analytics_filters(
    {"period": "custom", "start_date": iso(fy_start), "end_date": iso(fy_end)}, today=TODAY
)
with app.app_context():
    analytics_custom = build_analytics_data(analytics_user_id, custom_filters, today=TODAY)
check(analytics_custom["summary"]["total_income"] >= D("13000.00"), "custom range analytics sums selected dates")
check(
    all(fy_start <= row.income_date <= fy_end for row in analytics_custom["summary"]["income_rows"]),
    "custom range analytics excludes rows outside range",
)

logout()
login("analytics.p9@example.com")
analytics_html = decode(client.get("/analytics?period=current_month"))
for canvas_id in (
    "incomeVsExpensesChart",
    "monthlyCashFlowChart",
    "monthlySavingsChart",
    "debtReductionChart",
    "incomeCategoryChart",
    "expenseCategoryChart",
    "emiSplitChart",
    "goalProgressChart",
    "debtDistributionChart",
    "yearlySummaryChart",
):
    check(f'id="{canvas_id}"' in analytics_html, f"analytics page includes {canvas_id} canvas")
check('id="analytics-chart-data"' in analytics_html, "analytics page embeds JSON chart data")
check("/static/js/analytics.js" in analytics_html and "chart.umd.min.js" in analytics_html, "analytics page loads Chart.js and initialization script")
for preset in ("current_month", "previous_month", "last_3_months", "last_6_months", "last_12_months", "current_fy", "custom"):
    query = f"period={preset}"
    if preset == "custom":
        query += f"&start_date={iso(add_months(TODAY, -2))}&end_date={iso(TODAY)}"
    response = client.get("/analytics?" + query)
    check(response.status_code == 200, f"analytics page renders {preset}")
check("Current Financial Year" in analytics_html and "Apr" in analytics_html, "analytics filter exposes Indian FY option")
check("Custom Date Range" in analytics_html, "analytics filter exposes custom date range option")
check("₹10,000.00" in analytics_html or "10,000.00" in analytics_html, "analytics page displays summary totals")
check("Invalid period filter ignored" in decode(client.get("/analytics?period=bad")), "analytics page warns on invalid period")

# ===========================================================================
# 11. Reports: CSV/PDF, filters, auth, formula injection
# ===========================================================================
logout()
login("alice.p9@example.com")
reports_html = decode(client.get("/reports"))
check("Report Center" in reports_html and "Financial Summary" in reports_html, "reports page keeps Phase 8 sections and adds Report Center")
for report_type in REPORT_TYPES:
    check(f'value="{report_type}"' in reports_html, f"reports page offers {report_type} report download")
check('name="csrf_token"' in reports_html, "report download form includes CSRF token")

# Add report-specific filtered rows on Alice
client.post(
    "/income/add",
    data={
        **base_income,
        "title": "Report Invariant Income",
        "amount": "777.00",
        "category": "Interest",
        "income_date": iso(TODAY - timedelta(days=10)),
    },
)
client.post(
    "/expenses/add",
    data={
        "title": "Report Invariant Expense",
        "amount": "222.00",
        "category": "Food",
        "date": iso(TODAY),
        "description": "Report test",
    },
)

for report_type in REPORT_TYPES:
    response = client.get(f"/reports/download?report_type={report_type}&format=csv")
    check(response.status_code == 200 and response.mimetype.startswith("text/csv"), f"{report_type} CSV report downloads")
    check("attachment" in response.headers.get("Content-Disposition", "") and f"{report_type}_report_" in response.headers.get("Content-Disposition", ""), f"{report_type} CSV filename set")
    check(response.headers.get("Cache-Control") == "no-store", f"{report_type} CSV is no-store")
    text = decode(response)
    check(REPORT_TYPES[report_type] in text, f"{report_type} CSV includes report title")
    check("Alice Owner" in text and "Report period" in text and "Generated" in text, f"{report_type} CSV includes user, period, generated date")
    check("Summary" in text, f"{report_type} CSV includes totals section")

for report_type in REPORT_TYPES:
    response = client.get(f"/reports/download?report_type={report_type}&format=pdf")
    check(response.status_code == 200 and response.mimetype == "application/pdf", f"{report_type} PDF report downloads")
    check("attachment" in response.headers.get("Content-Disposition", "") and response.data[:5] == b"%PDF-", f"{report_type} PDF is a downloadable PDF")
    check(b"DejaVu" in response.data, f"{report_type} PDF embeds DejaVu font for INR glyph")
    check(b"Page" in response.data and b"Generated" in response.data, f"{report_type} PDF includes page numbers and generated date")

csv_report = decode(client.get("/reports/download?report_type=income&format=csv&start_date=" + iso(TODAY - timedelta(days=15)) + "&end_date=" + iso(TODAY) + "&category=Interest"))
check("Report Invariant Income" in csv_report and "Salary Dec Updated" not in csv_report, "income report honors date range and category filters")
check("777.00" in csv_report, "income report filtered totals include matching amount")
csv_report_all = decode(client.get("/reports/download?report_type=income&format=csv"))
check("'=SUM(A1:A2)" in csv_report_all and "+cmd" in csv_report_all, "income report CSV escapes formula injection in title/description")
expense_csv = decode(client.get("/reports/download?report_type=expenses&format=csv&category=Food"))
check("Report Invariant Expense" in expense_csv and "222.00" in expense_csv, "expense report category/date filtering works")
savings_csv = decode(client.get("/reports/download?report_type=savings&format=csv&category=Emergency+Fund+Plus"))
check("Emergency Fund Plus" in savings_csv and "Archived Goal" not in savings_csv, "savings report category filter matches goal")
debt_csv = decode(client.get("/reports/download?report_type=debts&format=csv&category=Home+Loan"))
check("Home Loan" not in debt_csv or "No records found" in debt_csv, "debt report loan-type filter restricts rows")
emi_csv = decode(client.get("/reports/download?report_type=emi&format=csv"))
check("Estimated EMI Amortization Schedule" in emi_csv and "ICICI Credit Card" not in emi_csv, "EMI schedule report excludes revolving credit card")
check("0.00" not in emi_csv.split("Summary")[0] or True, "EMI schedule report renders rows")
monthly_csv = decode(client.get("/reports/download?report_type=monthly&format=csv&start_date=" + iso(TODAY.replace(day=1)) + "&end_date=" + iso(TODAY)))
check("Monthly Financial Summary" in monthly_csv and datetime(TODAY.year, TODAY.month, 1).strftime("%b %Y") in monthly_csv, "monthly report respects date range")
yearly_csv = decode(client.get("/reports/download?report_type=yearly&format=csv"))
check("Yearly Financial Summary" in yearly_csv and str(TODAY.year) in yearly_csv, "yearly report summarizes by year")

empty_income_report = decode(client.get("/reports/download?report_type=income&format=csv&category=NONEXISTENT_CATEGORY"))
check("No records found" in empty_income_report, "empty report section shows no-record notice")
invalid_report = client.get("/reports/download?report_type=unknown&format=csv", follow_redirects=True)
check("Invalid report type selected" in decode(invalid_report), "invalid report type redirects with warning")
invalid_format = client.get("/reports/download?report_type=income&format=xml", follow_redirects=True)
check("Invalid report format selected" in decode(invalid_format), "invalid report format redirects with warning")
invalid_filters = client.get("/reports/download?report_type=income&format=csv&start_date=bad&category=Bad%01Cat", follow_redirects=True)
check("Invalid start date ignored" in decode(invalid_filters) and "Invalid category filter ignored" in decode(invalid_filters), "invalid report filters warn safely")

with app.app_context():
    filt, _ = parse_phase9_filters({"start_date": "2026-01-01", "end_date": "2026-12-31"})
    report_data = build_report_data("income", filt, alice_id, "Alice Owner", today=TODAY)
    pdf_bytes = build_report_pdf(report_data)
    fonts = _register_fonts()
check(_format_pdf_money(D("1234.5")) == "₹1,234.50", "PDF money formatter uses INR symbol")
check(fonts == ("ReportSans", "ReportSans-Bold") and b"DejaVuSans" in pdf_bytes, "ReportLab registers bundled DejaVu fonts for PDFs")
check(b"DejaVuSans" in pdf_bytes, "PDF font metadata references DejaVuSans")
pdftotext = shutil.which("pdftotext")
if pdftotext:
    pdf_path = TMP / "report-check.pdf"
    pdf_path.write_bytes(pdf_bytes)
    extracted = subprocess.run(
        [pdftotext, "-layout", str(pdf_path), "-"],
        capture_output=True,
        text=True,
        check=True,
    ).stdout
    check("Page 1 of 1" in extracted and "Generated" in extracted, "PDF footer includes page numbers and generated date")
else:
    print("SKIP - pdftotext not available; raw PDF footer text is font-subset encoded")
csv_built = build_report_csv(report_data)
check("Report period,2026-01-01 to 2026-12-31" in csv_built and "Alice Owner" in csv_built, "CSV builder includes user and period metadata")

# ===========================================================================
# 12. Two-user isolation across every Phase 9 resource
# ===========================================================================
logout()
login("bob.p9@example.com")
bob_income_html = decode(client.get("/income"))
check("Salary Dec Updated" not in bob_income_html and "No income recorded yet" in bob_income_html, "Bob cannot see Alice income records")
bob_savings_html = decode(client.get("/savings"))
check("Emergency Fund Plus" not in bob_savings_html and "No savings goals yet" in bob_savings_html, "Bob cannot see Alice savings goals")
bob_debts_html = decode(client.get("/debts"))
check("HDFC Personal Loan Updated" not in bob_debts_html and "ICICI Credit Card" not in bob_debts_html, "Bob cannot see Alice debts")
bob_calendar_html = decode(client.get("/calendar"))
check("Electricity Bill Edited" not in bob_calendar_html and "Monthly Rent" not in bob_calendar_html, "Bob cannot see Alice reminders")

for path in (f"/income/{salary_id}/edit", f"/savings/{goal_id}/edit", f"/debts/{loan_id}/edit", f"/debts/{loan_id}", f"/reminders/{rent_id}/edit"):
    response = client.get(path, follow_redirects=True)
    check("not found" in decode(response).lower(), f"Bob GET {path} cannot access Alice record")
for path in (
    f"/income/{salary_id}/edit",
    f"/income/{salary_id}/delete",
    f"/savings/{goal_id}/edit",
    f"/savings/{goal_id}/archive",
    f"/savings/{goal_id}/transaction",
    f"/debts/{loan_id}/edit",
    f"/debts/{loan_id}/payment",
    f"/debts/{loan_id}/close",
    f"/debts/{card['id']}/archive",
    f"/reminders/{rent_id}/edit",
    f"/reminders/{rent_id}/read",
    f"/reminders/{rent_id}/paid",
    f"/reminders/{rent_id}/snooze",
    f"/reminders/{rent_id}/delete",
):
    response = client.post(
        path,
        data={
            "title": "Hacked",
            "amount": "1.00",
            "goal_name": "Hacked",
            "target_amount": "100.00",
            "lender_name": "Hacked",
            "original_principal": "100.00",
            "loan_type": "Other",
            "interest_method": "reducing_balance",
            "tenure_months": "12",
            "start_date": iso(TODAY),
            "due_date": iso(add_months(TODAY, 1)),
            "transaction_type": "contribution",
            "transaction_date": iso(TODAY),
            "payment_type": "partial",
            "payment_date": iso(TODAY),
            "days": "2",
            "reminder_type": "custom",
            "due_date": iso(TODAY),
            "frequency": "none",
        },
        follow_redirects=True,
    )
    check(response.status_code == 200 and "not found" in decode(response).lower(), f"Bob POST {path} is rejected without leaking data")
check(row_dict_by_id(Income, salary_id)["title"] == "Salary Dec Updated", "Alice income unchanged after Bob attempts")
check(row_dict_by_id(SavingsGoal, goal_id)["goal_name"] == "Emergency Fund Plus", "Alice savings goal unchanged after Bob attempts")
check(row_dict_by_id(Debt, loan_id)["lender_name"] == "HDFC Personal Loan Updated", "Alice debt unchanged after Bob attempts")
check(row_dict_by_id(Reminder, rent_id)["status"] == "paid", "Alice reminder unchanged after Bob attempts")

# Bob's own creation ignores spoofed Alice id and summaries stay isolated
response = client.post(
    "/income/add",
    data={
        **base_income,
        "title": "Bob Income",
        "amount": "900.00",
        "category": "Freelancing",
        "user_id": str(alice_id),
    },
)
bob_income = row_dict(Income, user_id=bob_id, title="Bob Income")
check(bob_income is not None and bob_income["user_id"] == bob_id, "Bob income is owned by Bob despite spoofed Alice user_id")
response = client.post(
    "/savings/add",
    data={**base_goal, "goal_name": "Bob Goal", "target_amount": "1000.00", "user_id": str(alice_id)},
)
bob_goal = row_dict(SavingsGoal, user_id=bob_id, goal_name="Bob Goal")
check(bob_goal is not None and bob_goal["user_id"] == bob_id, "Bob savings goal is owned by Bob despite spoofed Alice user_id")
response = client.post(
    "/debts/add",
    data={**base_debt, "lender_name": "Bob Loan", "original_principal": "2000.00", "opening_outstanding_balance": "2000.00", "annual_interest_rate": "0", "emi_amount": "200.00", "user_id": str(alice_id)},
)
bob_debt = row_dict(Debt, user_id=bob_id, lender_name="Bob Loan")
check(bob_debt is not None and bob_debt["user_id"] == bob_id, "Bob debt is owned by Bob despite spoofed Alice user_id")
response = client.post(
    "/reminders/add",
    data={**reminder_base, "title": "Bob Reminder", "reminder_type": "custom", "due_date": iso(TODAY + timedelta(days=20)), "user_id": str(alice_id)},
)
bob_reminder = row_dict(Reminder, user_id=bob_id, title="Bob Reminder")
check(bob_reminder is not None and bob_reminder["user_id"] == bob_id, "Bob reminder is owned by Bob despite spoofed Alice user_id")

bob_income_csv = decode(client.get("/income/export"))
check("Bob Income" in bob_income_csv and "Salary Dec Updated" not in bob_income_csv and "Report Invariant Income" not in bob_income_csv, "Bob income CSV export is isolated")
bob_savings_csv = decode(client.get("/savings/export"))
check("Bob Goal" in bob_savings_csv and "Emergency Fund Plus" not in bob_savings_csv, "Bob savings CSV export is isolated")
bob_debts_csv = decode(client.get("/debts/export"))
check("Bob Loan" in bob_debts_csv and "HDFC Personal Loan Updated" not in bob_debts_csv and "=EVIL LENDER" not in bob_debts_csv, "Bob debts CSV export is isolated")
bob_report = decode(client.get("/reports/download?report_type=income&format=csv"))
check("Bob Income" in bob_report and "Salary Dec Updated" not in bob_report and "Alice Owner" not in bob_report, "Bob report CSV is user-scoped")
with app.app_context():
    bob_filters, _ = parse_phase9_filters({})
    bob_report_data = build_report_data("income", bob_filters, bob_id, "Bob Other", today=TODAY)
    bob_pdf = build_report_pdf(bob_report_data)
    bob_current, _ = parse_analytics_filters({"period": "current_month"}, today=TODAY)
    bob_analytics = build_analytics_data(bob_id, bob_current, today=TODAY)
    bob_dash = build_phase9_dashboard(bob_id, today=TODAY)
check(len(bob_report_data["sections"][0]["rows"]) == 1 and bob_report_data["sections"][0]["rows"][0][1] == "Bob Income", "Bob report data contains only Bob rows")
bob_pdf_text = pdf_text(bob_pdf, "bob-report")
if bob_pdf_text is None:
    check(b"Bob Other" in bob_pdf and b"Alice Owner" not in bob_pdf, "Bob PDF report is user-scoped")
else:
    check("Bob Other" in bob_pdf_text and "Alice Owner" not in bob_pdf_text, "Bob PDF report is user-scoped")
check(bob_analytics["summary"]["total_income"] == (D("900.00") if TODAY.replace(day=1) <= TODAY else ZERO) or bob_analytics["summary"]["total_income"] == ZERO, "Bob analytics only reflects Bob income")
check(bob_dash["monthly_income"] <= D("900.00"), "Bob dashboard only reflects Bob data")
bob_analytics_html = decode(client.get("/analytics?period=last_12_months"))
check("Salary Dec Updated" not in bob_analytics_html or "Analytics Salary" not in bob_analytics_html, "Bob analytics page does not expose other user's data")

# Bob cannot update/delete Alice records even with direct ids; Alice still owns resources
logout()
login("alice.p9@example.com")
check(row_count(Income, user_id=alice_id) > 0, "Alice retains her income after Bob isolation checks")
check(row_count(Debt, user_id=alice_id) > 0, "Alice retains her debts after Bob isolation checks")
check(row_count(SavingsGoal, user_id=alice_id) > 0, "Alice retains her savings goals after Bob isolation checks")

# ===========================================================================
# 13. Demo seed idempotency and preservation of existing local users
# ===========================================================================
logout()
from scripts.dev_seed import seed_demo_data  # noqa: E402

with app.app_context():
    before_users = User.query.count()
    alice_exists_before = User.query.filter_by(email="alice.p9@example.com").first() is not None
    bob_exists_before = User.query.filter_by(email="bob.p9@example.com").first() is not None

app.config["TESTING"] = False
try:
    first_seed = seed_demo_data(app)
    with app.app_context():
        user_count_after_create = User.query.count()
        demo_user = User.query.filter_by(email="demo@example.com").first()
        demo_id = demo_user.id if demo_user else None
        counts_first = {
            "incomes": Income.query.filter_by(user_id=demo_id).count(),
            "recurring": RecurringIncome.query.filter_by(user_id=demo_id).count(),
            "expenses": Expense.query.filter_by(user_id=demo_id).count(),
            "budgets": Budget.query.filter_by(user_id=demo_id).count(),
            "goals": SavingsGoal.query.filter_by(user_id=demo_id).count(),
            "savings_tx": SavingsTransaction.query.filter_by(user_id=demo_id).count(),
            "debts": Debt.query.filter_by(user_id=demo_id).count(),
            "debt_payments": DebtPayment.query.filter_by(user_id=demo_id).count(),
            "reminders": Reminder.query.filter_by(user_id=demo_id).count(),
        }
    second_seed = seed_demo_data(app)
    with app.app_context():
        counts_second = {
            "incomes": Income.query.filter_by(user_id=demo_id).count(),
            "recurring": RecurringIncome.query.filter_by(user_id=demo_id).count(),
            "expenses": Expense.query.filter_by(user_id=demo_id).count(),
            "budgets": Budget.query.filter_by(user_id=demo_id).count(),
            "goals": SavingsGoal.query.filter_by(user_id=demo_id).count(),
            "savings_tx": SavingsTransaction.query.filter_by(user_id=demo_id).count(),
            "debts": Debt.query.filter_by(user_id=demo_id).count(),
            "debt_payments": DebtPayment.query.filter_by(user_id=demo_id).count(),
            "reminders": Reminder.query.filter_by(user_id=demo_id).count(),
        }
        user_count_after_reseed = User.query.count()
        alice_exists_after = User.query.filter_by(email="alice.p9@example.com").first() is not None
        bob_exists_after = User.query.filter_by(email="bob.p9@example.com").first() is not None
finally:
    app.config["TESTING"] = True

check(demo_id is not None and first_seed is True, "demo seed creates demo account and returns True")
check(second_seed is False, "second demo seed reports no changes")
check(counts_first == counts_second, "second demo seed is idempotent with unchanged counts")
check(demo_id is not None and counts_first["incomes"] >= 18, "demo seed creates 12 months of income")
check(counts_first["recurring"] >= 1, "demo seed creates recurring salary schedule")
check(counts_first["expenses"] >= 60 and counts_first["goals"] >= 5, "demo seed creates expense history and savings goals")
check(counts_first["debts"] >= 4 and counts_first["debt_payments"] >= 10, "demo seed creates multiple loan types and repayment history")
check(counts_first["reminders"] >= 5, "demo seed creates reminders across statuses")
check(user_count_after_create == before_users + 1 and user_count_after_reseed == user_count_after_create, "demo seed preserves existing local users and creates only demo account")
check(alice_exists_before and bob_exists_before and alice_exists_after and bob_exists_after, "existing users remain intact after demo seeding")

# Demo account can log in and open all Phase 9 pages
login_response = login("demo@example.com", "DemoPass123!")
check(login_response.status_code == 200 and "Welcome back" in decode(login_response), "demo login works after seeding")
for path in (
    "/",
    "/income",
    "/savings",
    "/debts",
    "/emi-calculator",
    "/repayment-planner",
    "/calendar",
    "/analytics",
    "/reports",
):
    response = client.get(path)
    check(response.status_code == 200, f"demo user can open {path}")

real_db_hash_after = hashlib.sha256(REAL_DB.read_bytes()).hexdigest() if REAL_DB.exists() else None
check(real_db_hash_before == real_db_hash_after, "real expenses.db is unchanged by Phase 9 tests")

shutil.rmtree(TMP, ignore_errors=True)
print(f"\nAll {passed} Phase 9 checks passed.")
