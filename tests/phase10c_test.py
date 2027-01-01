"""Phase 10C tests: ASTRA deterministic finance, previews, context and AI fallback.

All tests are deterministic and use isolated temporary SQLite databases and
fake providers. No cloud AI, production database or expenses.db is touched.

Run from repository root: .venv/bin/python tests/phase10c_test.py
"""

import atexit
import hashlib
import json
import os
import pathlib
import re
import secrets
import shutil
import sqlite3
import subprocess
import sys
import tempfile
from datetime import date, datetime, timedelta
from decimal import Decimal

ROOT = pathlib.Path(__file__).resolve().parents[1]
TMP = pathlib.Path(tempfile.mkdtemp(prefix="cloud-expense-phase10c-"))
atexit.register(shutil.rmtree, TMP, ignore_errors=True)
DB_PATH = TMP / "phase10c-test.db"
REAL_DB = ROOT / "expenses.db"
real_db_hash_before = (
    hashlib.sha256(REAL_DB.read_bytes()).hexdigest() if REAL_DB.exists() else None
)

os.environ["DATABASE_URL"] = f"sqlite:///{DB_PATH}"
os.environ["SECRET_KEY"] = "phase10c-test-secret-key-" + "q" * 20
os.environ["APP_ENV"] = "development"
os.environ["DB_AUTO_CREATE"] = "true"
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
import app.routes.astra as astra_routes  # noqa: E402
from app.ai.category_engine import (  # noqa: E402
    record_category_correction,
    suggest_category,
    suggest_income_category,
)
from app.ai.financial_context import (  # noqa: E402
    budget_status_data,
    cash_flow_data,
    category_analysis_data,
    compare_months_data,
    debt_status_data,
    emi_details_data,
    expense_summary,
    format_inr,
    income_summary,
    list_transactions_data,
    resolve_period,
    savings_status_data,
)
from app.ai.intent_router import classify_intent  # noqa: E402
from app.ai.language_parser import (  # noqa: E402
    date_range_for_preset,
    detect_date_preset,
    extract_payment_method,
    now_ist,
    parse_date_expression,
    today_ist,
)
from app.ai.rules_provider import RulesProvider  # noqa: E402
from app.ai.transaction_parser import (  # noqa: E402
    parse_entity_action,
    parse_transactions,
)
from app.utils.database import db  # noqa: E402
from app.models import (  # noqa: E402
    AIActionAudit,
    AICategoryPreference,
    AIConversationContext,
    AITransactionPreview,
    Budget,
    Debt,
    DebtPayment,
    Expense,
    Income,
    RateLimit,
    Reminder,
    SavingsGoal,
    SavingsTransaction,
    User,
)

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


class FakeProvider:
    name = "ollama"

    def __init__(
        self,
        chunks=("General ", "answer"),
        extraction=None,
        health=None,
        extraction_error=None,
    ):
        self.chunks = tuple(chunks)
        self.extraction = extraction
        self.health = health
        self.extraction_error = extraction_error
        self.generation_calls = 0
        self.extract_calls = 0
        self.health_calls = 0
        self.last_messages = None

    def check_health(self):
        self.health_calls += 1
        if self.health is not None:
            return dict(self.health)
        return {
            "provider": "ollama",
            "model": "fake-local",
            "ok": True,
            "server_reachable": True,
            "model_available": True,
            "status_code": "local_online",
            "label": "Local AI Online",
        }

    def stream_response(self, messages, stop_event=None, **options):
        self.generation_calls += 1
        self.last_messages = messages
        for chunk in self.chunks:
            yield chunk

    def extract_structured_data(self, prompt, schema=None, stop_event=None, **options):
        self.extract_calls += 1
        if self.extraction_error is not None:
            raise self.extraction_error
        return json.loads(json.dumps(self.extraction))


class provider_override:
    def __init__(self, provider):
        self.provider = provider

    def __enter__(self):
        self.old_create = astra_routes.create_provider
        self.old_fallback = astra_routes.get_fallback_provider
        astra_routes.create_provider = lambda config=None: self.provider
        astra_routes.get_fallback_provider = lambda config=None: RulesProvider()
        return self.provider

    def __exit__(self, exc_type, exc, tb):
        astra_routes.create_provider = self.old_create
        astra_routes.get_fallback_provider = self.old_fallback


def new_generation_id():
    return "gen-" + secrets.token_urlsafe(12)


def parse_sse(text):
    events = []
    normalized = text.replace("\r\n", "\n")
    for block in normalized.split("\n\n"):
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
            data = json.loads("\n".join(data_lines))
        except ValueError:
            continue
        events.append((event_name, data))
    return events


def chat(content, *, conversation_id=None, language=None, provider=None):
    reset_rate_limits()
    payload = {"generation_id": new_generation_id(), "content": content}
    if conversation_id is not None:
        payload["conversation_id"] = conversation_id
    if language is not None:
        payload["language"] = language
    if provider is None:
        response = client.post("/astra/api/chat", json=payload)
    else:
        with provider_override(provider):
            response = client.post("/astra/api/chat", json=payload)
    events = parse_sse(response.get_data(as_text=True))
    return response, events


def event_by_name(events, name):
    for event_name, data in events:
        if event_name == name:
            return data
    return None


def token_text(events):
    return "".join(
        data.get("text", "") for name, data in events if name == "token"
    )


def card_from(events):
    card_event = event_by_name(events, "card")
    if card_event:
        return card_event.get("card")
    done = event_by_name(events, "done")
    if done:
        return done.get("card")
    return None


# ---------------------------------------------------------------------------
# Isolated users and financial dataset
# ---------------------------------------------------------------------------

ALICE_ID = create_user("Alice Finance", "alice10c@example.com")
BOB_ID = create_user("Bob Finance", "bob10c@example.com")
TODAY = today_ist()
CURRENT_START, CURRENT_END = date_range_for_preset("current_month", today=TODAY)
PREV_START, PREV_END = date_range_for_preset("previous_month", today=TODAY)
CURRENT_DATE = CURRENT_START
PREV_DATE = PREV_START

