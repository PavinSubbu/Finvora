"""Phase 8 regression suite: session auth, CRUD, validation, security, analytics.

Uses an isolated temporary SQLite database so the real expenses.db is never
modified. Run from the repository root with: python tests/phase8_test.py
"""

import atexit
import csv
import hashlib
import io
import os
import pathlib
import re
import shutil
import subprocess
import sys
import tempfile
from datetime import date, timedelta
from decimal import Decimal

ROOT = pathlib.Path(__file__).resolve().parents[1]
TMP = pathlib.Path(tempfile.mkdtemp(prefix="cloud-expense-phase8-"))
atexit.register(shutil.rmtree, TMP, ignore_errors=True)
DB_PATH = TMP / "test.db"

REAL_DB = ROOT / "expenses.db"
real_db_hash_before = (
    hashlib.sha256(REAL_DB.read_bytes()).hexdigest() if REAL_DB.exists() else None
)

os.environ["DATABASE_URL"] = f"sqlite:///{DB_PATH}"
os.environ["SECRET_KEY"] = "phase8-test-secret-key-" + "x" * 20
os.environ["APP_ENV"] = "development"
os.environ.pop("RENDER", None)
os.environ.pop("APP_USERNAME", None)
os.environ.pop("APP_PASSWORD", None)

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
import wsgi as wsgi_module  # noqa: E402
from app.services.analytics import build_reports_data, parse_report_filters  # noqa: E402
from app.utils.database import (  # noqa: E402
    _shift_month,
    db,
    get_database_backend_label,
    normalize_database_url,
)
from app.services.finance import budget_status  # noqa: E402
from app.models import Budget, Expense, RateLimit, User  # noqa: E402
from app.utils.security import clear_rate_limit, hash_reset_token  # noqa: E402
from sqlalchemy import create_engine, event, text  # noqa: E402
from sqlalchemy.exc import SQLAlchemyError  # noqa: E402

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


def register(full_name, email, password="Password123"):
    return client.post(
        "/register",
        data={
            "full_name": full_name,
            "email": email,
            "password": password,
            "confirm_password": password,
        },
        follow_redirects=True,
    )


def login(email, password="Password123", remember=False, next_url=None):
    data = {"email": email, "password": password}
    if remember:
        data["remember"] = "on"
    if next_url is not None:
        data["next"] = next_url
    return client.post("/login", data=data, follow_redirects=True)


def logout():
    return client.post("/logout", follow_redirects=True)


TEST_TODAY = date.today()
TEST_YEAR = TEST_TODAY.year
TEST_MONTH = TEST_TODAY.month
TEST_YM = f"{TEST_YEAR:04d}-{TEST_MONTH:02d}"


def post_expense(**overrides):
    data = {
        "title": "Test Expense",
        "amount": "19.99",
        "category": "Food",
        "date": f"{TEST_YM}-01",
        "description": "Automated test row",
    }
    data.update(overrides)
    return client.post("/expenses/add", data=data, follow_redirects=True)


def count_rows():
    with app.app_context():
        return Expense.query.count()


def csrf_token_from(html):
    match = re.search(r'name="csrf_token"\s+value="([^"]+)"', html)
    return match.group(1) if match else None


# ---------------------------------------------------------------------------
# App wiring, public pages, health check
# ---------------------------------------------------------------------------
check(isinstance(wsgi_module.app, app.__class__), "wsgi.py exposes the Flask app")
check(wsgi_module.application is wsgi_module.app, "wsgi.py exposes the `application` alias")

legacy_url = normalize_database_url("postgres://user:pass@ep-test.neon.tech/neondb")
check(legacy_url.startswith("postgresql://"), "legacy postgres:// URLs are converted for SQLAlchemy")
check("sslmode=require" in legacy_url, "Neon URLs get sslmode=require when missing")
check(
    "sslmode=disable" in normalize_database_url(
        "postgresql://user:pass@ep-test.neon.tech/neondb?sslmode=disable"
    ),
    "an explicit sslmode value is preserved",
)
check(
    get_database_backend_label("postgresql://localhost/expenses") == "PostgreSQL"
    and get_database_backend_label("postgresql://ep-demo.aws.neon.tech/finvora") == "PostgreSQL (Neon)",
    "PostgreSQL backend label is safe and descriptive",
)
pg_engine = create_engine(legacy_url)
check(
    pg_engine.dialect.dbapi.__name__ == "psycopg",
    "plain postgresql:// URLs use the installed psycopg driver",
)
pg_engine.dispose()
check(_shift_month(2026, 1, -1) == (2025, 12), "month arithmetic crosses year boundaries backwards")
check(_shift_month(2026, 12, 1) == (2027, 1), "month arithmetic crosses year boundaries forwards")

