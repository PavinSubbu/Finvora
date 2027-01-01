"""Phase 10D tests: financial intelligence, insights dashboard, alerts and summaries.

All tests are deterministic and use an isolated temporary SQLite database.
No cloud AI, production database or expenses.db is touched.

Run from repository root: .venv/bin/python tests/phase10d_test.py
"""

import atexit
import hashlib
import json
import os
import pathlib
import re
import secrets
import shutil
import subprocess
import sys
import tempfile
import time
from datetime import date, timedelta
from decimal import Decimal

ROOT = pathlib.Path(__file__).resolve().parents[1]
TMP = pathlib.Path(tempfile.mkdtemp(prefix="cloud-expense-phase10d-"))
atexit.register(shutil.rmtree, TMP, ignore_errors=True)
DB_PATH = TMP / "phase10d-test.db"
REAL_DB = ROOT / "expenses.db"
real_db_hash_before = (
    hashlib.sha256(REAL_DB.read_bytes()).hexdigest() if REAL_DB.exists() else None
)

os.environ["DATABASE_URL"] = f"sqlite:///{DB_PATH}"
os.environ["SECRET_KEY"] = "phase10d-test-secret-key-" + "q" * 20
os.environ["APP_ENV"] = "development"
os.environ["DB_AUTO_CREATE"] = "false"
os.environ["AI_ENABLED"] = "false"
os.environ["AI_PROVIDER"] = "rules"
os.environ["AI_CLOUD_ENABLED"] = "false"
os.environ["AI_CLOUD_FALLBACK"] = "false"
os.environ["AI_CLOUD_OPT_IN"] = "false"
for _key in (
    "RENDER",
    "APP_USERNAME",
    "APP_PASSWORD",
    "SEED_DEMO_DATA",
    "AI_MODEL",
    "OLLAMA_BASE_URL",
    "AI_CLOUD_API_KEY",
    "AI_CLOUD_BASE_URL",
    "AI_CLOUD_MODEL",
    "ASTRA_SYSTEM_PROMPT",
    "AI_THINK",
    "AI_KEEP_ALIVE",
    "AI_NUM_THREADS",
):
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
from flask_migrate import downgrade, upgrade  # noqa: E402
from sqlalchemy import inspect  # noqa: E402

from app.ai import monthly_summary as monthly_summary_module  # noqa: E402
from app.ai.alerts_engine import (  # noqa: E402
    dismiss_alert,
    get_or_create_preferences,
    list_alerts,
    mark_alert_read,
    mark_all_read,
    refresh_alerts,
    snooze_alert,
    update_preferences,
)
from app.ai.anomaly_engine import (  # noqa: E402
    detect_anomalies,
    restore_anomaly_decision,
    set_anomaly_decision,
)
from app.ai.debt_intelligence import debt_intelligence  # noqa: E402
from app.ai.financial_context import answer_for_intent, format_inr  # noqa: E402
from app.ai.financial_health import financial_health_score  # noqa: E402
from app.ai.forecast_metrics import mae, rolling_origin_backtest, wape  # noqa: E402
from app.ai.forecast_service import get_forecast_data  # noqa: E402
from app.ai.insights_cache import clear as clear_insights_cache  # noqa: E402
from app.ai.insights_service import (  # noqa: E402
    build_insights_report_data,
    get_insights_data,
    insights_csv,
    insights_pdf,
    persist_insights_snapshots,
)
from app.ai.intelligence_answers import answer_for_intelligence_intent  # noqa: E402
from app.ai.intent_router import classify_intent  # noqa: E402
from app.ai.monthly_summary import (  # noqa: E402
    generate_monthly_summary,
    monthly_summary_csv,
    monthly_summary_pdf,
)
from app.ai.pattern_engine import detect_recurring_patterns  # noqa: E402
from app.ai.prediction_engine import (  # noqa: E402
    forecast_horizon,
    prediction_interval,
    reliability_label,
    select_forecast_method,
)
from app.ai.savings_intelligence import savings_intelligence  # noqa: E402
from app.ai.spending_analysis import analyze_spending  # noqa: E402
from app.utils.database import db  # noqa: E402
from app.models import (  # noqa: E402
    AIAlert,
    AIAlertPreference,
    AIInsight,
    AIAnomalyDecision,
    Budget,
    Debt,
    DebtPayment,
    Expense,
    FinancialHealthSnapshot,
    ForecastSnapshot,
    Income,
    MonthlyFinancialSummary,
    RateLimit,
    Reminder,
    SavingsGoal,
    SavingsTransaction,
    User,
)
from app.services.planning import add_months  # noqa: E402

app = app_module.app
app.config.update(TESTING=True)
app.config["WTF_CSRF_ENABLED"] = False
app.config["MAIL_BACKEND"] = "test"
app.config["MAIL_OUTBOX"] = []
client = app.test_client()

passed = 0


def check(condition, message):
    global passed
    if not condition:
        print(f"FAIL - {message}")
        raise SystemExit(1)
    passed += 1
    print(f"PASS - {message}")


def create_user(name, email, password="Password123"):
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
            theme="light",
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


def reset_rate_limits():
    with app.app_context():
        RateLimit.query.filter(
            RateLimit.scope.in_(("astra_chat", "astra_action"))
        ).delete(synchronize_session=False)
        db.session.commit()


def parse_sse(text):
    events = []
    for block in text.replace("\r\n", "\n").split("\n\n"):
        if not block.strip():
            continue
        event_name = "message"
        data_lines = []
        for line in block.split("\n"):
            if line.startswith("event:"):
                event_name = line[6:].strip()
            elif line.startswith("data:"):
                data_lines.append(line[5:].strip())
        if not data_lines:
            continue
        try:
            events.append((event_name, json.loads("\n".join(data_lines))))
        except ValueError:
            continue
    return events