with app.app_context():
    db.session.add_all(
        [
            Expense(
                user_id=ALICE_ID,
                title="Lunch",
                amount=300.00,
                category="Food",
                date=CURRENT_DATE,
                payment_method="Cash",
                description="Lunch",
            ),
            Expense(
                user_id=ALICE_ID,
                title="Petrol",
                amount=200.00,
                category="Travel",
                date=CURRENT_DATE,
                payment_method="UPI",
                description="Petrol",
            ),
            Expense(
                user_id=ALICE_ID,
                title="Recharge",
                amount=100.00,
                category="Bills",
                date=CURRENT_DATE,
                payment_method="UPI",
                description="Mobile recharge",
            ),
            Expense(
                user_id=ALICE_ID,
                title="Food last month",
                amount=400.00,
                category="Food",
                date=PREV_DATE,
                payment_method="Cash",
                description="",
            ),
            Expense(
                user_id=BOB_ID,
                title="Bob secret expense",
                amount=99999.00,
                category="Shopping",
                date=CURRENT_DATE,
                payment_method="Cash",
                description="",
            ),
            Income(
                user_id=ALICE_ID,
                title="Monthly salary",
                amount=Decimal("45000.00"),
                category="Salary",
                income_date=CURRENT_DATE,
                payment_method="Bank Transfer",
                description="",
                income_status="received",
                is_recurring=False,
            ),
            Income(
                user_id=ALICE_ID,
                title="Delivery pay",
                amount=Decimal("850.00"),
                category="Delivery Partner",
                income_date=CURRENT_DATE,
                payment_method="UPI",
                description="",
                income_status="received",
                is_recurring=False,
            ),
            Income(
                user_id=ALICE_ID,
                title="Expected bonus",
                amount=Decimal("10000.00"),
                category="Bonus",
                income_date=CURRENT_DATE,
                payment_method="Bank Transfer",
                description="",
                income_status="expected",
                is_recurring=False,
            ),
            Income(
                user_id=ALICE_ID,
                title="Previous salary",
                amount=Decimal("40000.00"),
                category="Salary",
                income_date=PREV_DATE,
                payment_method="Bank Transfer",
                description="",
                income_status="received",
                is_recurring=False,
            ),
            Income(
                user_id=BOB_ID,
                title="Bob secret income",
                amount=Decimal("999999.00"),
                category="Salary",
                income_date=CURRENT_DATE,
                payment_method="Bank Transfer",
                description="",
                income_status="received",
                is_recurring=False,
            ),
            Budget(
                user_id=ALICE_ID,
                year=TODAY.year,
                month=TODAY.month,
                category="",
                amount=Decimal("20000.00"),
            ),
            Budget(
                user_id=ALICE_ID,
                year=TODAY.year,
                month=TODAY.month,
                category="Food",
                amount=Decimal("1000.00"),
            ),
            Budget(
                user_id=BOB_ID,
                year=TODAY.year,
                month=TODAY.month,
                category="",
                amount=Decimal("99999.00"),
            ),
        ]
    )
    db.session.flush()

    alice_emergency = SavingsGoal(
        user_id=ALICE_ID,
        goal_name="Emergency Fund",
        target_amount=Decimal("20000.00"),
        target_date=TODAY + timedelta(days=90),
        description="",
        priority="high",
        status="active",
    )
    alice_laptop = SavingsGoal(
        user_id=ALICE_ID,
        goal_name="Laptop",
        target_amount=Decimal("50000.00"),
        target_date=TODAY + timedelta(days=180),
        description="",
        priority="medium",
        status="active",
    )
    alice_car = SavingsGoal(
        user_id=ALICE_ID,
        goal_name="Car",
        target_amount=Decimal("100000.00"),
        target_date=TODAY + timedelta(days=365),
        description="",
        priority="medium",
        status="active",
    )
    alice_bike = SavingsGoal(
        user_id=ALICE_ID,
        goal_name="Bike",
        target_amount=Decimal("30000.00"),
        target_date=TODAY + timedelta(days=200),
        description="",
        priority="medium",
        status="active",
    )
    bob_emergency = SavingsGoal(
        user_id=BOB_ID,
        goal_name="Emergency Fund",
        target_amount=Decimal("99999.00"),
        target_date=TODAY + timedelta(days=100),
        description="",
        priority="high",
        status="active",
    )
    db.session.add_all(
        [
            alice_emergency,
            alice_laptop,
            alice_car,
            alice_bike,
            bob_emergency,
        ]
    )
    db.session.flush()
    db.session.add(
        SavingsTransaction(
            user_id=ALICE_ID,
            goal_id=alice_emergency.id,
            amount=Decimal("1000.00"),
            transaction_type="contribution",
            transaction_date=CURRENT_DATE,
            notes="Opening contribution",
        )
    )
    db.session.add(
        SavingsTransaction(
            user_id=BOB_ID,
            goal_id=bob_emergency.id,
            amount=Decimal("9999.00"),
            transaction_type="contribution",
            transaction_date=CURRENT_DATE,
            notes="Bob contribution",
        )
    )

    alice_personal = Debt(
        user_id=ALICE_ID,
        lender_name="HDFC",
        loan_type="Personal Loan",
        original_principal=Decimal("40000.00"),
        opening_outstanding_balance=Decimal("30000.00"),
        annual_interest_rate=Decimal("12.000"),
        interest_method="reducing_balance",
        tenure_months=12,
        start_date=TODAY - timedelta(days=60),
        due_date=TODAY + timedelta(days=10),
        emi_amount=Decimal("3500.00"),
        minimum_payment=Decimal("0.00"),
        notes="",
        status="active",
    )
    alice_card = Debt(
        user_id=ALICE_ID,
        lender_name="ICICI",
        loan_type="Credit Card",
        original_principal=Decimal("5000.00"),
        opening_outstanding_balance=Decimal("5000.00"),
        annual_interest_rate=Decimal("24.000"),
        interest_method="revolving",
        tenure_months=12,
        start_date=TODAY - timedelta(days=30),
        due_date=TODAY + timedelta(days=12),
        emi_amount=Decimal("0.00"),
        minimum_payment=Decimal("500.00"),
        notes="",
        status="active",
    )
    alice_vehicle = Debt(
        user_id=ALICE_ID,
        lender_name="Bike Loan",
        loan_type="Vehicle Loan",
        original_principal=Decimal("30000.00"),
        opening_outstanding_balance=Decimal("20000.00"),
        annual_interest_rate=Decimal("10.000"),
        interest_method="reducing_balance",
        tenure_months=12,
        start_date=TODAY - timedelta(days=90),
        due_date=TODAY + timedelta(days=15),
        emi_amount=Decimal("2500.00"),
        minimum_payment=Decimal("0.00"),
        notes="",
        status="active",
    )
    bob_secret_debt = Debt(
        user_id=BOB_ID,
        lender_name="Bob Secret Loan",
        loan_type="Personal Loan",
        original_principal=Decimal("50000.00"),
        opening_outstanding_balance=Decimal("50000.00"),
        annual_interest_rate=Decimal("12.000"),
        interest_method="reducing_balance",
        tenure_months=12,
        start_date=TODAY - timedelta(days=30),
        due_date=TODAY + timedelta(days=5),
        emi_amount=Decimal("5000.00"),
        minimum_payment=Decimal("0.00"),
        notes="",
        status="active",
    )
    db.session.add_all([alice_personal, alice_card, alice_vehicle, bob_secret_debt])
    db.session.commit()
    ALICE_GOAL_EMERGENCY_ID = alice_emergency.id
    ALICE_GOAL_LAPTOP_ID = alice_laptop.id
    ALICE_DEBT_PERSONAL_ID = alice_personal.id
    ALICE_DEBT_CARD_ID = alice_card.id
    ALICE_DEBT_VEHICLE_ID = alice_vehicle.id
    BOB_GOAL_EMERGENCY_ID = bob_emergency.id
    BOB_DEBT_ID = bob_secret_debt.id

check(login("alice10c@example.com").status_code == 200, "Alice login succeeds")


# ---------------------------------------------------------------------------
# 10C.1/10C.3: deterministic language, date, amount and intent parsing
# ---------------------------------------------------------------------------
checks = 0
unit_today = date(2026, 12, 29)

examples = [
    (
        "Innaiku petrol 300 lunch 150 coffee 30",
        3,
        [("petrol", "300.00", "Travel"), ("lunch", "150.00", "Food"), ("coffee", "30.00", "Food")],
        "2026-12-29",
    ),
    (
        "Yesterday I spent 500 on groceries",
        1,
        [("groceries", "500.00", "Food")],
        "2026-12-28",
    ),
    (
        "Nethu biryani 180 tea 15",
        2,
        [("biryani", "180.00", "Food"), ("tea", "15.00", "Food")],
        "2026-12-28",
    ),
    (
        "Bus ticket 40 and metro 50",
        2,
        [("Bus ticket", "40.00", "Travel"), ("metro", "50.00", "Travel")],
        "2026-12-29",
    ),
    (
        "இன்று பெட்ரோல் 300 ரூபாய்",
        1,
        [("பெட்ரோல்", "300.00", "Travel")],
        "2026-12-29",
    ),
    (
        "Swiggy 250, petrol 500, recharge 299",
        3,
        [("Swiggy", "250.00", "Food"), ("petrol", "500.00", "Travel"), ("recharge", "299.00", "Bills")],
        "2026-12-29",
    ),
    (
        "Morning breakfast 60 evening snacks 50",
        2,
        [("Morning breakfast", "60.00", "Food"), ("evening snacks", "50.00", "Food")],
        "2026-12-29",
    ),
]
for text, expected_count, expected_items, expected_date in examples:
    parsed = parse_transactions(text, user_id=ALICE_ID, today=unit_today)
    actual = [(item["title"], item["amount"], item["category"]) for item in parsed["items"]]
    check(
        not parsed["needs_clarification"]
        and len(actual) == expected_count
        and actual == expected_items
        and all(item["date"] == expected_date for item in parsed["items"]),
        f"English/Tanglish/Tamil multi-transaction parse: {text}",
    )

currency_cases = [
    ("₹500 coffee", "500.00", "coffee"),
    ("Rs.500 lunch", "500.00", "lunch"),
    ("1,500 rent", "1500.00", "rent"),
    ("1.5k shopping", "1500.00", "shopping"),
    ("2 lakh bike", "200000.00", "bike"),
    ("250 rupees tea", "250.00", "tea"),
    ("coffee 99.50", "99.50", "coffee"),
    ("petrol 300 via upi", "300.00", "petrol"),
]
for text, expected_amount, expected_title in currency_cases:
    parsed = parse_transactions(text, today=unit_today)
    item = parsed["items"][0] if parsed["items"] else {}
    check(
        not parsed["needs_clarification"]
        and item.get("amount") == expected_amount
        and item.get("title") == expected_title,
        f"Indian currency/lakh/decimal parse: {text}",
    )