response = client.get("/healthz")
check(response.status_code == 200, "GET /healthz returns 200 without login")
health = response.get_json()
check(health["status"] == "ok", "health check reports status ok")
check(health["database"] == "SQLite (Local)", "health check reports a safe DB label")
check(health["connection"] == "healthy", "health check reports a healthy connection")
check("password" not in response.get_data(as_text=True).lower(), "health response leaks no credentials")
check(response.headers.get("Cache-Control") == "no-store", "health response is not cached")


class BrokenHealthSession:
    def execute(self, *_args, **_kwargs):
        raise SQLAlchemyError("simulated failure with sensitive details")

    def rollback(self):
        return None


class BrokenHealthDB:
    session = BrokenHealthSession()


original_db = core_module.db
try:
    core_module.db = BrokenHealthDB()
    response = client.get("/healthz")
    check(response.status_code == 503, "health check returns 503 when the database is unavailable")
    broken_health = response.get_json()
    check(broken_health["status"] == "error", "unhealthy health check reports error status")
    check("sensitive details" not in response.get_data(as_text=True), "unhealthy health check leaks no error details")
finally:
    core_module.db = original_db

for path in ["/login", "/register", "/forgot-password"]:
    response = client.get(path)
    check(response.status_code == 200, f"GET {path} is public and renders")
    check(response.headers.get("X-Content-Type-Options") == "nosniff", f"{path} sets nosniff header")
    check(response.headers.get("X-Frame-Options") == "SAMEORIGIN", f"{path} sets frame protection")
    check(response.headers.get("Referrer-Policy") == "strict-origin-when-cross-origin", f"{path} sets referrer policy")
    check("geolocation=()" in response.headers.get("Permissions-Policy", ""), f"{path} sets permissions policy")

protected_paths = [
    "/",
    "/dashboard",
    "/expenses",
    "/expenses/add",
    "/expenses/1/edit",
    "/reports",
    "/reports/export",
    "/budget",
    "/profile",
    "/settings",
    "/change-password",
]
for path in protected_paths:
    response = client.get(path)
    check(response.status_code == 302, f"unauthenticated GET {path} redirects to login")
    check("/login" in response.headers.get("Location", ""), f"unauthenticated GET {path} points to login")
    check(b"Total Expenses" not in response.data and b"Monthly Budget" not in response.data, f"unauthenticated GET {path} contains no financial data")

before = count_rows()
response = client.post(
    "/expenses/add",
    data={"title": "Unauthorized", "amount": "1.00", "category": "Food", "date": "2026-12-10"},
)
check(response.status_code == 302, "unauthenticated POST /expenses/add is rejected")
check(count_rows() == before, "unauthenticated POST does not create a row")

# ---------------------------------------------------------------------------
# Registration, validation, hashing, duplicate prevention
# ---------------------------------------------------------------------------
response = register("A", "bad-email", "Password123")
check(response.status_code == 400 and b"valid email" in response.data, "registration validates email")

response = register("Valid Name", "weak@example.com", "password")
check(response.status_code == 400 and b"letter and one number" in response.data, "registration enforces password composition")
response = register("Valid Name", "short@example.com", "Ab1")
check(response.status_code == 400 and b"at least 8 characters" in response.data, "registration enforces password length")

response = client.post(
    "/register",
    data={
        "full_name": "Valid Name",
        "email": "mismatch@example.com",
        "password": "Password123",
        "confirm_password": "Password124",
    },
)
check(response.status_code == 400 and b"do not match" in response.data, "registration validates password confirmation")

response = register("  Alice   Example ", "  Alice.Example@Example.COM ", "Password123")
check(response.status_code == 200 and b"Account created successfully" in response.data, "valid registration succeeds")
with app.app_context():
    alice = User.query.filter_by(email="alice.example@example.com").one()
    check(alice.full_name == "Alice Example", "full name is normalized")
    check(alice.email == "alice.example@example.com", "email is normalized to lowercase")
    check(alice.password_hash != "Password123", "password is never stored in plaintext")
    check("scrypt:" in alice.password_hash, "password uses Werkzeug scrypt hashing")
    check(alice.check_password("Password123"), "password hash verifies correctly")
    check(alice.currency == "INR", "new accounts default to INR")
    alice_id = alice.id

response = register("Duplicate Alice", "ALICE.EXAMPLE@example.com")
check(response.status_code == 400 and b"already exists" in response.data, "duplicate email is rejected case-insensitively")