def seed_financial_data(user_id):
    today = date(2026, 12, 30)
    with app.app_context():
        if Expense.query.filter_by(user_id=user_id, title="Phase10D Rent").first():
            return
        for back in range(1, 7):
            month_start = add_months(date(2026, 12, 1), -back)
            Exp = date(month_start.year, month_start.month, 1)
            db.session.add_all(
                [
                    Expense(
                        user_id=user_id,
                        title="Phase10D Rent",
                        amount=Decimal("12000.00"),
                        category="Bills",
                        date=Exp.replace(day=3),
                        payment_method="UPI",
                    ),
                    Expense(
                        user_id=user_id,
                        title="Phase10D Food",
                        amount=Decimal("4500.00") + Decimal(back * 150),
                        category="Food",
                        date=Exp.replace(day=8),
                        payment_method="UPI",
                    ),
                    Expense(
                        user_id=user_id,
                        title="Phase10D Groceries",
                        amount=Decimal("3100.00"),
                        category="Food",
                        date=Exp.replace(day=12),
                        payment_method="Cash",
                    ),
                    Expense(
                        user_id=user_id,
                        title="Phase10D Streaming",
                        amount=Decimal("499.00"),
                        category="Entertainment",
                        date=Exp.replace(day=18),
                        payment_method="Card",
                    ),
                    Expense(
                        user_id=user_id,
                        title="Phase10D Shopping",
                        amount=Decimal("1400.00"),
                        category="Shopping",
                        date=Exp.replace(day=22),
                        payment_method="Card",
                    ),
                    Income(
                        user_id=user_id,
                        title=f"Phase10D Salary {back}",
                        amount=Decimal("42000.00"),
                        category="Salary",
                        income_date=Exp.replace(day=1),
                        income_status="received",
                    ),
                ]
            )
        # Current month (as of 2026-12-30).
        db.session.add_all(
            [
                Expense(
                    user_id=user_id,
                    title="Phase10D Rent",
                    amount=Decimal("12000.00"),
                    category="Bills",
                    date=date(2026, 12, 2),
                    payment_method="UPI",
                ),
                Expense(
                    user_id=user_id,
                    title="Phase10D Big TV",
                    amount=Decimal("38000.00"),
                    category="Shopping",
                    date=date(2026, 12, 10),
                    payment_method="Card",
                ),
                Expense(
                    user_id=user_id,
                    title="Phase10D Lunch",
                    amount=Decimal("2500.00"),
                    category="Food",
                    date=date(2026, 12, 11),
                    payment_method="UPI",
                ),
                Expense(
                    user_id=user_id,
                    title="Phase10D Lunch",
                    amount=Decimal("2500.00"),
                    category="Food",
                    date=date(2026, 12, 11),
                    payment_method="UPI",
                ),
                Expense(
                    user_id=user_id,
                    title="Phase10D Streaming",
                    amount=Decimal("499.00"),
                    category="Entertainment",
                    date=date(2026, 12, 18),
                    payment_method="Card",
                ),
                Expense(
                    user_id=user_id,
                    title="Phase10D Streaming",
                    amount=Decimal("499.00"),
                    category="Entertainment",
                    date=date(2026, 12, 18),
                    payment_method="Card",
                ),
                Income(
                    user_id=user_id,
                    title="Phase10D Salary",
                    amount=Decimal("42000.00"),
                    category="Salary",
                    income_date=date(2026, 12, 1),
                    income_status="received",
                ),
                Budget(
                    user_id=user_id,
                    category="",
                    amount=Decimal("20000.00"),
                    year=2026,
                    month=12,
                ),
            ]
        )
        goal = SavingsGoal(
            user_id=user_id,
            goal_name="Phase10D Emergency Fund",
            target_amount=Decimal("100000.00"),
            target_date=date(2027, 6, 30),
            priority="high",
            status="active",
        )
        db.session.add(goal)
        db.session.commit()
        db.session.add(
            SavingsTransaction(
                user_id=user_id,
                goal_id=goal.id,
                amount=Decimal("20000.00"),
                transaction_type="contribution",
                transaction_date=date(2026, 12, 5),
            )
        )
        debt = Debt(
            user_id=user_id,
            lender_name="HDFC Bank",
            loan_type="Personal Loan",
            original_principal=Decimal("120000.00"),
            opening_outstanding_balance=Decimal("100000.00"),
            annual_interest_rate=Decimal("12.5"),
            interest_method="reducing_balance",
            tenure_months=24,
            start_date=date(2026, 1, 5),
            due_date=date(2027, 1, 5),
            emi_amount=Decimal("5000.00"),
            status="active",
        )
        db.session.add(debt)
        db.session.commit()
        db.session.add_all(
            [
                DebtPayment(
                    user_id=user_id,
                    debt_id=debt.id,
                    amount=Decimal("5000.00"),
                    principal_component=Decimal("4000.00"),
                    interest_component=Decimal("1000.00"),
                    payment_date=date(2026, 12, 5),
                ),
                Reminder(
                    user_id=user_id,
                    title="Phase10D Loan EMI",
                    reminder_type="emi",
                    due_date=date(2027, 1, 5),
                    amount=Decimal("5000.00"),
                    status="pending",
                    source_debt_id=debt.id,
                ),
            ]
        )
        db.session.commit()