check(
    parse_transactions("petrol 300 via upi", today=unit_today)["items"][0]["payment_method"] == "UPI",
    "payment method extracted without altering title",
)
for invalid_text, reason in (
    ("coffee -500", "invalid_amount"),
    ("coffee 0", "invalid_amount"),
    ("call 9876543210", "no_transaction_detected"),
    ("coffee 100 50% off", None),
):
    parsed = parse_transactions(invalid_text, today=unit_today)
    if reason is None:
        check(not parsed["needs_clarification"], "percentage token does not replace real amount")
    else:
        check(
            parsed["needs_clarification"] and parsed["reason"] == reason,
            f"invalid/ignored amount handled: {invalid_text}",
        )

check(
    parse_transactions("12 months EMI 5000", today=unit_today)["items"][0]["amount"] == "5000.00",
    "installment quantity is not confused with amount",
)
date_cases = [
    ("coffee 80 today", "2026-12-29"),
    ("coffee 80 yesterday", "2026-12-28"),
    ("coffee 80 day before yesterday", "2026-12-27"),
    ("coffee 80 innaiku", "2026-12-29"),
    ("coffee 80 nethu", "2026-12-28"),
    ("coffee 80 mundhanethu", "2026-12-27"),
    ("coffee 80 on 2026-12-20", "2026-12-20"),
    ("coffee 80 on 15 December 2026", "2026-12-15"),
]
for text, expected_date in date_cases:
    parsed = parse_transactions(text, today=unit_today)
    check(
        not parsed["needs_clarification"] and parsed["items"][0]["date"] == expected_date,
        f"relative/explicit date parse: {text}",
    )
check(
    parse_transactions("coffee 80 last monday", today=unit_today)["items"][0]["date"] == "2026-12-28",
    "last Monday resolves to previous occurrence",
)
check(
    parse_transactions("coffee 80 on 31/02/2026", today=unit_today)["reason"] == "ambiguous_date",
    "invalid calendar date is rejected as ambiguous",
)
check(
    parse_date_expression("coffee 80 tomorrow", today=unit_today)["ambiguous"],
    "future relative date requires clarification for expense entry",
)
check(
    parse_date_expression("rent 5000 tomorrow", today=unit_today, allow_future=True)["date"]
    == date(2026, 12, 30),
    "future date allowed for reminders",
)
check(now_ist().utcoffset() == timedelta(hours=5, minutes=30), "default timezone is Asia/Kolkata (IST)")
check(detect_date_preset("Last month expenses") == "previous_month", "date preset last month")

intent_cases = [
    ("petrol 300", "ADD_EXPENSE"),
    ("Salary credited 45000", "ADD_INCOME"),
    ("Emergency fund ku 2000 save pannaen", "ADD_SAVINGS"),
    ("Paid 3500 personal loan EMI", "RECORD_DEBT_PAYMENT"),
    ("Remind me to pay electricity bill 1200 tomorrow", "CREATE_REMINDER"),
    ("Show monthly expenses", "GET_EXPENSE_SUMMARY"),
    ("Indha maasam evlo selavu pannirukken?", "GET_EXPENSE_SUMMARY"),
    ("Income this month", "GET_INCOME_SUMMARY"),
    ("Indha maasam income evlo?", "GET_INCOME_SUMMARY"),
    ("Check my budget", "GET_BUDGET_STATUS"),
    ("Show savings", "GET_SAVINGS_STATUS"),
    ("Show outstanding debts", "GET_DEBT_STATUS"),
    ("Show upcoming EMI", "GET_EMI_DETAILS"),
    ("Cash flow", "GET_CASH_FLOW"),
    ("Compare monthly spending", "COMPARE_MONTHS"),
    ("Highest category", "CATEGORY_ANALYSIS"),
    ("Last 10 transactions", "LIST_TRANSACTIONS"),
    ("What is a budget?", "GENERAL_AI_QUESTION"),
    ("Borrowed 5000 from friend", "AMBIGUOUS_REQUEST"),
    ("Add an expense", "ADD_EXPENSE"),
]
for text, expected_intent in intent_cases:
    result = classify_intent(text, language="auto", today=unit_today)
    check(result.intent == expected_intent, f"intent route {text!r} -> {expected_intent}")

check(
    parse_transactions("Freelancing income 5000", action_type="income", today=unit_today)["items"][0]["category"]
    == "Freelancing",
    "income keyword Freelancing maps to existing income category",
)
for text, expected_category in (
    ("Salary credited 45000", "Salary"),
    ("Innaiku delivery income 850", "Delivery Partner"),
    ("Received bonus 10000 yesterday", "Bonus"),
    ("Business income 2500", "Business"),
    ("Salary 35000 credit aachu", "Salary"),
):
    parsed = parse_transactions(text, action_type="income", today=unit_today)
    check(
        parsed["items"][0]["category"] == expected_category
        and parsed["items"][0]["payment_method"] == "Bank Transfer",
        f"smart income parsing: {text}",
    )
check(
    parse_transactions("Expected salary 40000", action_type="income", today=unit_today)["items"][0]["date"]
    == "2026-12-29",
    "expected income parsing keeps date",
)
check(
    classify_intent("Expected salary 40000", today=unit_today).details.get("expected") is True,
    "expected income is marked expected",
)
for text, target in (
    ("Emergency fund ku 2000 save pannaen", "Emergency fund"),
    ("Paid 3500 personal loan EMI", "personal loan EMI"),
    ("Credit card ku 5000 pay pannaen", "Credit card"),
    ("Bike loan 2500 paid", "Bike loan"),
    ("Add 1000 to laptop savings", "laptop savings"),
):
    parsed = parse_entity_action(text, today=unit_today)
    check(parsed["target_text"] == target, f"entity action target parse: {text}")
check(
    parse_entity_action("Credit card ku 5000 pay pannaen", today=unit_today)["payment_type"] == "partial",
    "credit card payment defaults to partial type",
)
check(
    parse_entity_action("Paid 3500 personal loan EMI", today=unit_today)["payment_type"] == "emi",
    "explicit EMI payment type preserved",
)
result = classify_intent("I spent on lunch", today=unit_today)
check(result.intent == "AMBIGUOUS_REQUEST", "missing amount clarification route")
result = classify_intent("coffee without an amount", today=unit_today)
check(result.intent in ("AMBIGUOUS_REQUEST", "GENERAL_AI_QUESTION"), "non-transaction text does not fabricate an expense")
check(
    classify_intent("Borrowed 5000 from friend", today=unit_today).reason == "borrowed_not_income",
    "borrowed money is not classified as earned income",
)

# Follow-up context classification
context = {"intent": "GET_EXPENSE_SUMMARY", "category": None, "date_preset": "current_month"}
follow = classify_intent("Last month?", context=context, today=unit_today)
check(
    follow.intent == "GET_EXPENSE_SUMMARY" and follow.details.get("date_preset") == "previous_month",
    "context follow-up: Last month?",
)
follow = classify_intent("Difference evlo?", context=context, today=unit_today)
check(follow.intent == "COMPARE_MONTHS", "context follow-up: Difference evlo?")
follow = classify_intent(
    "Food mattum sollu.",
    context={"intent": "GET_EXPENSE_SUMMARY", "category": None, "date_preset": "current_month"},
    today=unit_today,
)
check(
    follow.intent == "CATEGORY_ANALYSIS"
    and follow.details.get("category") == "Food"
    and follow.details.get("date_preset") == "current_month",
    "context follow-up: Food mattum sollu.",
)
check(
    classify_intent("Food mattum sollu.", context={}, today=unit_today).intent != "CATEGORY_ANALYSIS",
    "follow-up category filter requires existing context",
)

# Category engine and per-user learned preferences
for title, expected_category in (
    ("Swiggy order", "Food"),
    ("Petrol fill", "Travel"),
    ("Amazon shoes", "Shopping"),
    ("Mobile recharge", "Bills"),
    ("Netflix subscription", "Others"),
):
    check(
        suggest_category(ALICE_ID, title)[0] == expected_category,
        f"deterministic category keyword: {title}",
    )
with app.app_context():
    record_category_correction(ALICE_ID, "Swiggy", "Shopping")
    db.session.commit()
with app.app_context():
    check(suggest_category(ALICE_ID, "Swiggy order")[0] == "Shopping", "user category preference overrides keywords")
    check(suggest_category(BOB_ID, "Swiggy order")[0] == "Food", "category preference is isolated per user")
check(suggest_income_category("Rental house payment", "", "rental income") == "Rental Income", "income category keywords")