response = client.get("/dashboard")
check(response.status_code == 302 and "/login" in response.headers.get("Location", ""), "registration does not auto-login")

# ---------------------------------------------------------------------------
# Login, rate limiting, safe redirects, logout
# ---------------------------------------------------------------------------
response = client.post("/login", data={"email": "alice.example@example.com", "password": "wrong"})
check(response.status_code == 401, "wrong password is rejected with 401")
check(b"Invalid email or password" in response.data, "invalid credential message is generic")
response = client.post("/login", data={"email": "missing@example.com", "password": "Password123"})
check(response.status_code == 401 and b"Invalid email or password" in response.data, "unknown email gets the same generic error")

response = client.post(
    "/login",
    data={"email": "alice.example@example.com", "password": "Password123", "remember": "on"},
)
check(response.status_code == 302, "valid login redirects")
set_cookie = response.headers.get("Set-Cookie", "")
check("remember_token=" in set_cookie, "remember me sets a remember cookie")

# Logout and check session cleared.
response = logout()
check(b"have been signed out" in response.data, "logout clears the session")
check(client.get("/dashboard").status_code == 302, "protected route is denied after logout")
response = client.get("/logout")
check(response.status_code == 405, "GET /logout is not allowed")

# Open redirect protection.
response = client.post(
    "/login",
    data={"email": "alice.example@example.com", "password": "Password123", "next": "https://evil.example/"},
)
check(response.status_code == 302 and "evil.example" not in response.headers["Location"] and response.headers["Location"].endswith(("/", "/dashboard")), "external next redirect is ignored")
logout()
response = client.post(
    "/login",
    data={"email": "alice.example@example.com", "password": "Password123", "next": "/expenses"},
)
check(response.status_code == 302 and response.headers["Location"].endswith("/expenses"), "safe local next redirect works")

with app.app_context():
    alice = db.session.get(User, alice_id)
    check(alice.last_login is not None, "successful login records last_login")
    check(alice.last_login_ip is not None, "successful login records last login IP")

# Rate limiting uses a dedicated account/email so later tests remain unlocked.
register("Lock Test", "lock@example.com")
logout()
for attempt in range(5):
    response = client.post("/login", data={"email": "lock@example.com", "password": "WrongPass1"})
    check(response.status_code == 401, f"failed login attempt {attempt + 1} returns 401")
response = client.post("/login", data={"email": "lock@example.com", "password": "Password123"})
check(response.status_code == 429, "sixth login attempt is rate limited")
check(response.headers.get("Retry-After") is not None, "rate-limited response includes Retry-After")
with app.app_context():
    clear_rate_limit("login", "127.0.0.1|lock@example.com")

login("alice.example@example.com")

# ---------------------------------------------------------------------------
# CSRF protection
# ---------------------------------------------------------------------------
app.config["WTF_CSRF_ENABLED"] = True
before = count_rows()
response = client.post(
    "/expenses/add",
    data={"title": "No Token", "amount": "1", "category": "Food", "date": "2026-12-10"},
)
check(response.status_code == 302, "POST without CSRF token is rejected with a redirect")
check(count_rows() == before, "rejected CSRF request does not create an expense")

form_html = client.get("/expenses/add").get_data(as_text=True)
token = csrf_token_from(form_html)
check(token is not None, "form provides a CSRF token for a valid submission")
response = client.post(
    "/expenses/add",
    data={
        "csrf_token": token,
        "title": "CSRF Approved Expense",
        "amount": "3.50",
        "category": "Food",
        "date": "2026-12-10",
        "description": "Created with a valid CSRF token",
    },
    follow_redirects=True,
)
check(response.status_code == 200 and b"CSRF Approved Expense" in response.data, "POST with valid CSRF token succeeds")
app.config["WTF_CSRF_ENABLED"] = False

# ---------------------------------------------------------------------------
# Create / read / update / delete (owner set from session)
# ---------------------------------------------------------------------------
before = count_rows()
response = post_expense(title="Phase8 Coffee", amount="12.75", category="Food")
check(response.status_code == 200, "POST /expenses/add succeeds")
check(b"Phase8 Coffee" in response.data, "created expense appears in the list")
check(count_rows() == before + 1, "created expense is persisted")

with app.app_context():
    created = Expense.query.filter_by(title="Phase8 Coffee").one()
    created_id = created.id
    check(created.amount == 12.75, "created expense stores the correct amount")
    check(created.category == "Food", "created expense stores the correct category")
    check(created.user_id == alice_id, "expense owner is derived from the authenticated user")