def main():
    print("== Phase 10D migration verification ==")
    with app.app_context():
        upgrade(directory=str(ROOT / "migrations"))
        engine = db.engine
        inspector = inspect(engine)
        tables = set(inspector.get_table_names())
        expected = {
            "ai_alert_preferences",
            "ai_alerts",
            "ai_anomaly_decisions",
            "ai_insights",
            "financial_health_snapshots",
            "forecast_snapshots",
            "monthly_financial_summaries",
        }
        check(expected.issubset(tables), "migration creates all Phase 10D tables")
        check(
            "ai_alert_preferences" in tables
            and "budget_alert_threshold" in {
                col["name"]
                for col in inspector.get_columns("ai_alert_preferences")
            },
            "migration alert preference columns exist",
        )
        downgrade(directory=str(ROOT / "migrations"), revision="0005_phase10c_finance")
        inspector = inspect(db.engine)
        remaining = set(inspector.get_table_names())
        check(not expected.intersection(remaining), "migration downgrade removes Phase 10D tables")
        upgrade(directory=str(ROOT / "migrations"))
        check(
            expected.issubset(set(inspect(db.engine).get_table_names())),
            "migration re-upgrade restores Phase 10D tables",
        )

    alice_id = create_user("Alice Phase10D", "alice10d@example.com")
    bob_id = create_user("Bob Phase10D", "bob10d@example.com")
    seed_financial_data(alice_id)
    today = date(2026, 12, 30)

    print("== Forecasting engine and metrics ==")
    with app.app_context():
        forecast = get_forecast_data(alice_id, today=today)
        check(forecast["has_history"] is True, "forecast detects monthly history")
        check(
            forecast["selected_method"]
            in {
                "naive",
                "moving_average",
                "weighted_moving_average",
                "exponential_smoothing",
                "linear_trend",
            },
            "forecast selects a supported method",
        )
        check(forecast["reliability"] in {
            "Insufficient Data",
            "Limited History",
            "Moderate Reliability",
            "Higher Reliability",
        }, "forecast has reliability label")
        check(
            Decimal(forecast["month_end"]["expected_month_end_expenditure"]) > 0,
            "month-end forecast is positive",
        )
        check(
            forecast["month_end"]["budget_overrun_risk"] is True,
            "month-end forecast detects budget overrun risk",
        )
        check(
            Decimal(forecast["next_month"]["predicted_total"]) > 0,
            "next month forecast is positive",
        )
        check(
            set(forecast["horizons"]) == {"next_month", "next_3_month", "next_6_month"},
            "forecast exposes 1/3/6 month horizons",
        )
        check(len(forecast["horizon_series"]) >= 3, "forecast horizon series is populated")
        check(
            forecast["monthly_history"] and forecast["monthly_history"][-1]["observed"],
            "forecast history marks observed months",
        )
        check(
            forecast["method_metrics"] and "naive" in forecast["method_metrics"],
            "forecast exposes backtest metrics for candidate methods",
        )
        check(
            mae([100, 120], [110, 110]) == 10.0,
            "MAE calculation is deterministic",
        )
        check(
            wape([100, 100], [110, 90]) == 10.0,
            "WAPE calculation is deterministic",
        )
        check(
            len(rolling_origin_backtest([100, 120, 140, 160], lambda h: h[-1])) >= 1,
            "rolling-origin backtest produces predictions",
        )
        check(
            len(forecast_horizon([100, 120, 140], "moving_average", 3)) == 3,
            "forecast_horizon returns requested number of months",
        )
        selection = select_forecast_method([])
        check(
            selection["selected_method"] == "naive"
            and selection["reliability"] == "Insufficient Data",
            "method selection falls back safely with no complete months",
        )
        check(
            select_forecast_method([100.0, 120.0])["selected_method"] != "linear_trend",
            "method selection handles short series",
        )
        check(
            reliability_label(0, 0, None) == "Insufficient Data"
            and reliability_label(4, 2, 20.0) == "Limited History"
            and reliability_label(12, 9, 20.0) == "Higher Reliability",
            "reliability label handles history thresholds",
        )
        interval = prediction_interval(1000.0, {"rmse": 50.0}, 5)
        check(
            interval is not None and interval["low"] < 1000.0 < interval["high"],
            "prediction interval has lower and upper bounds",
        )

    print("== Spending analysis and pattern engine ==")
    with app.app_context():
        spending = analyze_spending(
            alice_id,
            preset="current_month",
            today=today,
        )
        check(spending["has_data"] is True, "current month spending analysis has data")
        check(
            Decimal(spending["total_expense"]) == Decimal("55998.00"),
            "spending total matches seeded current month expenses",
        )
        check(
            spending["largest_categories"]
            and spending["largest_categories"][0]["category"] == "Shopping",
            "spending analysis finds largest category",
        )
        check(
            spending["weekday_weekend"]["weekday_total"] is not None,
            "weekday/weekend analysis populated",
        )
        check(len(spending["daily_trend"]) == 30, "daily trend covers days in period")
        check(spending["monthly_trend"], "monthly trend populated")
        check(spending["recurring_payments"], "recurring payment detection works")
        check(spending["insights"], "spending insights include evidence")
        previous = analyze_spending(alice_id, preset="previous_month", today=today)
        check(previous["has_data"] is True, "previous month analysis works")
        last3 = analyze_spending(alice_id, preset="last_3_months", today=today)
        check(
            last3["period"]["preset"] == "last_3_months",
            "last_3_months preset resolves",
        )
        custom = analyze_spending(
            alice_id,
            preset="custom",
            start_date=date(2026, 10, 1),
            end_date=date(2026, 11, 30),
            today=today,
        )
        check(custom["has_data"] is True, "custom date range analysis works")
        invalid = False
        try:
            analyze_spending(
                alice_id,
                preset="custom",
                start_date=date(2026, 12, 31),
                end_date=date(2026, 12, 1),
                today=today,
            )
        except ValueError:
            invalid = True
        check(invalid, "custom range rejects start after end")

        rows = [
            {
                "title": "Netflix",
                "date": date(2026, 9, 5),
                "amount": Decimal("499.00"),
            },
            {
                "title": "NETFLIX ",
                "date": date(2026, 10, 5),
                "amount": Decimal("499.00"),
            },
            {
                "title": "netflix",
                "date": date(2026, 11, 5),
                "amount": Decimal("549.00"),
            },
        ]
        patterns = detect_recurring_patterns(rows)
        check(patterns, "pattern engine detects recurring payments")

    print("== Anomaly detection and decisions ==")
    with app.app_context():
        anomalies = detect_anomalies(alice_id, today=today)
        check(anomalies, "anomaly detection finds seeded unusual activity")
        kinds = {item["kind"] for item in anomalies}
        check("possible_duplicate" in kinds, "duplicate transaction candidate detected")
        check(
            any(item["severity"] in {"High", "Medium", "Low", "Info"} for item in anomalies),
            "anomaly severity labels are bounded",
        )
        check(
            all(item["explanation"] for item in anomalies),
            "anomalies include evidence explanations",
        )
        target = anomalies[0]
        set_anomaly_decision(alice_id, target["fingerprint"], "expected", "Known purchase")
        hidden = detect_anomalies(alice_id, today=today)
        check(
            all(item["fingerprint"] != target["fingerprint"] for item in hidden),
            "expected anomaly is hidden by default",
        )
        shown = detect_anomalies(alice_id, today=today, include_decided=True)
        check(
            any(
                item["fingerprint"] == target["fingerprint"]
                and item["decision"] == "expected"
                for item in shown
            ),
            "anomaly included when include_decided is true",
        )
        restore_anomaly_decision(alice_id, target["fingerprint"])
        check(
            AIAnomalyDecision.query.filter_by(
                user_id=alice_id, alert_fingerprint=target["fingerprint"]
            ).count()
            == 0,
            "anomaly decision restore removes decision row",
        )

    print("== Financial health score ==")
    with app.app_context():
        health = financial_health_score(alice_id, today=today, include_trend=True)
        check(health["score"] is not None, "financial health score computed")
        check(0 <= health["score"] <= 100, "health score within 0-100")
        check(health["band"], "health score has band label")
        check(len(health["components"]) == 5, "health score has five explainable components")
        check(
            any(component["available"] for component in health["components"]),
            "health components report availability",
        )
        check("not an official" in health["disclaimer"].lower(), "health disclaimer present")
        check(health["trend"], "health score trend populated")
        check(
            health["formula_documentation"]["weights"],
            "health formula documentation present",
        )

    print("== Savings and debt intelligence ==")
    with app.app_context():
        savings = savings_intelligence(alice_id, today=today, include_trend=True)
        check(savings["data_complete"] is True, "savings intelligence has complete data")
        check(
            Decimal(savings["estimated_savings_capacity"]) > 0,
            "savings capacity positive for seeded data",
        )
        check(savings["emergency_fund"]["months_covered"] is not None, "emergency fund months covered")
        check(savings["scenarios"], "savings scenarios populated")
        check(savings["goals"], "savings goals populated")
        check(savings["savings_trend"], "savings trend populated")

        debt = debt_intelligence(alice_id, today=today, include_savings=True)
        check(debt["active_loan_count"] == 1, "debt intelligence sees active loan")
        check(
            Decimal(debt["total_outstanding_principal"]) == Decimal("96000.00"),
            "debt intelligence outstanding principal",
        )
        check(
            debt["comparison"]["existing"]["months"] is not None,
            "existing debt schedule simulated",
        )
        check(
            debt["comparison"]["snowball"]["months"] is not None
            and debt["comparison"]["avalanche"]["months"] is not None,
            "snowball and avalanche scenarios simulated",
        )
        extra = debt_intelligence(
            alice_id,
            today=today,
            extra_monthly=Decimal("1500"),
            prepayment_penalty=Decimal("0"),
            include_savings=True,
        )
        scenario = extra.get("selected_extra_monthly_scenario")
        check(scenario is not None, "extra monthly debt scenario returned")
        check(
            scenario["months"] <= debt["comparison"]["existing"]["months"],
            "extra payment does not extend payoff",
        )
        check(
            Decimal(scenario["interest_saved_vs_existing"]) >= 0,
            "extra payment reports non-negative interest saved",
        )
        insufficient = debt_intelligence(
            alice_id, today=today, extra_monthly=Decimal("100000"), include_savings=True
        )
        check(
            insufficient["selected_extra_monthly_scenario"]["months"] is not None,
            "large extra payment remains safe and bounded",
        )

    print("== Smart alerts and preferences ==")
    with app.app_context():
        reset = refresh_alerts(alice_id, today=today)
        check(reset["created"] > 0, "alert refresh creates candidates")
        check(reset["unread_count"] > 0, "alert refresh reports unread count")
        again = refresh_alerts(alice_id, today=today)
        check(again["created"] == 0, "alert refresh deduplicates existing alerts")
        total_before = AIAlert.query.filter_by(user_id=alice_id).count()
        refresh_alerts(alice_id, today=today)
        check(
            AIAlert.query.filter_by(user_id=alice_id).count() == total_before,
            "repeated refresh does not duplicate alerts",
        )
        categories = {row.category for row in AIAlert.query.filter_by(user_id=alice_id).all()}
        check(
            "budget_overrun" in categories or "budget" in categories,
            "budget alert generated",
        )
        check(
            "emi" in categories or "overdue" in categories,
            "EMI/overdue alert generated",
        )

        listed = list_alerts(alice_id)
        check(listed["alerts"], "list_alerts returns rows")
        unread = list_alerts(alice_id, status="unread")
        check(
            all(row["status"] == "unread" for row in unread["alerts"]),
            "list_alerts filters by status",
        )
        first = listed["alerts"][0]
        marked = mark_alert_read(alice_id, first["id"])
        check(marked["status"] == "read", "mark_alert_read updates status")
        snoozed = snooze_alert(alice_id, first["id"], 2)
        check(snoozed["is_snoozed"] is True, "snooze_alert sets snooze window")
        dismissed = dismiss_alert(alice_id, first["id"])
        check(dismissed["status"] == "dismissed", "dismiss_alert updates status")
        check(mark_alert_read(alice_id, 999999) is None, "missing alert returns None")
        updated_reads = mark_all_read(alice_id)
        check(updated_reads >= 0, "mark_all_read runs")

        pref = get_or_create_preferences(alice_id)
        check(pref.timezone == "Asia/Kolkata", "default alert timezone")
        updated, errors = update_preferences(
            alice_id,
            {
                "budget_alert_threshold": 75,
                "cooldown_minutes": 120,
                "snooze_hours": 12,
                "timezone": "Asia/Kolkata",
                "enabled": {"budget": True, "emi": False},
                "discretionary_categories": ["Shopping", "Food"],
            },
        )
        check(not errors and updated.cooldown_minutes == 120, "preferences update succeeds")
        _bad, errors = update_preferences(
            alice_id,
            {
                "budget_alert_threshold": 300,
                "cooldown_minutes": -1,
                "snooze_hours": 0,
                "timezone": "Mars/Olympus",
                "enabled": "not-a-dict",
                "discretionary_categories": "Food",
            },
        )
        check(len(errors) == 6, "invalid preferences return per-field errors")

    print("== Monthly summary and exports ==")
    with app.app_context():
        summary = generate_monthly_summary(
            alice_id, year=2026, month=11, today=today, language="en", persist=True
        )
        check(summary["year"] == 2026 and summary["month"] == 11, "monthly summary target month")
        check(summary["source"] == "deterministic", "monthly summary defaults to deterministic")
        check("November 2026" in summary["narrative"], "monthly summary narrative includes period")
        check(
            Decimal(summary["data"]["expenses"]["total"]) > 0,
            "monthly summary expenses computed",
        )
        check(
            summary["data"]["financial_health"]["score"] is not None,
            "monthly summary includes financial health",
        )
        check(
            summary["data"]["forward_outlook"]["next_month"],
            "monthly summary includes forward outlook",
        )
        check(
            len(summary["verified_figures"]) > 0,
            "monthly summary extracts verified currency figures",
        )
        with app.app_context():
            row = MonthlyFinancialSummary.query.filter_by(
                user_id=alice_id, year=2026, month=11
            ).first()
            check(row is not None, "monthly summary persisted")
            original_row_id = row.id
        regenerate = generate_monthly_summary(
            alice_id, year=2026, month=11, today=today, language="ta", persist=True
        )
        with app.app_context():
            row = MonthlyFinancialSummary.query.filter_by(
                user_id=alice_id, year=2026, month=11
            ).first()
            check(row.id == original_row_id, "monthly summary regeneration updates same row")
            check(
                MonthlyFinancialSummary.query.filter_by(
                    user_id=alice_id, year=2026, month=11
                ).count()
                == 1,
                "monthly summaries are unique per user/month/version",
            )
        check(regenerate["data"]["language"] == "ta", "summary language stored")

        original_rewrite = monthly_summary_module._rewrite_with_local_ollama
        try:
            monthly_summary_module._rewrite_with_local_ollama = (
                lambda narrative, figures, language="en": (
                    "Verified rewrite. " + " ".join(figures),
                    None,
                )
            )
            rewritten = generate_monthly_summary(
                alice_id,
                year=2026,
                month=11,
                today=today,
                language="en",
                use_local_ai=True,
                allow_rewrite=True,
                persist=False,
            )
            check(rewritten["source"] == "local_ollama", "optional local rewrite accepted when figures preserved")
            check(
                rewritten["narrative"].startswith("Verified rewrite."),
                "optional local rewrite narrative is used",
            )
        finally:
            monthly_summary_module._rewrite_with_local_ollama = original_rewrite

        csv_text = monthly_summary_csv(summary, "Alice")
        check("Monthly Financial Summary" in csv_text, "monthly summary CSV contains title")
        check("November 2026" in csv_text, "monthly summary CSV contains period")
        pdf_bytes = monthly_summary_pdf(summary, "Alice")
        check(pdf_bytes.startswith(b"%PDF"), "monthly summary PDF is valid PDF header")
        check(len(pdf_bytes) > 1000, "monthly summary PDF has content")

    print("== Insights service, snapshots, cache and reports ==")
    with app.app_context():
        clear_insights_cache()
        cached_first = get_insights_data(alice_id, preset="current_month", today=today)
        check(
            cached_first["spending"]["total_expense"] == "55998.00",
            "insights service aggregates current month spending",
        )
        check(cached_first["charts"]["forecast"]["historical_labels"], "insights forecast chart data")
        check(cached_first["charts"]["spending"]["category_values"], "insights category chart data")
        check(cached_first["charts"]["debt"]["months"], "insights debt chart data")
        check(cached_first["alerts"]["active_count"] >= 1, "insights includes alert overview")

        # Cache should serve same object/value within TTL.
        cached_second = get_insights_data(alice_id, preset="current_month", today=today)
        check(
            cached_second["generated_at"] == cached_first["generated_at"],
            "insights cache returns cached payload within TTL",
        )
        db.session.add(
            Expense(
                user_id=alice_id,
                title="Phase10D Cache Bust",
                amount=Decimal("100.00"),
                category="Food",
                date=date(2026, 12, 20),
                payment_method="Cash",
            )
        )
        db.session.commit()
        invalidated = get_insights_data(alice_id, preset="current_month", today=today)
        check(
            invalidated["spending"]["total_expense"] == "56098.00",
            "committed write invalidates insights cache",
        )
        check(
            invalidated["spending"]["period"]["preset"] == "current_month",
            "insights preserves preset label",
        )

        period_data = get_insights_data(
            alice_id,
            preset="custom",
            start_date=date(2026, 10, 1),
            end_date=date(2026, 11, 30),
            today=today,
        )
        check(period_data["filters"]["preset"] == "custom", "insights custom filter works")
        bad = False
        try:
            get_insights_data(
                alice_id,
                preset="custom",
                start_date=date(2026, 12, 31),
                end_date=date(2026, 12, 1),
                today=today,
            )
        except ValueError:
            bad = True
        check(bad, "insights rejects invalid custom range")

        persist1 = persist_insights_snapshots(alice_id, invalidated, today=today)
        persist2 = persist_insights_snapshots(alice_id, invalidated, today=today)
        check(persist1["committed"] and persist2["committed"], "insight snapshot persistence runs")
        check(
            ForecastSnapshot.query.filter_by(user_id=alice_id, as_of_date=today).count() >= 4,
            "forecast snapshots persisted for horizons",
        )
        check(
            FinancialHealthSnapshot.query.filter_by(user_id=alice_id).count() == 1,
            "health snapshot deduplicated per month/version",
        )
        check(
            AIInsight.query.filter_by(user_id=alice_id).count() == 6,
            "six insight summary rows persisted",
        )

        report_data = build_insights_report_data(invalidated, "Alice")
        check(len(report_data["sections"]) >= 9, "insights report has sections")
        text_csv = insights_csv(invalidated, "Alice")
        check("Finvora AI Financial Intelligence Report" in text_csv, "insights CSV has report title")
        pdf = insights_pdf(invalidated, "Alice")
        check(pdf.startswith(b"%PDF") and len(pdf) > 1000, "insights PDF generated")

    print("== Multilingual financial intelligence ==")
    with app.app_context():
        samples = [
            ("Forecast my next month spending", "GET_EXPENSE_FORECAST"),
            ("next month selavu estimate kudu", "GET_EXPENSE_FORECAST"),
            ("அடுத்த மாத செலவு முன்னறிவிப்பு", "GET_EXPENSE_FORECAST"),
            ("Show my spending patterns", "GET_SPENDING_PATTERNS"),
            ("selavu pattern kaatu", "GET_SPENDING_PATTERNS"),
            ("Unusual transactions this month", "GET_SPENDING_ANOMALIES"),
            ("Check my financial health", "GET_FINANCIAL_HEALTH"),
            ("என் நிதி ஆரோக்கியம் என்ன", "GET_FINANCIAL_HEALTH"),
            ("How much can I save monthly?", "GET_SAVINGS_INTELLIGENCE"),
            ("evlo save pannalam", "GET_SAVINGS_INTELLIGENCE"),
            ("Compare snowball vs avalanche debt repayment", "GET_DEBT_REPAYMENT_INTELLIGENCE"),
            ("kadan mudikka best way", "GET_DEBT_REPAYMENT_INTELLIGENCE"),
            ("Show my alerts", "GET_ALERTS"),
            ("எச்சரிக்கை காட்டு", "GET_ALERTS"),
            ("Give me monthly summary", "GET_MONTHLY_SUMMARY"),
            ("maasa summary kudu", "GET_MONTHLY_SUMMARY"),
        ]
        for phrase, expected in samples:
            result = classify_intent(phrase, language="auto", today=today)
            check(
                result.intent == expected,
                f"multilingual routing: {phrase} -> {expected}",
            )

        intents = [
            "GET_EXPENSE_FORECAST",
            "GET_SPENDING_PATTERNS",
            "GET_SPENDING_ANOMALIES",
            "GET_FINANCIAL_HEALTH",
            "GET_SAVINGS_INTELLIGENCE",
            "GET_DEBT_REPAYMENT_INTELLIGENCE",
            "GET_ALERTS",
            "GET_MONTHLY_SUMMARY",
        ]
        for language in ("en", "ta", "tanglish"):
            for intent in intents:
                result = answer_for_intent(intent, {}, alice_id, language=language, today=today)
                check(
                    result["answer"] and result["card"]["type"],
                    f"intelligence answer builds ({language}/{intent})",
                )
                check(
                    result["card"]["language"] == language,
                    f"intelligence card language ({language}/{intent})",
                )
        filtered = answer_for_intent(
            "GET_EXPENSE_FORECAST",
            {"assigned": "next_3_month"},
            alice_id,
            language="en",
            today=today,
        )
        check(
            Decimal(filtered["card"]["data"]["horizons"]["next_3_month"]["predicted_total"]) > 0,
            "forecast follow-up horizon honored",
        )
        debt_follow = answer_for_intent(
            "GET_DEBT_REPAYMENT_INTELLIGENCE",
            {"extra_monthly": 2000, "method": "avalanche"},
            alice_id,
            language="tanglish",
            today=today,
        )
        check(
            debt_follow["card"]["data"]["selected_extra_monthly_scenario"] is not None,
            "debt intelligence follow-up scenario honored",
        )
        try:
            answer_for_intelligence_intent("UNKNOWN", {}, alice_id, today=today)
            unsupported = False
        except ValueError:
            unsupported = True
        check(unsupported, "unknown intelligence intent raises ValueError")

    print("== Dashboard and API routes ==")
    login(alice_id and "alice10d@example.com")
    page = client.get("/astra/insights")
    html = page.get_data(as_text=True)
    check(page.status_code == 200, "insights dashboard returns HTTP 200")
    for marker in (
        "Finvora AI Financial Intelligence",
        "insightsForecastChart",
        "insightsCategoryChart",
        "insightsHealthChart",
        "insightsDebtChart",
        "insightsAlertsDrawer",
        "alertPreferencesForm",
        "insights-bootstrap",
        "js/astra_insights.js",
    ):
        check(marker in html, f"insights page includes {marker}")
    check(
        "redis" not in html.lower() and "vendor/chartjs/chart.umd.min.js" in html,
        "insights page loads Chart.js for interactive charts",
    )
    static_js = client.get("/static/js/astra_insights.js")
    check(
        static_js.status_code == 200 and len(static_js.data) > 5000,
        "insights dashboard JavaScript is served",
    )
    check(
        b"innerHTML" not in static_js.data
        and b"eval(" not in static_js.data,
        "insights dashboard JavaScript is CSP-safe",
    )
    check(
        "url_for('astra_insights.insights_page')" in (ROOT / "app/templates/base.html").read_text(),
        "base navigation links to ASTRA Insights",
    )
    check(
        'type="application/json"' in html and "insights-bootstrap" in html,
        "insights bootstrap data is embedded as JSON script",
    )

    overview = client.get("/astra/insights/api/overview?preset=current_month&persist=1")
    payload = overview.get_json()
    check(overview.status_code == 200 and payload["ok"] is True, "overview API succeeds")
    check("spending" in payload["data"] and "total_expense" in payload["data"]["spending"], "overview API current_month schema valid")
    check("X-Response-Time-Ms" in overview.headers, "overview API reports response time")
    check(overview.headers.get("Cache-Control") == "no-store", "overview API disables response caching")

    dec_overview = client.get(
        "/astra/insights/api/overview?preset=custom&start_date=2026-12-01&end_date=2026-12-30"
    )
    dec_payload = dec_overview.get_json()
    check(
        dec_overview.status_code == 200 and dec_payload["data"]["spending"]["total_expense"] == "56098.00",
        "overview API returns exact insights data for seeded December 2026 range",
    )

    custom_resp = client.get(
        "/astra/insights/api/overview?preset=custom&start_date=2026-10-01&end_date=2026-11-30"
    )
    check(custom_resp.status_code == 200, "overview API custom range works")
    invalid_date = client.get("/astra/insights/api/overview?preset=custom&start_date=not-a-date")
    check(invalid_date.status_code == 400, "overview API rejects invalid date")
    invalid_range = client.get(
        "/astra/insights/api/overview?preset=custom&start_date=2026-12-31&end_date=2026-12-01"
    )
    check(invalid_range.status_code == 400, "overview API rejects invalid range")

    alerts_resp = client.get("/astra/insights/api/alerts?refresh=1")
    check(alerts_resp.status_code == 200, "alerts list API succeeds")
    alerts_data = alerts_resp.get_json()["data"]
    check(alerts_data["alerts"], "alerts API returns alerts")
    check(alerts_data["categories"], "alerts API returns categories")
    alert_id = alerts_data["alerts"][0]["id"]
    check(
        client.post(f"/astra/insights/api/alerts/{alert_id}/read").status_code == 200,
        "alert read API succeeds",
    )
    check(
        client.post(
            f"/astra/insights/api/alerts/{alert_id}/snooze",
            json={"hours": 3},
        ).status_code
        == 200,
        "alert snooze API succeeds",
    )
    check(
        client.post(
            f"/astra/insights/api/alerts/{alert_id}/snooze",
            json={"hours": 9999},
        ).status_code
        == 400,
        "alert snooze API rejects invalid hours",
    )
    check(
        client.post(f"/astra/insights/api/alerts/{alert_id}/dismiss").status_code == 200,
        "alert dismiss API succeeds",
    )
    check(
        client.post("/astra/insights/api/alerts/999999/read").status_code == 404,
        "alert API returns 404 for other/unknown alerts",
    )
    check(
        client.post("/astra/insights/api/alerts/read-all").status_code == 200,
        "alerts read-all API succeeds",
    )
    pref_get = client.get("/astra/insights/api/alerts/preferences")
    check(pref_get.status_code == 200 and pref_get.get_json()["preferences"]["timezone"], "preferences GET API")
    pref_patch = client.patch(
        "/astra/insights/api/alerts/preferences",
        json={
            "budget_alert_threshold": 85,
            "cooldown_minutes": 240,
            "snooze_hours": 8,
            "timezone": "Asia/Kolkata",
            "enabled": {"budget": True},
            "discretionary_categories": ["Shopping", "Food"],
        },
    )
    check(pref_patch.status_code == 200 and pref_patch.get_json()["ok"], "preferences PATCH API succeeds")
    pref_bad = client.patch(
        "/astra/insights/api/alerts/preferences",
        json={"timezone": "Invalid/Zone"},
    )
    check(pref_bad.status_code == 400 and "errors" in pref_bad.get_json(), "preferences API validates input")

    with app.app_context():
        fp = detect_anomalies(alice_id, today=date.today())
    if fp:
        dec_resp = client.post(
            f"/astra/insights/api/anomalies/{fp[0]['fingerprint']}/decision",
            json={"decision": "dismissed", "note": "test"},
        )
        check(dec_resp.status_code == 200, "anomaly decision API dismisses")
        restore_resp = client.post(
            f"/astra/insights/api/anomalies/{fp[0]['fingerprint']}/decision",
            json={"decision": "restore"},
        )
        check(restore_resp.status_code == 200, "anomaly decision API restores")
    check(
        client.post(
            "/astra/insights/api/anomalies/bad-fp/decision",
            json={"decision": "invalid"},
        ).status_code
        == 400,
        "anomaly decision API rejects invalid decision",
    )

    debt_api = client.post(
        "/astra/insights/api/debt/scenario",
        json={"extra_monthly": "1500", "prepayment_penalty": "0"},
    )
    check(
        debt_api.status_code == 200
        and debt_api.get_json()["data"]["selected_extra_monthly_scenario"] is not None,
        "debt scenario API returns simulation",
    )
    check(
        client.post(
            "/astra/insights/api/debt/scenario",
            json={"extra_monthly": "-5"},
        ).status_code
        == 400,
        "debt scenario API rejects negative values",
    )

    summary_api = client.get("/astra/insights/api/monthly-summary?year=2026&month=11")
    summary_payload = summary_api.get_json()
    check(
        summary_api.status_code == 200 and summary_payload["summary"]["label"] == "November 2026",
        "monthly summary API returns summary",
    )
    check(
        client.get("/astra/insights/api/monthly-summary?month=13&year=2026").status_code == 400,
        "monthly summary API validates month",
    )
    check(
        client.get("/astra/insights/api/monthly-summary?year=2026").status_code == 400,
        "monthly summary API requires year and month together",
    )
    check(
        client.get("/astra/insights/api/monthly-summary/csv?year=2026&month=11").status_code == 200,
        "monthly summary CSV export succeeds",
    )
    pdf_resp = client.get("/astra/insights/api/monthly-summary/pdf?year=2026&month=11")
    check(
        pdf_resp.status_code == 200 and pdf_resp.data.startswith(b"%PDF"),
        "monthly summary PDF export succeeds",
    )
    check(
        client.get("/astra/insights/api/monthly-summary/xlsx").status_code == 404,
        "monthly summary export rejects unsupported format",
    )

    export_csv = client.get("/astra/insights/api/export/csv?preset=current_month")
    check(
        export_csv.status_code == 200
        and "attachment" in export_csv.headers.get("Content-Disposition", ""),
        "insights CSV export succeeds",
    )
    export_pdf = client.get("/astra/insights/api/export/pdf?preset=current_month")
    check(
        export_pdf.status_code == 200 and export_pdf.data.startswith(b"%PDF"),
        "insights PDF export succeeds",
    )
    check(
        client.get("/astra/insights/api/export/xlsx").status_code == 404,
        "insights export rejects unsupported format",
    )

    print("== ASTRA chat integration ==")
    reset_rate_limits()
    chat = client.post(
        "/astra/api/chat",
        json={"content": "Check my financial health", "language": "en"},
    )
    events = parse_sse(chat.get_data(as_text=True))
    meta = next((data for event, data in events if event == "meta"), {})
    done = next((data for event, data in events if event == "done"), {})
    check(chat.status_code == 200, "ASTRA chat intelligence request streams HTTP 200")
    check(meta.get("intent") == "GET_FINANCIAL_HEALTH", "ASTRA chat routes to intelligence intent")
    check(meta.get("deterministic") is True, "ASTRA chat intelligence response is deterministic")
    check(done.get("saved") is True, "ASTRA chat saves intelligence response")
    reset_rate_limits()
    tamil_chat = client.post(
        "/astra/api/chat",
        json={"content": "என் நிதி ஆரோக்கியம் என்ன", "language": "ta"},
    )
    tamil_events = parse_sse(tamil_chat.get_data(as_text=True))
    tamil_meta = next((data for event, data in tamil_events if event == "meta"), {})
    check(
        tamil_meta.get("intent") == "GET_FINANCIAL_HEALTH"
        and tamil_meta.get("language") == "ta",
        "ASTRA chat supports Tamil intelligence intent",
    )
    reset_rate_limits()

    print("== Per-user ownership isolation ==")
    logout()
    login("bob10d@example.com")
    bob_overview = client.get("/astra/insights/api/overview").get_json()["data"]
    check(
        bob_overview["spending"]["total_expense"] == "0.00",
        "second user does not see first user's spending",
    )
    check(
        client.post(f"/astra/insights/api/alerts/{alert_id}/dismiss").status_code == 404,
        "second user cannot modify first user's alerts",
    )
    bob_alerts = client.get("/astra/insights/api/alerts").get_json()["data"]
    check(bob_alerts["alerts"] == [], "second user has no alerts from first user")
    bob_pref = client.patch(
        "/astra/insights/api/alerts/preferences",
        json={"budget_alert_threshold": 60},
    )
    check(bob_pref.status_code == 200, "second user preferences are independent")
    with app.app_context():
        check(
            AIAlertPreference.query.filter_by(user_id=bob_id).first().budget_alert_threshold
            == 60,
            "second user preference persisted",
        )
        check(
            AIAlertPreference.query.filter_by(user_id=alice_id).first().budget_alert_threshold
            == 85,
            "first user preference unchanged",
        )
    logout()
    unauth = client.get("/astra/insights")
    check(unauth.status_code in {301, 302}, "unauthenticated insights page redirects to login")
    unauth_api = client.get("/astra/insights/api/overview")
    check(unauth_api.status_code in {301, 302, 401}, "unauthenticated insights API is protected")

    print("== Alerts CLI ==")
    env = dict(os.environ)
    env["APP_ENV"] = "production"
    prod_cli = subprocess.run(
        [sys.executable, "-m", "app.ai.alerts_cli", "--user-id", str(alice_id)],
        cwd=str(ROOT),
        env=env,
        capture_output=True,
        text=True,
        timeout=60,
    )
    check(prod_cli.returncode == 2, "alerts CLI refuses production by default")
    env["APP_ENV"] = "development"
    dev_cli = subprocess.run(
        [
            sys.executable,
            "-m",
            "app.ai.alerts_cli",
            "--user-id",
            str(alice_id),
            "--today",
            "2026-12-30",
        ],
        cwd=str(ROOT),
        env=env,
        capture_output=True,
        text=True,
        timeout=60,
    )
    check(dev_cli.returncode == 0, "alerts CLI succeeds in development")
    try:
        cli_data = json.loads(dev_cli.stdout.strip().splitlines()[-1])
    except ValueError:
        cli_data = {}
    check(cli_data.get("processed_users") == 1, "alerts CLI reports processed user")

    print("== Performance measurement ==")
    login("alice10d@example.com")
    clear_insights_cache()
    with app.app_context():
        clear_insights_cache()
    cold_start = time.perf_counter()
    cold_resp = client.get("/astra/insights/api/overview?preset=current_month&refresh=1")
    cold_ms = (time.perf_counter() - cold_start) * 1000.0
    warm_start = time.perf_counter()
    warm_resp = client.get("/astra/insights/api/overview?preset=current_month")
    warm_ms = (time.perf_counter() - warm_start) * 1000.0
    check(cold_resp.status_code == 200 and warm_resp.status_code == 200, "performance checks returned 200")
    check(cold_ms < 5000.0, "cold insights request completes within 5s")
    check(warm_ms < 1000.0, "cached insights request completes within 1s")
    summary_start = time.perf_counter()
    summary_resp = client.get("/astra/insights/api/monthly-summary?year=2026&month=11")
    summary_ms = (time.perf_counter() - summary_start) * 1000.0
    check(summary_resp.status_code == 200 and summary_ms < 2000.0, "monthly summary request completes within 2s")
    cvs_start = time.perf_counter()
    csv_resp = client.get("/astra/insights/api/export/csv?preset=current_month")
    csv_ms = (time.perf_counter() - cvs_start) * 1000.0
    check(csv_resp.status_code == 200 and csv_ms < 2000.0, "insights CSV export completes within 2s")
    print(
        f"PERF - overview cold={cold_ms:.1f}ms warm={warm_ms:.1f}ms "
        f"summary={summary_ms:.1f}ms csv={csv_ms:.1f}ms"
    )

    check(
        real_db_hash_before
        == (hashlib.sha256(REAL_DB.read_bytes()).hexdigest() if REAL_DB.exists() else None),
        "expenses.db was not modified",
    )
    print(f"\nSUMMARY - {passed} passed, 0 failed, 0 skipped")


if __name__ == "__main__":
    main()