# ---------------------------------------------------------------------------
# 10C.7: real authenticated financial answers with Decimal accuracy
# ---------------------------------------------------------------------------

with app.app_context():
    exp = expense_summary(ALICE_ID, "current_month", today=TODAY)
    inc = income_summary(ALICE_ID, "current_month", today=TODAY)
    budget = budget_status_data(ALICE_ID, today=TODAY)
    savings = savings_status_data(ALICE_ID, today=TODAY)
    debts = debt_status_data(ALICE_ID, today=TODAY)
    emi = emi_details_data(ALICE_ID, today=TODAY)
    cash = cash_flow_data(ALICE_ID, today=TODAY)
    comp = compare_months_data(ALICE_ID, today=TODAY)
    cat = category_analysis_data(ALICE_ID, "current_month", today=TODAY)
    txns = list_transactions_data(ALICE_ID, limit=10)

    check(Decimal(exp["total"]) == Decimal("600.00") and exp["count"] == 3, "expense summary uses only Alice current-month rows")
    check(
        dict((row["category"], Decimal(row["amount"])) for row in exp["breakdown"])
        == {"Food": Decimal("300.00"), "Travel": Decimal("200.00"), "Bills": Decimal("100.00")},
        "expense category breakdown amounts accurate",
    )
    check(Decimal(inc["received"]) == Decimal("45850.00"), "income summary received total accurate")
    check(Decimal(inc["expected"]) == Decimal("10000.00"), "income summary expected total kept separate")
    check(Decimal(cash["tracked_cash_flow"]) == Decimal("44250.00"), "tracked cash flow math accurate")
    check(Decimal(budget["overall"]["budget"]) == Decimal("20000.00"), "budget status uses Alice overall budget")
    check(Decimal(budget["overall"]["remaining"]) == Decimal("19400.00"), "budget remaining accurate")
    check(Decimal(savings["total_saved"]) == Decimal("1000.00") and savings["goal_count"] == 4, "savings summary uses Alice goals")
    check(Decimal(debts["total_outstanding"]) == Decimal("55000.00") and debts["active_count"] == 3, "debt summary excludes Bob's debt")
    check(Decimal(debts["monthly_emi_total"]) == Decimal("6000.00"), "monthly EMI total excludes revolving minimum")
    check(Decimal(debts["monthly_minimum_total"]) == Decimal("500.00"), "revolving minimum tracked separately")
    check(emi["next_due"]["lender_name"] == "HDFC", "next EMI selects earliest due debt")
    check(Decimal(comp["change"]) == Decimal("200.00") and comp["change_percent"] == "50.0", "month comparison difference and percent accurate")
    check(cat["highest_category"] == "Food", "highest category analysis accurate")
    check(txns["count"] >= 5 and all(item["title"] != "Bob secret expense" for item in txns["items"]), "transaction list scoped to user")
    check(format_inr(Decimal("1234567.50")) == "₹12,34,567.50", "Indian currency formatting uses Indian digit grouping")

# Deterministic chat queries make ZERO Ollama generation calls
fake_zero = FakeProvider()
query_cases = [
    ("Show monthly expenses", "summary", None, ["600.00", "3 transaction"]),
    ("Indha maasam income evlo?", "summary", None, ["45,850.00", "10,000.00"]),
    ("Check my budget", "budget", None, ["20,000.00", "19,400.00"]),
    ("Show savings", "savings", None, ["1,000.00", "Emergency Fund"]),
    ("Show outstanding debts", "debt", None, ["55,000.00", "HDFC"]),
    ("Show upcoming EMI", "emi", None, ["HDFC", "3,500.00"]),
    ("Cash flow", "cashflow", None, ["44,250.00", "not a bank balance"]),
    ("Compare monthly spending", "comparison", None, ["600.00", "400.00"]),
    ("Highest category", "category", None, ["Food", "300.00"]),
    ("Last 10 transactions", "transactions", None, ["Lunch", "Recharge"]),
]
for content, expected_card_type, _, expected_fragments in query_cases:
    response, events = chat(content, provider=fake_zero)
    meta = event_by_name(events, "meta") or {}
    done = event_by_name(events, "done") or {}
    card = card_from(events) or {}
    answer = token_text(events)
    check(
        response.status_code == 200
        and meta.get("engine") == "rules"
        and meta.get("level") == 1
        and done.get("deterministic") is True
        and card.get("type") == expected_card_type
        and all(fragment in answer for fragment in expected_fragments),
        f"deterministic real-data query: {content}",
    )
check(fake_zero.generation_calls == 0, "all recognized financial queries made zero Ollama generation calls")
check(fake_zero.health_calls == 0, "deterministic queries skipped provider health checks too")

# Transaction parsing must not alter financial records until confirmation
with app.app_context():
    before_expenses = Expense.query.filter_by(user_id=ALICE_ID).count()

fake_action = FakeProvider()
response, events = chat("Innaiku petrol 300 lunch 150 coffee 30", provider=fake_action)
card = card_from(events) or {}
preview = card.get("preview") or {}
check(
    response.status_code == 200
    and card.get("type") == "transaction_preview"
    and card.get("action_type") == "expense"
    and preview.get("status") == "pending"
    and preview.get("total") == "480.00"
    and len(preview.get("items", [])) == 3,
    "multi-transaction message creates deterministic preview card",
)
check(fake_action.generation_calls == 0, "deterministic preview creation made zero Ollama calls")
with app.app_context():
    check(
        Expense.query.filter_by(user_id=ALICE_ID).count() == before_expenses,
        "preview creation does not save expenses automatically",
    )

# Generic add command asks for details without Ollama
fake_generic = FakeProvider()
response, events = chat("Add an expense", provider=fake_generic)
check(
    response.status_code == 200
    and card_from(events) is None
    and "example" in token_text(events).lower()
    and fake_generic.generation_calls == 0
    and fake_generic.health_calls == 0,
    "generic add-expense asks clarification with zero Ollama calls",
)

# ---------------------------------------------------------------------------
# 10C.2: Level-2 structured AI extraction fallback with server validation
# ---------------------------------------------------------------------------
fake_ai = FakeProvider(
    extraction={
        "items": [
            {
                "title": "Team dinner",
                "amount": "250.50",
                "category": "Food",
                "date": TODAY.isoformat(),
                "payment_method": "UPI",
                "description": "Dinner",
                "user_id": BOB_ID,
            }
        ]
    }
)
response, events = chat("spent five hundred on team dinner", provider=fake_ai)
card = card_from(events) or {}
preview = card.get("preview") or {}
meta = event_by_name(events, "meta") or {}
check(
    response.status_code == 200
    and fake_ai.extract_calls == 1
    and fake_ai.health_calls >= 1
    and meta.get("engine") == "ai_extraction"
    and meta.get("level") == 2
    and card.get("type") == "transaction_preview"
    and preview.get("items", [{}])[0].get("title") == "Team dinner",
    "Level-2 AI extraction runs only when deterministic parse is not confident",
)
with app.app_context():
    check(Expense.query.filter_by(user_id=ALICE_ID).count() == before_expenses, "AI extraction only proposes preview, never saves")
token = preview["token"]
reset_rate_limits()
confirm_resp = client.post(f"/astra/api/previews/{token}/confirm", json={})
check(confirm_resp.status_code == 200, "AI-proposed preview confirms explicitly")
with app.app_context():
    saved_ai_expense = Expense.query.filter_by(user_id=ALICE_ID, title="Team dinner").first()
    bob_ai_expense = Expense.query.filter_by(user_id=BOB_ID, title="Team dinner").first()
    check(
        saved_ai_expense is not None
        and saved_ai_expense.amount == 250.5
        and saved_ai_expense.payment_method == "UPI"
        and bob_ai_expense is None,
        "AI output cannot choose another user; server enforces ownership",
    )
    db.session.delete(saved_ai_expense)
    db.session.commit()

fake_bad_ai = FakeProvider(
    extraction={
        "items": [
            {
                "title": "Bad amount",
                "amount": "-50",
                "category": "NotACategory",
                "date": "not-a-date",
                "payment_method": "Cash",
            }
        ]
    }
)
response, events = chat("spent five hundred on bad amount", provider=fake_bad_ai)
check(
    response.status_code == 200
    and card_from(events) is None
    and fake_bad_ai.extract_calls == 1,
    "invalid AI extraction is rejected server-side without preview",
)
with app.app_context():
    check(Expense.query.filter_by(user_id=ALICE_ID, title="Bad amount").count() == 0, "invalid AI amount never reaches DB")