response = client.get(f"/expenses/{created_id}/edit")
check(response.status_code == 200 and b"Phase8 Coffee" in response.data, "GET edit form renders prefilled")
response = client.post(
    f"/expenses/{created_id}/edit",
    data={
        "title": "Phase8 Coffee Updated",
        "amount": "14.10",
        "category": "Bills",
        "date": "2026-12-09",
        "description": "Updated by the Phase 8 suite",
    },
    follow_redirects=True,
)
check(response.status_code == 200 and b"Phase8 Coffee Updated" in response.data, "POST edit succeeds")
with app.app_context():
    updated = db.session.get(Expense, created_id)
    check(updated.amount == 14.10 and updated.category == "Bills", "updated fields persisted")
    check(updated.user_id == alice_id, "edit cannot move an expense to another owner")

response = client.post(f"/expenses/{created_id}/delete", follow_redirects=True)
check(response.status_code == 200 and b"Deleted expense" in response.data, "POST delete succeeds")
with app.app_context():
    check(db.session.get(Expense, created_id) is None, "deleted expense is removed from the database")

response = client.get("/expenses/999999/edit", follow_redirects=True)
check(response.status_code == 200 and b"Expense not found" in response.data, "editing a missing expense is handled")
response = client.post("/expenses/999999/delete", follow_redirects=True)
check(response.status_code == 200 and b"not found or already deleted" in response.data, "deleting a missing expense is handled")

# ---------------------------------------------------------------------------
# Input validation
# ---------------------------------------------------------------------------
validation_cases = [
    ("missing title", {"title": ""}, b"Expense title is required"),
    ("long title", {"title": "x" * 121}, b"120 characters or fewer"),
    ("control char title", {"title": "bad\x01title"}, b"control characters"),
    ("missing amount", {"amount": ""}, b"Amount is required"),
    ("non-numeric amount", {"amount": "abc"}, b"valid numeric amount"),
    ("zero amount", {"amount": "0"}, b"greater than zero"),
    ("negative amount", {"amount": "-5"}, b"greater than zero"),
    ("infinite amount", {"amount": "1e309"}, b"greater than zero"),
    ("amount above maximum", {"amount": "1000000001"}, b"1,000,000,000 or less"),
    ("amount with too many digits", {"amount": "1" * 21}, b"Amount is too large"),
    ("more than two decimals", {"amount": "1.234"}, b"at most two decimal places"),
    ("missing category", {"category": ""}, b"select a category"),
    ("invalid category", {"category": "NotACategory"}, b"category is invalid"),
    ("missing date", {"date": ""}, b"Date is required"),
    ("invalid date", {"date": "2026-13-01"}, b"valid date"),
    ("long date", {"date": "2026-12-10T00:00:00"}, b"valid date"),
    ("long description", {"description": "d" * 301}, b"300 characters or fewer"),
    ("null in description", {"description": "bad\x00value"}, b"invalid character"),
]
for label, overrides, expected in validation_cases:
    before = count_rows()
    response = client.post(
        "/expenses/add",
        data={
            "title": "Validation Row",
            "amount": "10.00",
            "category": "Food",
            "date": "2026-12-10",
            "description": "",
            **overrides,
        },
    )
    check(response.status_code == 400, f"invalid input ({label}) returns 400")
    check(expected in response.data, f"invalid input ({label}) shows a helpful message")
    check(count_rows() == before, f"invalid input ({label}) does not create a row")

# ---------------------------------------------------------------------------
# Search, filters, escaping
# ---------------------------------------------------------------------------
post_expense(title="100% Juice", amount="4.00", category="Food")
post_expense(title="Plain Water", amount="1.00", category="Food")
post_expense(title="<script>alert(1)</script>", amount="2.00", category="Others")

response = client.get("/expenses?q=%25")
check(response.status_code == 200 and b"100% Juice" in response.data, "literal percent search finds the matching title")
check(b"Plain Water" not in response.data, "literal percent search does not match every row")

response = client.get("/expenses?q=<script>", follow_redirects=True)
check(response.status_code == 200, "search with HTML characters returns 200")
check(b"<script>alert(1)</script>" not in response.data, "expense titles are HTML-escaped")
check(b"&lt;script&gt;alert(1)&lt;/script&gt;" in response.data, "escaped title is rendered safely")

response = client.get("/expenses?category=NotACategory", follow_redirects=True)
check(response.status_code == 200 and b"Invalid category filter ignored" in response.data, "invalid category filter is ignored")
response = client.get("/expenses?date=not-a-date", follow_redirects=True)
check(response.status_code == 200 and b"Invalid date filter ignored" in response.data, "invalid date filter is ignored")
response = client.get("/expenses?q=" + "x" * 120, follow_redirects=True)
check(response.status_code == 200 and b"shortened to 100 characters" in response.data, "overlong search is shortened safely")

# ---------------------------------------------------------------------------
# Analytics, reports, CSV
# ---------------------------------------------------------------------------
post_expense(title="Report Food", amount="30.00", category="Food", date=f"{TEST_YM}-01")
post_expense(title="Report Travel", amount="70.00", category="Travel", date=f"{TEST_YM}-02")
post_expense(title="Old Report Food", amount="10.00", category="Food", date="2025-06-15")

response = client.get("/reports")
check(response.status_code == 200, "GET /reports renders")
check(b"Financial Summary" in response.data and b"Category Breakdown" in response.data, "reports page shows analytics sections")

with app.app_context():
    all_filters, _ = parse_report_filters({})
    all_data = build_reports_data(all_filters, alice_id)
    food_filters, _ = parse_report_filters({"category": "Food"})
    food_data = build_reports_data(food_filters, alice_id)
    current_month_filters, _ = parse_report_filters({"month": str(TEST_MONTH), "year": str(TEST_YEAR)})
    current_month_data = build_reports_data(current_month_filters, alice_id)
    expected_food = (
        db.session.query(db.func.coalesce(db.func.sum(Expense.amount), 0.0))
        .filter(Expense.category == "Food", Expense.user_id == alice_id)
        .scalar()
    )
    expected_all_count = Expense.query.filter_by(user_id=alice_id).count()

check(all_data["financial_summary"]["transaction_count"] == expected_all_count, "report transaction count matches the database")
check(
    all_data["monthly_analytics"]["active_months_count"] == len(all_data["monthly_analytics"]["rows"]),
    "active month count matches table rows",
)
check(
    abs(food_data["financial_summary"]["total_spending"] - round(float(expected_food), 2)) < 0.001,
    "category-filtered report total is correct",
)
check(all(item["category"] == "Food" for item in food_data["category_breakdown"]), "category filter limits breakdown")
check(
    all(row["key"].startswith(TEST_YM) for row in current_month_data["monthly_analytics"]["rows"]),
    "month/year filter limits monthly rows",
)
charts = all_data["chart_payload"]
check(
    len(charts["monthly"]["labels"]) == len(charts["monthly"]["totals"]) > 0
    and len(charts["category"]["labels"]) == len(charts["category"]["totals"]) > 0
    and len(charts["daily"]["labels"]) == len(charts["daily"]["totals"]) > 0,
    "chart payloads contain matching labels and totals",
)

for query, expected in [
    ("category=NotACategory", b"Invalid category filter ignored"),
    ("month=13", b"Month must be between 1 and 12"),
    ("year=not-a-year", b"Invalid year filter ignored"),
    ("start_date=bad", b"Invalid Start Date ignored"),
    ("end_date=bad", b"Invalid End Date ignored"),
    ("start_date=2026-12-31&end_date=2026-01-01", b"Start Date cannot be after End Date"),
]:
    response = client.get(f"/reports?{query}", follow_redirects=True)
    check(response.status_code == 200 and expected in response.data, f"report filter warning shown for {query}")

response = client.get("/reports/export")
check(response.status_code == 200 and "text/csv" in response.headers.get("Content-Type", ""), "CSV export returns text/csv")
check("attachment;" in response.headers.get("Content-Disposition", ""), "CSV export is sent as attachment")
rows = list(csv.reader(io.StringIO(response.get_data(as_text=True))))
check(rows[0] == ["date", "title", "category", "amount", "description"], "CSV header is correct")
check(any(row[1] == "Report Travel" for row in rows[1:]), "CSV export includes stored expenses")
response = client.get("/reports/export?category=Travel")
travel_rows = list(csv.reader(io.StringIO(response.get_data(as_text=True))))
check(all(row[2] == "Travel" for row in travel_rows[1:]), "CSV export respects category filters")

post_expense(title="=SUM(1,1)", amount="1.50", category="Others", date=f"{TEST_YM}-03")
response = client.get("/reports/export")
export_rows = list(csv.reader(io.StringIO(response.get_data(as_text=True))))
formula_row = next((row for row in export_rows if "SUM(1,1)" in row[1]), None)
check(formula_row is not None and formula_row[1].startswith("'="), "CSV export neutralizes formula injection")