fake_error_ai = FakeProvider(extraction_error=ValueError("broken json"))
response, events = chat("spent five hundred on broken item", provider=fake_error_ai)
check(response.status_code == 200 and card_from(events) is None, "AI extraction failure falls back safely to clarification")

# ---------------------------------------------------------------------------
# Context lifecycle and follow-up queries via API
# ---------------------------------------------------------------------------
response, events = chat("Show monthly expenses", provider=fake_zero)
meta = event_by_name(events, "meta") or {}
conversation_id = meta.get("conversation_id")
check(bool(conversation_id), "deterministic query persists conversation id")
context_resp = client.get(f"/astra/api/conversations/{conversation_id}/context")
context_json = context_resp.get_json() or {}
check(
    context_resp.status_code == 200
    and context_json["context"]["intent"] == "GET_EXPENSE_SUMMARY"
    and context_json["context"]["date_preset"] == "current_month",
    "conversation context is stored for follow-ups",
)
response, events = chat("Food mattum sollu.", conversation_id=conversation_id, provider=fake_zero)
card = card_from(events) or {}
check(
    response.status_code == 200
    and card.get("type") == "category"
    and "300.00" in token_text(events)
    and "Food" in token_text(events),
    "follow-up Food mattum sollu uses stored context and real data",
)
response, events = chat("Last month?", conversation_id=conversation_id, provider=fake_zero)
card = card_from(events) or {}
check(
    response.status_code == 200
    and card.get("type") == "category"
    and "400.00" in token_text(events),
    "follow-up Last month? uses previous-month context",
)
response, events = chat("Show monthly expenses", provider=fake_zero)
conversation_id2 = (event_by_name(events, "meta") or {}).get("conversation_id")
response, events = chat("Difference evlo?", conversation_id=conversation_id2, provider=fake_zero)
card = card_from(events) or {}
check(
    response.status_code == 200
    and card.get("type") == "comparison"
    and "200.00" in token_text(events),
    "follow-up Difference evlo? answers comparison from context",
)
delete_ctx = client.delete(f"/astra/api/conversations/{conversation_id}/context")
check(delete_ctx.status_code == 200 and delete_ctx.get_json().get("cleared") is True, "context clear endpoint works")
after_clear = client.get(f"/astra/api/conversations/{conversation_id}/context").get_json()["context"]
check(after_clear["intent"] is None, "cleared context no longer applies")
# Another user cannot read/clear Alice's context
logout()
login("bob10c@example.com")
bob_ctx = client.get(f"/astra/api/conversations/{conversation_id}/context")
bob_clear = client.delete(f"/astra/api/conversations/{conversation_id}/context")
check(
    bob_ctx.status_code == 404 and bob_clear.status_code == 404,
    "other user cannot read or clear conversation context",
)
# Bob's questions only see Bob's data
response, events = chat("Show monthly expenses", provider=fake_zero)
check("99,999.00" in token_text(events) and "600.00" not in token_text(events), "financial answers are isolated per authenticated user")
logout()
login("alice10c@example.com")

# ---------------------------------------------------------------------------
# 10C.4: preview edit, confirm, cancel, expiry, idempotency, ownership, CSRF
# ---------------------------------------------------------------------------
response, events = chat("Swiggy 250, petrol 500, recharge 299", provider=fake_zero)
expense_card = card_from(events) or {}
expense_preview = expense_card.get("preview") or {}
expense_token = expense_preview.get("token")
check(bool(expense_token) and expense_preview.get("total") == "1049.00", "multi-item expense preview total accurate")

# Unauthenticated access is blocked
logout()
unauth = client.post(f"/astra/api/previews/{expense_token}/confirm", json={})
check(unauth.status_code in (302, 401), "unauthenticated preview confirm is denied")
login("alice10c@example.com")

# Other user cannot read/edit/confirm/cancel Alice's preview
logout()
login("bob10c@example.com")
for method, url, body in (
    ("get", f"/astra/api/previews/{expense_token}", None),
    ("patch", f"/astra/api/previews/{expense_token}", {"items": []}),
    ("post", f"/astra/api/previews/{expense_token}/confirm", {}),
    ("post", f"/astra/api/previews/{expense_token}/cancel", {}),
):
    reset_rate_limits()
    resp = getattr(client, method)(url, json=body) if body is not None else getattr(client, method)(url)
    check(resp.status_code == 404, f"preview ownership enforced for {method.upper()} {url.split('/')[-1]}")
logout()
login("alice10c@example.com")

# Edit validation: invalid amount/category/item list rejected; valid edits normalized
reset_rate_limits()
bad_edit = client.patch(
    f"/astra/api/previews/{expense_token}",
    json={"items": [{"title": "Bad", "amount": "-1", "category": "Invalid", "date": "bad-date"}]},
)
check(bad_edit.status_code == 400 and bad_edit.get_json().get("ok") is False, "invalid preview edit is rejected server-side")
too_many = client.patch(
    f"/astra/api/previews/{expense_token}",
    json={"items": [{"title": "x", "amount": "1", "category": "Food", "date": TODAY.isoformat()}] * 26},
)
check(too_many.status_code == 400, "preview edit enforces item limit")
empty_edit = client.patch(f"/astra/api/previews/{expense_token}", json={"items": []})
check(empty_edit.status_code == 400, "preview edit requires at least one item")

edit_items = [
    {
        "title": "Swiggy dinner",
        "amount": "275.50",
        "category": "Food",
        "date": TODAY.isoformat(),
        "payment_method": "UPI",
        "description": "Edited",
    },
    {
        "title": "Metro card",
        "amount": "150.25",
        "category": "Travel",
        "date": PREV_DATE.isoformat(),
        "payment_method": "Wallet",
        "description": "Added item",
    },
]
edit_resp = client.patch(f"/astra/api/previews/{expense_token}", json={"items": edit_items})
edited = (edit_resp.get_json() or {}).get("preview") or {}
check(
    edit_resp.status_code == 200
    and edited.get("total") == "425.75"
    and len(edited.get("items", [])) == 2
    and edited["items"][0]["title"] == "Swiggy dinner"
    and edited["items"][0]["payment_method"] == "UPI"
    and edited["items"][1]["category"] == "Travel",
    "preview edit supports fields/add/remove with recomputed total",
)
reset_rate_limits()
confirm_resp = client.post(f"/astra/api/previews/{expense_token}/confirm", json={})
confirmed = (confirm_resp.get_json() or {})
check(
    confirm_resp.status_code == 200
    and confirmed.get("already_confirmed") is False
    and confirmed["preview"]["status"] == "confirmed"
    and confirmed["result"]["item_count"] == 2
    and confirmed["result"]["total"] == "425.75",
    "explicit confirm commits edited preview items",
)
with app.app_context():
    saved_items = Expense.query.filter_by(user_id=ALICE_ID, title="Swiggy dinner").all()
    metro_items = Expense.query.filter_by(user_id=ALICE_ID, title="Metro card").all()
    check(
        len(saved_items) == 1
        and saved_items[0].amount == 275.5
        and saved_items[0].payment_method == "UPI"
        and len(metro_items) == 1
        and str(metro_items[0].category) == "Travel",
        "confirmed expense rows contain edited values",
    )
    check(Expense.query.filter_by(user_id=BOB_ID, title="Swiggy dinner").count() == 0, "confirmed rows belong only to owner")

# Idempotent duplicate confirm does not duplicate rows
reset_rate_limits()
second_confirm = client.post(f"/astra/api/previews/{expense_token}/confirm", json={})
check(
    second_confirm.status_code == 200
    and second_confirm.get_json().get("already_confirmed") is True,
    "duplicate confirm returns idempotent already-confirmed result",
)
with app.app_context():
    check(
        Expense.query.filter_by(user_id=ALICE_ID, title="Swiggy dinner").count() == 1,
        "duplicate confirm does not create duplicate rows",
    )
    for row in Expense.query.filter_by(user_id=ALICE_ID, title="Swiggy dinner").all():
        db.session.delete(row)
    for row in Expense.query.filter_by(user_id=ALICE_ID, title="Metro card").all():
        db.session.delete(row)
    db.session.commit()

# Cancel flow
reset_rate_limits()
response, events = chat("Bus ticket 40 and metro 50", provider=fake_zero)
cancel_preview_data = (card_from(events) or {}).get("preview") or {}
cancel_token = cancel_preview_data.get("token")
cancel_resp = client.post(f"/astra/api/previews/{cancel_token}/cancel", json={})
check(
    cancel_resp.status_code == 200
    and cancel_resp.get_json()["preview"]["status"] == "cancelled",
    "preview cancel endpoint marks preview cancelled",
)
reset_rate_limits()
confirm_cancelled = client.post(f"/astra/api/previews/{cancel_token}/confirm", json={})
check(confirm_cancelled.status_code == 400, "cancelled preview cannot be confirmed")
with app.app_context():
    check(Expense.query.filter_by(user_id=ALICE_ID, title="Bus ticket", date=CURRENT_DATE).count() == 0, "cancelled preview saves nothing")