# ---------------------------------------------------------------------------
# Budget calculations and routes
# ---------------------------------------------------------------------------
check(budget_status(Decimal("100"), Decimal("69.99"))["color"] == "green", "budget below 70% is green")
check(budget_status(Decimal("100"), Decimal("70"))["color"] == "yellow", "budget at 70% is yellow")
check(budget_status(Decimal("100"), Decimal("89.99"))["color"] == "yellow", "budget below 90% is yellow")
check(budget_status(Decimal("100"), Decimal("90"))["color"] == "orange", "budget at 90% is orange")
check(budget_status(Decimal("100"), Decimal("100"))["color"] == "orange", "budget at 100% is orange")
over = budget_status(Decimal("100"), Decimal("100.01"))
check(over["color"] == "red" and over["overspent"] and over["alert"], "budget above 100% is red with alert")
zero = budget_status(Decimal("0"), Decimal("50"))
check(zero["has_budget"] is False and zero["utilization"] is None, "zero budget is handled safely")
check(budget_status(Decimal("100.00"), Decimal("33.33"))["remaining"] == Decimal("66.67"), "remaining uses Decimal precision")

response = client.post(
    "/budget",
    data={"year": str(TEST_YEAR), "month": str(TEST_MONTH), "category": "", "amount": "500.00"},
    follow_redirects=True,
)
check(response.status_code == 200 and b"budget saved" in response.data, "overall budget can be saved")
response = client.post(
    "/budget",
    data={"year": str(TEST_YEAR), "month": str(TEST_MONTH), "category": "Food", "amount": "100.00"},
    follow_redirects=True,
)
check(response.status_code == 200 and b"Food budget saved" in response.data, "category budget can be saved")
response = client.post(
    "/budget",
    data={"year": str(TEST_YEAR), "month": str(TEST_MONTH), "category": "Food", "amount": "-1"},
    follow_redirects=True,
)
check(b"Amount cannot be negative" in response.data, "negative budget is rejected")
with app.app_context():
    check(Budget.query.filter_by(user_id=alice_id, year=TEST_YEAR, month=TEST_MONTH, category="").one().amount == Decimal("500.00"), "overall budget persisted")
    check(Budget.query.filter_by(user_id=alice_id, year=TEST_YEAR, month=TEST_MONTH, category="Food").one().amount == Decimal("100.00"), "category budget persisted")

response = client.get(f"/budget?year={TEST_YEAR}&month={TEST_MONTH}")
check(response.status_code == 200 and b"Monthly Budget History" in response.data, "budget page renders history")

# ---------------------------------------------------------------------------
# Dashboard and profile/security flows
# ---------------------------------------------------------------------------
response = client.get("/dashboard")
check(response.status_code == 200, "GET /dashboard renders authenticated dashboard")
for marker in [b"Total Expenses", b"Monthly Expenses", b"Today", b"Monthly Budget", b"Remaining Budget", b"Total Transactions", b"monthlyExpenseChart", b"categorySpendingChart", b"dailySpendingChart", b"budgetVsActualChart", b"mobile-bottom-nav", b"themeToggleBtn"]:
    check(marker in response.data, f"dashboard includes {marker.decode()}")

response = client.post(
    "/profile",
    data={"full_name": "Alice Updated", "currency": "USD", "theme": "dark"},
    follow_redirects=True,
)
check(response.status_code == 200 and b"Profile updated successfully" in response.data, "profile preferences update")
response = client.post("/profile/theme", json={"theme": "light"})
check(response.status_code == 200 and response.get_json()["theme"] == "light", "theme persists via JSON endpoint")
response = client.post("/profile", data={"full_name": "Alice Updated", "currency": "XYZ", "theme": "dark"})
check(response.status_code == 200 and b"supported currency" in response.data, "invalid currency is rejected")

# A second session for the same user is invalidated by password changes.
client2 = app.test_client()
client2.post("/login", data={"email": "alice.example@example.com", "password": "Password123"})
check(client2.get("/dashboard").status_code == 200, "second device session is active")
response = client.post(
    "/change-password",
    data={"current_password": "wrong", "new_password": "NewPassword456", "confirm_password": "NewPassword456"},
)
check(response.status_code == 400 and b"Current password is incorrect" in response.data, "change password verifies current password")
response = client.post(
    "/change-password",
    data={"current_password": "Password123", "new_password": "NewPassword456", "confirm_password": "NewPassword456"},
    follow_redirects=True,
)
check(response.status_code == 200 and b"Password changed successfully" in response.data, "change password succeeds")
check(client.get("/dashboard").status_code == 200, "current device stays signed in after password change")
check(client2.get("/dashboard").status_code == 302, "other device sessions are invalidated after password change")

response = client.post("/logout-all", follow_redirects=True)
check(response.status_code == 200 and b"all devices" in response.data, "logout all devices succeeds")
check(client.get("/dashboard").status_code == 302, "logout all invalidates current session")
login("alice.example@example.com", "NewPassword456")

# ---------------------------------------------------------------------------
# Password reset flow (test outbox, expiry, single use, no enumeration)
# ---------------------------------------------------------------------------
app.config["MAIL_BACKEND"] = "test"
app.config["MAIL_OUTBOX"] = []
logout()
response = client.post("/forgot-password", data={"email": "alice.example@example.com"})
check(response.status_code == 200 and b"Check your email" in response.data, "forgot password shows generic sent page")
check(len(app.config["MAIL_OUTBOX"]) == 1, "reset email is placed in test outbox")
email_body = app.config["MAIL_OUTBOX"][0]["body"]
match = re.search(r"https?://\S+/reset-password/(\S+)", email_body)
check(match is not None, "reset email contains a reset link")
reset_token = match.group(1)
check(reset_token.encode() not in response.data, "reset token is not shown in the browser response")
with app.app_context():
    raw_in_db = db.session.execute(
        text("SELECT COUNT(*) FROM password_reset_tokens WHERE token_hash = :token"),
        {"token": reset_token},
    ).scalar()
    check(raw_in_db == 0, "raw reset token is never stored in the database")

response = client.post("/forgot-password", data={"email": "nobody@example.com"})
check(response.status_code == 200 and b"Check your email" in response.data, "unknown reset email returns same generic page")
check(len(app.config["MAIL_OUTBOX"]) == 1, "no email sent for unknown account")

response = client.post(
    f"/reset-password/{reset_token}",
    data={"password": "short", "confirm_password": "short"},
)
check(response.status_code == 400 and b"at least 8 characters" in response.data, "weak reset password is rejected")
response = client.post(
    f"/reset-password/{reset_token}",
    data={"password": "ResetPass789", "confirm_password": "ResetPass789"},
    follow_redirects=True,
)
check(response.status_code == 200 and b"password has been reset" in response.data, "valid reset changes password")
response = client.get(f"/reset-password/{reset_token}")
check(response.status_code == 400 and b"invalid or expired" in response.data, "used reset token cannot be reused")

with app.app_context():
    alice = db.session.get(User, alice_id)
    from datetime import datetime, timezone
    entry = app_module.PasswordResetToken(
        user_id=alice.id,
        token_hash=hash_reset_token("expired-raw-token"),
        expires_at=datetime.now(timezone.utc).replace(tzinfo=None) - timedelta(minutes=1),
    )
    db.session.add(entry)
    db.session.commit()
response = client.get("/reset-password/expired-raw-token")
check(response.status_code == 400 and b"invalid or expired" in response.data, "expired reset token is rejected")

login("alice.example@example.com", "ResetPass789")

# ---------------------------------------------------------------------------
# Error pages, DB failure handling, query efficiency, indexes
# ---------------------------------------------------------------------------
response = client.get("/this-route-does-not-exist")
check(response.status_code == 404 and b"Page not found" in response.data, "unknown route returns friendly 404")
response = client.post("/reports")
check(response.status_code == 405 and b"Action not allowed" in response.data, "wrong HTTP method returns friendly 405")
response = client.post(
    "/expenses/add",
    data={"title": "x" * (2 * 1024 * 1024), "amount": "1", "category": "Food", "date": "2026-12-10"},
)
check(response.status_code == 413 and b"Request too large" in response.data, "oversized request returns friendly 413")

original_dashboard = core_module.build_dashboard_data
try:
    def broken_dashboard():
        raise SQLAlchemyError("simulated dashboard failure")

    core_module.build_dashboard_data = broken_dashboard
    response = client.get("/", follow_redirects=True)
    check(response.status_code == 200 and b"Unable to connect to the database" in response.data, "dashboard survives a database error")
finally:
    core_module.build_dashboard_data = original_dashboard

original_settings = app.view_functions["settings_page"]
original_log_disabled = app.logger.disabled
try:
    def broken_settings():
        raise RuntimeError("simulated server failure")

    app.view_functions["settings_page"] = broken_settings
    app.config["PROPAGATE_EXCEPTIONS"] = False
    app.logger.disabled = True
    response = client.get("/settings")
    check(response.status_code == 500 and b"Something went wrong" in response.data, "unexpected exception returns friendly 500")
finally:
    app.view_functions["settings_page"] = original_settings
    app.config["PROPAGATE_EXCEPTIONS"] = True
    app.logger.disabled = original_log_disabled