# Expired preview cannot be edited or confirmed
reset_rate_limits()
response, events = chat("coffee 30", provider=fake_zero)
expire_token = ((card_from(events) or {}).get("preview") or {}).get("token")
with app.app_context():
    row = AITransactionPreview.query.filter_by(token=expire_token, user_id=ALICE_ID).first()
    row.expires_at = datetime.utcnow() - timedelta(minutes=1)
    db.session.commit()
reset_rate_limits()
expired_get = client.get(f"/astra/api/previews/{expire_token}")
check(expired_get.status_code == 200 and expired_get.get_json()["preview"]["status"] == "expired", "expired preview reports expired status")
reset_rate_limits()
expired_confirm = client.post(f"/astra/api/previews/{expire_token}/confirm", json={})
check(
    expired_confirm.status_code == 409 and expired_confirm.get_json().get("code") == "preview_expired",
    "expired preview confirm returns 409 preview_expired",
)

# CSRF protection on new write endpoints
reset_rate_limits()
response, events = chat("tea 15", provider=fake_zero)
csrf_preview_token = ((card_from(events) or {}).get("preview") or {}).get("token")
app.config["WTF_CSRF_ENABLED"] = True
try:
    page = client.get("/astra").get_data(as_text=True)
    match = re.search(r'name="csrf-token" content="([^"]+)"', page)
    csrf_token = match.group(1) if match else ""
    check(bool(csrf_token), "ASTRA page exposes CSRF token for Phase 10C endpoints")
    no_csrf_patch = client.patch(
        f"/astra/api/previews/{csrf_preview_token}",
        json={"items": [{"title": "tea", "amount": "15", "category": "Food", "date": TODAY.isoformat()}]},
    )
    no_csrf_confirm = client.post(f"/astra/api/previews/{csrf_preview_token}/confirm", json={})
    no_csrf_cancel = client.post(f"/astra/api/previews/{csrf_preview_token}/cancel", json={})
    no_csrf_context = client.delete(f"/astra/api/conversations/{conversation_id}/context")
    no_csrf_pref = client.post(
        "/astra/api/categories/preferences",
        json={"title": "Test", "category": "Food"},
    )
    check(
        all(
            resp.status_code == 400 and resp.get_json().get("code") == "csrf_failed"
            for resp in (
                no_csrf_patch,
                no_csrf_confirm,
                no_csrf_cancel,
                no_csrf_context,
                no_csrf_pref,
            )
        ),
        "all new Phase 10C write endpoints require CSRF token",
    )
    reset_rate_limits()
    with_csrf = client.post(
        f"/astra/api/previews/{csrf_preview_token}/cancel",
        json={},
        headers={"X-CSRFToken": csrf_token},
    )
    check(with_csrf.status_code == 200, "valid CSRF token allows Phase 10C write action")
finally:
    app.config["WTF_CSRF_ENABLED"] = False

# Category correction via preview confirm is stored per-user
reset_rate_limits()
response, events = chat("Tea 20", provider=fake_zero)
chai_token = ((card_from(events) or {}).get("preview") or {}).get("token")
reset_rate_limits()
chai_edit = client.patch(
    f"/astra/api/previews/{chai_token}",
    json={"items": [{"title": "Tea", "amount": "20", "category": "Others", "date": TODAY.isoformat(), "payment_method": "Cash"}]},
)
check(chai_edit.status_code == 200, "editing category on preview succeeds")
reset_rate_limits()
chai_confirm = client.post(f"/astra/api/previews/{chai_token}/confirm", json={})
check(chai_confirm.status_code == 200, "corrected category preview confirms")
with app.app_context():
    check(suggest_category(ALICE_ID, "Tea")[0] == "Others", "confirmed category correction becomes Alice preference")
    check(suggest_category(BOB_ID, "Tea")[0] == "Food", "category correction does not leak to Bob")

# Category preference API validation
reset_rate_limits()
pref_create = client.post(
    "/astra/api/categories/preferences",
    json={"title": "Auto Rickshaw", "category": "Travel"},
)
check(pref_create.status_code == 200, "category preference API creates user preference")
reset_rate_limits()
pref_bad = client.post(
    "/astra/api/categories/preferences",
    json={"title": "Bad", "category": "NotReal"},
)
check(pref_bad.status_code == 400, "category preference API validates existing categories")
reset_rate_limits()
pref_list = client.get("/astra/api/categories/preferences").get_json()
check(
    pref_list.get("ok") is True
    and any(item["keyword"] == "swiggy" and item["category"] == "Shopping" for item in pref_list["preferences"]),
    "category preference API lists user-owned preferences",
)

# Atomic rollback when one preview item fails during execution
reset_rate_limits()
response, events = chat("Remind me to pay electricity bill 1200 tomorrow", provider=fake_zero)
reminder_card = card_from(events) or {}
reminder_items = (reminder_card.get("preview") or {}).get("items") or []
check(
    reminder_card.get("type") == "transaction_preview"
    and reminder_card.get("action_type") == "reminder"
    and reminder_items
    and reminder_items[0]["title"].lower().find("electricity") >= 0,
    "reminder intent creates a preview card",
)
reminder_token = (reminder_card.get("preview") or {}).get("token")
duplicate_reminders = [
    {
        "title": "Electricity bill",
        "due_date": (TODAY + timedelta(days=1)).isoformat(),
        "reminder_type": "electricity",
        "amount": "1200",
    },
    {
        "title": "Electricity bill",
        "due_date": (TODAY + timedelta(days=1)).isoformat(),
        "reminder_type": "electricity",
        "amount": "1200",
    },
]
reset_rate_limits()
rem_edit = client.patch(f"/astra/api/previews/{reminder_token}", json={"items": duplicate_reminders})
check(rem_edit.status_code == 200, "reminder preview accepts multi-item edit before confirm")
with app.app_context():
    before_reminders = Reminder.query.filter_by(user_id=ALICE_ID).count()
reset_rate_limits()
rem_confirm = client.post(f"/astra/api/previews/{reminder_token}/confirm", json={})
check(rem_confirm.status_code == 400, "duplicate reminder item fails during atomic confirm")
with app.app_context():
    check(
        Reminder.query.filter_by(user_id=ALICE_ID).count() == before_reminders,
        "failed confirm rolls back all items atomically",
    )
    check(Reminder.query.filter_by(user_id=BOB_ID).count() == 0, "failed reminder did not touch other user")

# ---------------------------------------------------------------------------
# 10C.5: income preview + confirmation
# ---------------------------------------------------------------------------
with app.app_context():
    income_before = Income.query.filter_by(user_id=ALICE_ID).count()
    expense_before_income = Expense.query.filter_by(user_id=ALICE_ID).count()
response, events = chat("Innaiku delivery income 850", provider=fake_zero)
income_card = card_from(events) or {}
income_preview = income_card.get("preview") or {}
check(
    income_card.get("action_type") == "income"
    and income_preview.get("items", [{}])[0].get("category") == "Delivery Partner"
    and income_preview.get("items", [{}])[0].get("income_status") == "received"
    and income_preview.get("total") == "850.00",
    "income message creates income preview with suggested category",
)
reset_rate_limits()
income_confirm = client.post(f"/astra/api/previews/{income_preview['token']}/confirm", json={})
check(income_confirm.status_code == 200, "income preview confirms explicitly")
with app.app_context():
    check(Income.query.filter_by(user_id=ALICE_ID).count() == income_before + 1, "confirmed income row saved")
    check(Expense.query.filter_by(user_id=ALICE_ID).count() == expense_before_income, "income is not stored as expense")

response, events = chat("Expected salary 40000", provider=fake_zero)
expected_preview = (card_from(events) or {}).get("preview") or {}
check(
    expected_preview.get("items", [{}])[0].get("income_status") == "expected",
    "expected income preview keeps expected status separate",
)
reset_rate_limits()
client.post(f"/astra/api/previews/{expected_preview['token']}/confirm", json={})
with app.app_context():
    inc_now = income_summary(ALICE_ID, "current_month", today=TODAY)
    check(
        Decimal(inc_now["expected"]) == Decimal("50000.00")
        and Decimal(inc_now["received"]) == Decimal("46700.00"),
        "income summary separates received vs expected after confirmations",
    )

# Borrowed money is rejected as income
response, events = chat("Borrowed 5000 from friend", provider=fake_zero)
check(
    response.status_code == 200
    and card_from(events) is None
    and "not earned income" in token_text(events).lower(),
    "borrowed money does not create income preview",
)
with app.app_context():
    check(Income.query.filter_by(user_id=ALICE_ID, amount=Decimal("5000.00")).count() == 0, "borrowed money not saved as income")

# ---------------------------------------------------------------------------
# 10C.6: savings contributions and debt payments
# ---------------------------------------------------------------------------
with app.app_context():
    savings_tx_before = SavingsTransaction.query.filter_by(user_id=ALICE_ID).count()
    expenses_before_savings = Expense.query.filter_by(user_id=ALICE_ID).count()
response, events = chat("Emergency fund ku 2000 save pannaen", provider=fake_zero)
savings_card = card_from(events) or {}
savings_preview = savings_card.get("preview") or {}
savings_item = (savings_preview.get("items") or [{}])[0]
check(
    savings_card.get("action_type") == "savings_contribution"
    and savings_item.get("goal_id") == ALICE_GOAL_EMERGENCY_ID
    and savings_item.get("goal_id") != BOB_GOAL_EMERGENCY_ID
    and savings_preview.get("total") == "2000.00",
    "savings phrase matches only current user's goal and creates preview",
)
reset_rate_limits()
savings_confirm = client.post(f"/astra/api/previews/{savings_preview['token']}/confirm", json={})
check(savings_confirm.status_code == 200, "savings contribution preview confirms")
with app.app_context():
    check(SavingsTransaction.query.filter_by(user_id=ALICE_ID).count() == savings_tx_before + 1, "savings contribution recorded")
    check(Expense.query.filter_by(user_id=ALICE_ID).count() == expenses_before_savings, "savings contribution is not saved as an expense")
    goal = SavingsGoal.query.filter_by(user_id=ALICE_ID, id=ALICE_GOAL_EMERGENCY_ID).first()
    check(savings_status_data(ALICE_ID, today=TODAY)["goals"][0]["saved"] == "3000.00", "savings goal balance updates after confirm")
    check(BOB_GOAL_EMERGENCY_ID != goal.id, "savings contribution never touches another user's goal")

# Multiple matching savings goals require selection, no preview
response, events = chat("Save 500 for car bike", provider=fake_zero)
check(
    card_from(events) is None and "Multiple savings goals match" in token_text(events),
    "multiple savings goal matches ask for selection without preview",
)

# No matching savings goal -> nothing saved
response, events = chat("Add 1000 to vacation savings", provider=fake_zero)
check(
    card_from(events) is None and "could not find a matching savings goal" in token_text(events).lower(),
    "unknown savings goal does not invent a goal or preview",
)

# Debt EMI payment with principal/interest separation and due-date advance
with app.app_context():
    personal = Debt.query.filter_by(user_id=ALICE_ID, id=ALICE_DEBT_PERSONAL_ID).first()
    original_due = personal.due_date
    expense_before_debt = Expense.query.filter_by(user_id=ALICE_ID).count()
response, events = chat("Paid 3500 personal loan EMI", provider=fake_zero)
debt_card = card_from(events) or {}
debt_preview = debt_card.get("preview") or {}
debt_item = (debt_preview.get("items") or [{}])[0]
check(
    debt_card.get("action_type") == "debt_payment"
    and debt_item.get("debt_id") == ALICE_DEBT_PERSONAL_ID
    and debt_item.get("payment_type") == "emi"
    and Decimal(debt_item.get("principal_component", "0")) > 0
    and Decimal(debt_item.get("interest_component", "0")) > 0
    and Decimal(debt_item["principal_component"]) + Decimal(debt_item["interest_component"]) == Decimal("3500.00"),
    "debt payment preview uses Phase 9 breakdown with principal/interest separation",
)
reset_rate_limits()
debt_confirm = client.post(f"/astra/api/previews/{debt_preview['token']}/confirm", json={})
check(debt_confirm.status_code == 200, "debt payment preview confirms")
with app.app_context():
    personal = Debt.query.filter_by(user_id=ALICE_ID, id=ALICE_DEBT_PERSONAL_ID).first()
    payment = DebtPayment.query.filter_by(user_id=ALICE_ID, debt_id=personal.id).first()
    check(payment is not None and payment.amount == Decimal("3500.00"), "debt payment row persisted")
    check(
        payment.principal_component > 0 and payment.interest_component > 0,
        "persisted debt payment preserves principal and interest components",
    )
    check(personal.due_date > original_due, "EMI payment advances next due date")
    check(Expense.query.filter_by(user_id=ALICE_ID).count() == expense_before_debt, "principal repayment is not saved as an expense")
    check(Decimal(debt_status_data(ALICE_ID, today=TODAY)["total_outstanding"]) == Decimal("55000.00") - payment.principal_component,
          "outstanding debt reduces by principal component only")
    bob_payment = DebtPayment.query.filter_by(user_id=BOB_ID).count()
    check(bob_payment == 0, "debt payment does not affect another user")

# Duplicate identical EMI payment is prevented
response, events = chat("Paid 3500 personal loan EMI", provider=fake_zero)
check(
    card_from(events) is None and "identical repayment" in token_text(events).lower(),
    "duplicate identical EMI payment is blocked at preview time",
)

# Credit card partial payment uses partial type and principal-only breakdown
response, events = chat("Credit card ku 5000 pay pannaen", provider=fake_zero)
card_preview = (card_from(events) or {}).get("preview") or {}
card_item = (card_preview.get("items") or [{}])[0]
check(
    card_item.get("debt_id") == ALICE_DEBT_CARD_ID
    and card_item.get("payment_type") == "partial"
    and Decimal(card_item.get("principal_component", "0")) == Decimal("5000.00")
    and Decimal(card_item.get("interest_component", "0")) == Decimal("0.00"),
    "credit card payment applies principal directly and is not an expense",
)
reset_rate_limits()
card_confirm = client.post(f"/astra/api/previews/{card_preview['token']}/confirm", json={})
check(card_confirm.status_code == 200, "credit card repayment confirms")
with app.app_context():
    card_debt = Debt.query.filter_by(user_id=ALICE_ID, id=ALICE_DEBT_CARD_ID).first()
    check(card_debt.status == "closed", "fully repaid revolving debt closes")

# Another user's debt is never matched for Alice
response, events = chat("Paid 1000 Bob Secret Loan EMI", provider=fake_zero)
check(card_from(events) is None, "Alice cannot create a preview against Bob's debt")

# Multiple debt matches ask for selection
with app.app_context():
    db.session.add_all(
        [
            Debt(
                user_id=ALICE_ID,
                lender_name="Shared Bank",
                loan_type="Personal Loan",
                original_principal=Decimal("10000.00"),
                opening_outstanding_balance=Decimal("10000.00"),
                annual_interest_rate=Decimal("10.000"),
                interest_method="reducing_balance",
                tenure_months=12,
                start_date=TODAY,
                due_date=TODAY + timedelta(days=20),
                emi_amount=Decimal("900.00"),
                minimum_payment=Decimal("0.00"),
                notes="",
                status="active",
            ),
            Debt(
                user_id=ALICE_ID,
                lender_name="Shared Bank",
                loan_type="Vehicle Loan",
                original_principal=Decimal("20000.00"),
                opening_outstanding_balance=Decimal("20000.00"),
                annual_interest_rate=Decimal("10.000"),
                interest_method="reducing_balance",
                tenure_months=24,
                start_date=TODAY,
                due_date=TODAY + timedelta(days=21),
                emi_amount=Decimal("950.00"),
                minimum_payment=Decimal("0.00"),
                notes="",
                status="active",
            ),
        ]
    )
    db.session.commit()
response, events = chat("Paid 500 shared bank EMI", provider=fake_zero)
check(
    card_from(events) is None and "Multiple debts match" in token_text(events),
    "multiple matching debts ask for selection without preview",
)

# Debt status question uses actual rows
response, events = chat("Show outstanding debts", provider=fake_zero)
check(
    "55,000.00" not in token_text(events)
    and card_from(events) is not None
    and card_from(events).get("type") == "debt",
    "debt query reflects updated confirmed payments rather than stale values",
)