with app.app_context():
    query_counter = {"count": 0}

    def count_query(*_args, **_kwargs):
        query_counter["count"] += 1

    event.listen(db.engine, "before_cursor_execute", count_query)
    query_counter["count"] = 0
    client.get("/dashboard")
    dashboard_queries = query_counter["count"]
    query_counter["count"] = 0
    client.get("/reports")
    report_queries = query_counter["count"]
    event.remove(db.engine, "before_cursor_execute", count_query)

    index_names = {index.name for index in Expense.__table__.indexes}
    raw_indexes = {
        row[0]
        for row in db.session.execute(
            text("SELECT name FROM sqlite_master WHERE type = 'index'")
        ).all()
    }

check(dashboard_queries <= 12, f"dashboard uses a bounded number of queries ({dashboard_queries})")
check(report_queries <= 16, f"reports uses a bounded number of queries ({report_queries})")
check(
    {"ix_expenses_category", "ix_expenses_date", "ix_expenses_user_id", "ix_expenses_user_date", "ix_expenses_user_category"} <= index_names,
    "model declares user, date, and category indexes",
)
check(
    {"ix_expenses_category", "ix_expenses_date", "ix_expenses_user_id", "ix_expenses_user_date", "ix_expenses_user_category"} <= raw_indexes,
    "indexes exist in the database",
)

# ---------------------------------------------------------------------------
# Production guards (subprocesses with clean env; .env loading disabled)
# ---------------------------------------------------------------------------
def run_import(extra_env):
    env = os.environ.copy()
    for key in ("SECRET_KEY", "DATABASE_URL", "RENDER", "APP_ENV", "APP_USERNAME", "APP_PASSWORD"):
        env.pop(key, None)
    env.update(extra_env)
    env["PYTHONPATH"] = str(ROOT)
    env.setdefault("APP_ENV", extra_env.get("APP_ENV", "production"))
    import_script = (
        "import dotenv; dotenv.load_dotenv = lambda *a, **k: False; "
        "from app import create_app; app = type('M', (), {'app': create_app()})(); "
        "print('COOKIE_SECURE=' + str(app.app.config.get('SESSION_COOKIE_SECURE'))); "
        "print('NO_BASIC_AUTH=' + str(not hasattr(app, 'check_auth')))"
    )
    return subprocess.run(
        [sys.executable, "-c", import_script],
        cwd=str(ROOT),
        env=env,
        capture_output=True,
        text=True,
        timeout=60,
    )


strong_secret = "s" * 48
pg_url = "postgresql://user:pass@127.0.0.1:1/db"

result = run_import({"DATABASE_URL": pg_url})
check(result.returncode != 0, "production refuses to start without SECRET_KEY")
check("SECRET_KEY is required in production" in result.stderr, "missing SECRET_KEY error is explicit")

result = run_import({"SECRET_KEY": "short", "DATABASE_URL": pg_url})
check(result.returncode != 0, "production refuses a weak SECRET_KEY")
check("SECRET_KEY must be at least 32 characters" in result.stderr, "weak SECRET_KEY error is explicit")

result = run_import({"SECRET_KEY": strong_secret})
check(result.returncode != 0, "production refuses to start without DATABASE_URL")
check("DATABASE_URL is required in production" in result.stderr, "missing DATABASE_URL error is explicit")

result = run_import({"SECRET_KEY": strong_secret, "DATABASE_URL": f"sqlite:///{TMP / 'guard.db'}"})
check(result.returncode != 0, "production refuses a non-PostgreSQL DATABASE_URL")
check("must be a PostgreSQL connection string" in result.stderr, "non-PostgreSQL error is explicit")

result = run_import(
    {
        "SECRET_KEY": strong_secret,
        "DATABASE_URL": pg_url,
        "APP_USERNAME": "legacy-user",
        "APP_PASSWORD": "legacy-password",
    }
)
check(result.returncode == 0, "production starts with session auth config (legacy Basic Auth env no longer required)")
check("COOKIE_SECURE=True" in result.stdout, "production enables secure session cookies")
check("NO_BASIC_AUTH=True" in result.stdout, "production no longer exposes HTTP Basic Auth challenge")

result = run_import(
    {
        "APP_ENV": "development",
        "DATABASE_URL": f"sqlite:///{TMP / 'dev-ok.db'}",
    }
)
check(result.returncode == 0, "development can start without SECRET_KEY")
check("COOKIE_SECURE=False" in result.stdout, "development keeps cookies usable over local HTTP")

# ---------------------------------------------------------------------------
# Real database is untouched
# ---------------------------------------------------------------------------
real_db_hash_after = (
    hashlib.sha256(REAL_DB.read_bytes()).hexdigest() if REAL_DB.exists() else None
)
check(real_db_hash_before == real_db_hash_after, "real expenses.db is unchanged by the test suite")

print(f"\nAll {passed} Phase 8 checks passed.")