# ---------------------------------------------------------------------------
# Action rate limiting
# ---------------------------------------------------------------------------
reset_rate_limits()
last_status = None
last_data = None
for index in range(astra_routes.ACTION_RATE_LIMIT_MAX + 1):
    response = client.post(
        "/astra/api/categories/preferences",
        json={"title": f"Limit item {index}", "category": "Others"},
    )
    last_status = response.status_code
    last_data = response.get_json()
check(
    last_status == 429 and last_data.get("code") == "rate_limited",
    "Phase 10C action endpoints enforce per-user rate limit",
)
reset_rate_limits()

# ---------------------------------------------------------------------------
# 10C.9: UI static/HTML checks
# ---------------------------------------------------------------------------
page_html = client.get("/astra").get_data(as_text=True)
check("Personal financial database integration arrives in Phase 10C." not in page_html, "Phase 10B placeholder removed from ASTRA UI")
for suggestion in (
    "Show monthly expenses",
    "Check my budget",
    "Add an expense",
    "Show outstanding debts",
    "Compare monthly spending",
    "Show upcoming EMI",
):
    check(suggestion in page_html, f"suggested prompt present: {suggestion}")
for element_id in (
    "astraSidebarToggle",
    "astraFullscreenToggle",
    "astraClearContextBtn",
    "astraWelcome",
    "astraSuggestions",
):
    check(f'id="{element_id}"' in page_html, f"ASTRA UI control present: {element_id}")
js_text = (ROOT / "app" / "static" / "js" / "astra.js").read_text(encoding="utf-8")
css_text = (ROOT / "app" / "static" / "css" / "astra.css").read_text(encoding="utf-8")
for needle in (
    "renderPreviewCard",
    "renderFinanceCard",
    "formatInr",
    "categoryIcon",
    "astra:financial-data-changed",
    "astraSidebarToggle",
    "astraFullscreenToggle",
    "astraClearContextBtn",
):
    check(needle in js_text, f"ASTRA JS integrates {needle}")
for needle in (
    ".astra-preview-card",
    ".astra-finance-card",
    ".astra-sidebar-collapsed",
    ".astra-fullscreen",
    ".astra-skeleton",
    ".astra-category-icon",
):
    check(needle in css_text, f"ASTRA CSS styles {needle}")
check("innerHTML" not in js_text, "ASTRA client still avoids innerHTML sinks")

# ---------------------------------------------------------------------------
# 10C.11: migration upgrade/downgrade on isolated SQLite
# ---------------------------------------------------------------------------
migration_db = TMP / "phase10c-migration.db"


def migration_env():
    env = os.environ.copy()
    for key in list(env):
        if key in {
            "APP_ENV",
            "FLASK_DEBUG",
            "RENDER",
            "SECRET_KEY",
            "DATABASE_URL",
            "DB_AUTO_CREATE",
            "SEED_DEMO_DATA",
            "AI_ENABLED",
        }:
            env.pop(key, None)
    env.update(
        {
            "APP_ENV": "development",
            "SECRET_KEY": "p10c-migration-secret-" + "m" * 16,
            "DATABASE_URL": f"sqlite:///{migration_db}",
            "DB_AUTO_CREATE": "false",
            "PYTHONPATH": str(ROOT),
        }
    )
    return env


def flask_migrate(*args):
    return subprocess.run(
        [sys.executable, "-m", "flask", "--app", "wsgi", *args],
        cwd=str(ROOT),
        env=migration_env(),
        capture_output=True,
        text=True,
        timeout=90,
    )


result = flask_migrate("db", "upgrade", "head")
check(result.returncode == 0, "fresh isolated DB upgrades to Phase 10C head")
conn = sqlite3.connect(migration_db)
revision = conn.execute("SELECT version_num FROM alembic_version").fetchone()[0]
tables = {row[0] for row in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")}
expense_cols = {row[1] for row in conn.execute("PRAGMA table_info('expenses')")}
from alembic.config import Config as _AlembicConfig
from alembic.script import ScriptDirectory as _ScriptDirectory

_alembic_cfg = _AlembicConfig(str(ROOT / "migrations" / "alembic.ini"))
_alembic_cfg.set_main_option("script_location", str(ROOT / "migrations"))
_expected_head = _ScriptDirectory.from_config(_alembic_cfg).get_current_head()
check(revision == _expected_head, f"migration head is {_expected_head}")
check(
    {
        "ai_transaction_previews",
        "ai_conversation_contexts",
        "ai_category_preferences",
        "ai_action_audits",
    }
    <= tables,
    "Phase 10C tables created by migration",
)
check("payment_method" in expense_cols, "migration adds expenses.payment_method")
check("card_json" in {row[1] for row in conn.execute("PRAGMA table_info('ai_messages')")}, "migration adds ai_messages.card_json")
conn.close()

result = flask_migrate("db", "downgrade", "0004_phase10_astra")
check(result.returncode == 0, "Phase 10C migration downgrades cleanly")
conn = sqlite3.connect(migration_db)
revision = conn.execute("SELECT version_num FROM alembic_version").fetchone()[0]
tables = {row[0] for row in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")}
expense_cols = {row[1] for row in conn.execute("PRAGMA table_info('expenses')")}
check(revision == "0004_phase10_astra", "downgrade returns to 0004_phase10_astra")
check(
    not ({"ai_transaction_previews", "ai_conversation_contexts", "ai_category_preferences", "ai_action_audits"} & tables),
    "downgrade removes Phase 10C tables",
)
check("payment_method" not in expense_cols, "downgrade removes expenses.payment_method")
conn.close()
result = flask_migrate("db", "upgrade", "head")
check(result.returncode == 0, "Phase 10C migration re-upgrades cleanly")

# Ollama optimization config defaults and status cache behaviour
from app.ai.config import AIConfig, load_ai_config  # noqa: E402
from app.ai.performance import clear_health_cache, get_cached_health  # noqa: E402

default_cfg = AIConfig()
check(default_cfg.think is False and default_cfg.keep_alive == "15m", "Ollama speed defaults: think=false and keep-alive")
check(default_cfg.max_concurrency == 1 and default_cfg.status_cache_seconds == 15, "Ollama concurrency and status cache defaults")
loads = {"count": 0}


def loader():
    loads["count"] += 1
    return {"ok": True}


clear_health_cache()
get_cached_health("test-key", loader, ttl_seconds=15)
get_cached_health("test-key", loader, ttl_seconds=15)
check(loads["count"] == 1, "provider health cache avoids repeated per-message health checks")

# Reasoning tag edge cases: orphan closers and incomplete tags never leak
from app.ai.privacy import ThinkingStreamFilter, strip_thinking  # noqa: E402

check(strip_thinking("a<think>secret</think>b") == "ab", "complete think blocks stripped")
check(strip_thinking("a<think>unfinished secret") == "a", "incomplete think block stripped")
check(strip_thinking("a</think>visible") == "avisible", "orphan closing think tag stripped")
check(strip_thinking("a</think") == "a", "incomplete orphan closing think tag stripped")
for chunks, expected in (
    (("Hello ", "</think>", " world"), "Hello  world"),
    (("Hello ", "</thi", "nk> world"), "Hello  world"),
    (("Hello ", "<think", ">secret never closes"), "Hello "),
    (("Hello ", "<thi"), "Hello "),
):
    filter_ = ThinkingStreamFilter()
    streamed = "".join(filter_.feed(chunk) for chunk in chunks) + filter_.finish()
    check(streamed == expected, f"stream filter handles reasoning tag edge case: {expected!r}")

# ---------------------------------------------------------------------------
# Final safety checks
# ---------------------------------------------------------------------------
with app.app_context():
    check(
        Expense.query.filter_by(user_id=BOB_ID).count() == 1
        and Expense.query.filter_by(user_id=BOB_ID).first().amount == 99999.0,
        "Bob's original financial records remain unchanged",
    )
    check(AIActionAudit.query.filter_by(user_id=ALICE_ID).count() > 0, "preview lifecycle writes minimal audit metadata")
    from app.models import AIConversation  # local import for ownership assertion

    contexts = AIConversationContext.query.all()
    check(
        all(
            AIConversation.query.filter_by(
                id=ctx.conversation_id, user_id=ctx.user_id
            ).first()
            is not None
            for ctx in contexts
        ),
        "context rows remain scoped to their owner",
    )


real_hash_after = hashlib.sha256(REAL_DB.read_bytes()).hexdigest() if REAL_DB.exists() else None
check(real_db_hash_before == real_hash_after, "real expenses.db file unchanged by Phase 10C tests")

print(f"\nPhase 10C tests: {passed} passed, 0 failed, 0 skipped")
