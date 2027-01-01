"""Phase 8 multi-user isolation, budgets, auth-reset, and UI test suite.

Runs against an isolated temporary SQLite database migrated with Flask-Migrate.
Verifies two independent accounts (Alice and Bob) cannot view, edit, delete,
search, report, export, or budget each other's financial data.

Run from repository root with: python tests/phase8_multiuser_test.py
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
TMP = pathlib.Path(tempfile.mkdtemp(prefix="cloud-expense-multiuser-"))
atexit.register(shutil.rmtree, TMP, ignore_errors=True)
DB_PATH = TMP / "multiuser.db"
REAL_DB = ROOT / "expenses.db"
real_hash_before = hashlib.sha256(REAL_DB.read_bytes()).hexdigest() if REAL_DB.exists() else None

os.environ["DATABASE_URL"] = f"sqlite:///{DB_PATH}"
os.environ["SECRET_KEY"] = "multiuser-test-secret-key-" + "u" * 20
os.environ["APP_ENV"] = "development"
os.environ["DB_AUTO_CREATE"] = "false"
os.environ["MAIL_BACKEND"] = "test"
os.environ["APP_BASE_URL"] = "http://localhost"
os.environ.pop("RENDER", None)
os.environ.pop("APP_USERNAME", None)
os.environ.pop("APP_PASSWORD", None)

# Apply migrations in a clean subprocess before importing the app.
migration_env = os.environ.copy()
migration_env["PYTHONPATH"] = str(ROOT)
migration_result = subprocess.run(
    [sys.executable, "-m", "flask", "--app", "wsgi", "db", "upgrade", "head"],
    cwd=str(ROOT),
    env=migration_env,
    capture_output=True,
    text=True,
    timeout=90,
)
if migration_result.returncode != 0:
    print("FAIL - migration setup failed")
    print(migration_result.stdout)
    print(migration_result.stderr)
    raise SystemExit(1)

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
from app.services.analytics import build_reports_data, parse_report_filters  # noqa: E402
from app.utils.database import _shift_month, db  # noqa: E402
from app.services.finance import budget_status, format_money  # noqa: E402
from app.models import Budget, Expense, PasswordResetToken, User  # noqa: E402
from app.utils.security import hash_reset_token  # noqa: E402

app = app_module.app
app.config.update(TESTING=True)
app.config["WTF_CSRF_ENABLED"] = False
app.config["MAIL_BACKEND"] = "test"
app.config["MAIL_OUTBOX"] = []

passed = 0


def check(condition, message):
    global passed
    if not condition:
        print(f"FAIL - {message}")
        raise SystemExit(1)
    passed += 1
    print(f"PASS - {message}")


def register_and_login(name, email, password="Password123"):
    c = app.test_client()
    response = c.post(
        "/register",
        data={
            "full_name": name,
            "email": email,
            "password": password,
            "confirm_password": password,
        },
        follow_redirects=True,
    )
    check(response.status_code == 200 and b"Account created successfully" in response.data, f"register {name}")
    response = c.post(
        "/login",
        data={"email": email, "password": password},
        follow_redirects=True,
    )
    check(response.status_code == 200 and f"Welcome back, {name}".encode() in response.data, f"login {name}")
    return c


def add_expense(client, title, amount, category, expense_date, description="", **extra):
    data = {
        "title": title,
        "amount": str(amount),
        "category": category,
        "date": expense_date.isoformat(),
        "description": description,
    }
    data.update(extra)
    return client.post("/expenses/add", data=data, follow_redirects=True)


def csrf_token_from(html):
    match = re.search(r'name="csrf_token"\s+value="([^"]+)"', html)
    return match.group(1) if match else None


today = date.today()
prev_year, prev_month = _shift_month(today.year, today.month, -1)
prev_date = date(prev_year, prev_month, 15)

# ---------------------------------------------------------------------------
# Two isolated accounts
# ---------------------------------------------------------------------------
alice_client = register_and_login("Alice Owner", "alice.owner@example.com")
bob_client = register_and_login("Bob Other", "bob.other@example.com")

with app.app_context():
    alice = User.query.filter_by(email="alice.owner@example.com").one()
    bob = User.query.filter_by(email="bob.other@example.com").one()
    alice_id, bob_id = alice.id, bob.id
    check(alice_id != bob_id, "two distinct users exist")
    check(alice.password_hash != bob.password_hash, "equal passwords produce different salted hashes")
    check("scrypt:" in alice.password_hash and "scrypt:" in bob.password_hash, "both hashes use scrypt")

# Alice's records
add_expense(alice_client, "Alice Coffee", "125.50", "Food", today, "Alice only breakfast")
add_expense(alice_client, "Alice Taxi", "80.25", "Travel", today, "Alice only commute")
add_expense(alice_client, "Alice Old Rent", "300.00", "Bills", prev_date, "Alice previous month")
# Bob's records, including a spoofed user_id that must be ignored.
add_expense(bob_client, "Bob Secret Lunch", "999.99", "Food", today, "Bob private lunch", user_id=str(alice_id))
add_expense(bob_client, "Bob Secret Flight", "450.50", "Travel", today, "Bob private flight")
add_expense(bob_client, "Bob Old Grocery", "100.00", "Food", prev_date, "Bob previous month")

with app.app_context():
    alice_expenses = Expense.query.filter_by(user_id=alice_id).all()
    bob_expenses = Expense.query.filter_by(user_id=bob_id).all()
    check(len(alice_expenses) == 3, "Alice owns her 3 expenses")
    check(len(bob_expenses) == 3, "Bob owns his 3 expenses")
    check(all(row.user_id == alice_id for row in alice_expenses), "Alice expenses are isolated to Alice")
    check(all(row.user_id == bob_id for row in bob_expenses), "Bob expenses are isolated to Bob and spoofed user_id was ignored")
    alice_ids = {row.id for row in alice_expenses}
    bob_ids = {row.id for row in bob_expenses}
    bob_lunch = Expense.query.filter_by(user_id=bob_id, title="Bob Secret Lunch").one()
    bob_lunch_id = bob_lunch.id

# ---------------------------------------------------------------------------
# Dashboard accuracy and isolation
# ---------------------------------------------------------------------------
alice_total = format_money(Decimal("505.75"), "INR")
alice_month = format_money(Decimal("205.75"), "INR")
bob_total = format_money(Decimal("1550.49"), "INR")
bob_month = format_money(Decimal("1450.49"), "INR")
check(alice_total == "₹505.75" and bob_total == "₹1,550.49", "expected INR formatting values")

response = alice_client.get("/dashboard")
html = response.get_data(as_text=True)
check(response.status_code == 200, "Alice dashboard renders")
check(alice_total in html and alice_month in html, "Alice dashboard shows her own totals")
check(bob_total not in html and bob_month not in html, "Alice dashboard does not show Bob's totals")
check("Bob Secret Lunch" not in html and "Bob Secret Flight" not in html, "Alice dashboard does not show Bob's transactions")
check("₹300.00" in html, "Alice dashboard includes her previous-month transaction in total/recent")

response = bob_client.get("/dashboard")
html = response.get_data(as_text=True)
check(bob_total in html and bob_month in html, "Bob dashboard shows his own totals")
check(alice_total not in html and alice_month not in html, "Bob dashboard does not show Alice's totals")
check("Alice Coffee" not in html and "Alice Taxi" not in html, "Bob dashboard does not show Alice's transactions")

# ---------------------------------------------------------------------------
# Expense list, search, filters, and direct-access isolation
# ---------------------------------------------------------------------------
response = alice_client.get("/expenses")
html = response.get_data(as_text=True)
check("Alice Coffee" in html and "Alice Taxi" in html, "Alice list shows her expenses")
check("Bob Secret Lunch" not in html and "Bob Secret Flight" not in html, "Alice list hides Bob's expenses")
check(bob_total not in html and "1,550.49" not in html, "Alice list total excludes Bob's spending")

response = alice_client.get("/expenses?q=Bob")
html = response.get_data(as_text=True)
check(b"Bob Secret" not in response.data, "Alice search cannot find Bob's expenses")
check(b"No expenses match" in response.data or b"No expenses recorded" in response.data, "Alice search shows an empty state")

response = alice_client.get("/expenses?q=Bob&user_id=" + str(bob_id))
check(b"Bob Secret" not in response.data, "Alice cannot bypass ownership with a user_id query parameter")

response = alice_client.get(f"/expenses?category=Travel")
html = response.get_data(as_text=True)
check("Alice Taxi" in html and "Bob Secret Flight" not in html, "Alice category filter stays scoped to her data")

response = alice_client.get(f"/expenses?date={today.isoformat()}")
html = response.get_data(as_text=True)
check("Alice Coffee" in html and "Bob Secret Lunch" not in html, "Alice date filter stays scoped to her data")

# Bob cannot open, edit, or delete Alice's row.
with app.app_context():
    alice_coffee = Expense.query.filter_by(user_id=alice_id, title="Alice Coffee").one()
    alice_coffee_id = alice_coffee.id

response = bob_client.get(f"/expenses/{alice_coffee_id}/edit", follow_redirects=True)
check(response.status_code == 200 and b"Expense not found" in response.data, "Bob cannot view Alice's edit form")
check(b"Alice Coffee" not in response.data, "Bob's denied edit response leaks no Alice data")
response = bob_client.post(
    f"/expenses/{alice_coffee_id}/edit",
    data={
        "title": "Hacked",
        "amount": "1.00",
        "category": "Others",
        "date": today.isoformat(),
        "description": "hack",
    },
    follow_redirects=True,
)
check(response.status_code == 200 and b"Expense not found" in response.data, "Bob cannot post an edit to Alice's expense")
with app.app_context():
    unchanged = db.session.get(Expense, alice_coffee_id)
    check(unchanged.title == "Alice Coffee" and unchanged.amount == 125.50 and unchanged.user_id == alice_id, "Alice's expense is unchanged after Bob edit attempt")

response = bob_client.post(f"/expenses/{alice_coffee_id}/delete", follow_redirects=True)
check(response.status_code == 200 and b"not found or already deleted" in response.data, "Bob cannot delete Alice's expense")
with app.app_context():
    check(db.session.get(Expense, alice_coffee_id) is not None, "Alice's expense still exists after Bob delete attempt")

# Alice cannot edit/delete Bob's row.
response = alice_client.get(f"/expenses/{bob_lunch_id}/edit", follow_redirects=True)
check(b"Expense not found" in response.data, "Alice cannot view Bob's edit form")
response = alice_client.post(f"/expenses/{bob_lunch_id}/delete", follow_redirects=True)
check(b"not found or already deleted" in response.data, "Alice cannot delete Bob's expense")
with app.app_context():
    bob_lunch_after = db.session.get(Expense, bob_lunch_id)
    check(bob_lunch_after is not None and bob_lunch_after.title == "Bob Secret Lunch", "Bob's expense is intact after Alice delete attempt")
    check(bob_lunch_after.user_id == bob_id, "Bob's expense still belongs to Bob")

# ---------------------------------------------------------------------------
# Reports, analytics, and CSV isolation
# ---------------------------------------------------------------------------
response = alice_client.get("/reports")
html = response.get_data(as_text=True)
check(response.status_code == 200, "Alice reports render")
check(alice_total in html, "Alice report total matches her records")
check(bob_total not in html and "Bob Secret" not in html, "Alice report excludes Bob's data")

response = alice_client.get("/reports/export?user_id=" + str(bob_id))
check(response.status_code == 200 and "text/csv" in response.headers.get("Content-Type", ""), "Alice CSV export works with spoofed user_id query")
alice_csv_rows = list(csv.reader(io.StringIO(response.get_data(as_text=True))))
check(len(alice_csv_rows) == 4, "Alice CSV contains header plus her 3 expenses")
alice_csv_titles = {row[1] for row in alice_csv_rows[1:]}
check(alice_csv_titles == {"Alice Coffee", "Alice Taxi", "Alice Old Rent"}, "Alice CSV includes only her expenses")
check(not any("Bob" in title for title in alice_csv_titles), "Alice CSV contains no Bob records")

response = bob_client.get("/reports/export")
bob_csv_rows = list(csv.reader(io.StringIO(response.get_data(as_text=True))))
check(len(bob_csv_rows) == 4, "Bob CSV contains header plus his 3 expenses")
check({row[1] for row in bob_csv_rows[1:]} == {"Bob Secret Lunch", "Bob Secret Flight", "Bob Old Grocery"}, "Bob CSV includes only his expenses")

with app.app_context():
    all_filters, _ = parse_report_filters({})
    alice_data = build_reports_data(all_filters, alice_id)
    bob_data = build_reports_data(all_filters, bob_id)
    check(alice_data["financial_summary"]["transaction_count"] == 3, "analytics scoped count for Alice")
    check(bob_data["financial_summary"]["transaction_count"] == 3, "analytics scoped count for Bob")
    check(alice_data["financial_summary"]["total_spending"] == 505.75, "analytics total for Alice is exact")
    check(bob_data["financial_summary"]["total_spending"] == 1550.49, "analytics total for Bob is exact")
    alice_categories = {item["category"] for item in alice_data["category_breakdown"]}
    bob_categories = {item["category"] for item in bob_data["category_breakdown"]}
    check("Bills" in alice_categories and "Food" in alice_categories and "Travel" in alice_categories, "Alice categories are hers")
    check(bob_categories == {"Food", "Travel"}, "Bob category breakdown excludes Alice's Bills expense")

# ---------------------------------------------------------------------------
# Budget isolation, utilization bands, alerts, and zero handling
# ---------------------------------------------------------------------------
response = alice_client.post(
    "/budget",
    data={"year": str(today.year), "month": str(today.month), "category": "", "amount": "500.00"},
    follow_redirects=True,
)
check(response.status_code == 200 and b"budget saved" in response.data, "Alice saves overall budget")
response = alice_client.post(
    "/budget",
    data={"year": str(today.year), "month": str(today.month), "category": "Food", "amount": "100.00"},
    follow_redirects=True,
)
check(response.status_code == 200 and b"Food budget saved" in response.data, "Alice saves Food budget")
response = bob_client.post(
    "/budget",
    data={"year": str(today.year), "month": str(today.month), "category": "", "amount": "2000.00"},
    follow_redirects=True,
)
check(response.status_code == 200 and b"budget saved" in response.data, "Bob saves overall budget")
response = bob_client.post(
    "/budget",
    data={"year": str(today.year), "month": str(today.month), "category": "Food", "amount": "1500.00"},
    follow_redirects=True,
)
check(response.status_code == 200 and b"Food budget saved" in response.data, "Bob saves Food budget")
response = bob_client.post(
    "/budget",
    data={"year": str(today.year), "month": str(today.month), "category": "Food", "user_id": str(alice_id), "amount": "1500.00"},
    follow_redirects=True,
)
check(response.status_code == 200, "budget POST with spoofed user_id is processed safely")

with app.app_context():
    check(Budget.query.filter_by(user_id=alice_id).count() == 2, "Alice owns exactly her 2 budget rows")
    check(Budget.query.filter_by(user_id=bob_id).count() == 2, "Bob owns exactly his 2 budget rows")
    check(Budget.query.filter_by(user_id=alice_id, category="").one().amount == Decimal("500.00"), "Alice overall budget unchanged by Bob")
    check(Budget.query.filter_by(user_id=bob_id, category="").one().amount == Decimal("2000.00"), "Bob overall budget persisted")

response = alice_client.get("/budget")
html = response.get_data(as_text=True)
check("₹500.00" in html and 'value="100.00"' in html, "Alice budget page shows her budgets")
check('value="2000.00"' not in html and 'value="1500.00"' not in html, "Alice budget page hides Bob's budgets")
check("₹205.75" in html, "Alice budget page shows only her monthly spending")
check("Over budget" in html or "Over by ₹25.50" in html, "Alice Food budget overspending alert appears")
check("budget-band-red" in html, "Alice overspent Food budget uses red band")

response = bob_client.get("/budget")
html = response.get_data(as_text=True)
check("₹2,000.00" in html and 'value="1500.00"' in html, "Bob budget page shows his budgets")
check('value="500.00"' not in html and 'value="100.00"' not in html, "Bob budget page hides Alice's budgets")
check("₹1,450.49" in html, "Bob budget page shows only his monthly spending")
check("budget-band-yellow" in html, "Bob 72.52% overall utilization uses yellow band")
check("budget-band-green" in html, "Bob 66.67% Food utilization uses green band")

# Direct Decimal band and zero-budget checks.
check(budget_status(Decimal("0"), Decimal("0"))["utilization"] is None, "zero spending with zero budget is safe")
check(budget_status(None, Decimal("12.34"))["has_budget"] is False, "unset budget is handled safely")
check(budget_status(Decimal("1000"), Decimal("699.99"))["color"] == "green", "69.999% is green")
check(budget_status(Decimal("1000"), Decimal("700"))["color"] == "yellow", "70% is yellow")
check(budget_status(Decimal("1000"), Decimal("899.99"))["color"] == "yellow", "89.999% is yellow")
check(budget_status(Decimal("1000"), Decimal("900"))["color"] == "orange", "90% is orange")
check(budget_status(Decimal("1000"), Decimal("1000"))["color"] == "orange", "100% is orange")
check(budget_status(Decimal("1000"), Decimal("1000.01"))["color"] == "red", "over 100% is red")
check(budget_status(Decimal("0.30"), Decimal("0.10"))["remaining"] == Decimal("0.20"), "Decimal arithmetic avoids float drift")

# ---------------------------------------------------------------------------
# Profile/settings isolation
# ---------------------------------------------------------------------------
response = alice_client.post(
    "/profile",
    data={"full_name": "Alice Renamed", "currency": "USD", "theme": "dark"},
    follow_redirects=True,
)
check(response.status_code == 200 and b"Profile updated successfully" in response.data, "Alice updates profile")
html = alice_client.get("/settings").get_data(as_text=True)
check("Alice Renamed" in html and "alice.owner@example.com" in html and "Bob Other" not in html, "Alice settings show only her account")
html = bob_client.get("/settings").get_data(as_text=True)
check("Bob Other" in html and "bob.other@example.com" in html and "Alice Renamed" not in html, "Bob settings show only his account")
with app.app_context():
    check(db.session.get(User, bob_id).currency == "INR", "Alice preference change does not alter Bob")

# ---------------------------------------------------------------------------
# Session expiry config, remember me, CSRF for state-changing routes
# ---------------------------------------------------------------------------
check(app.config["PERMANENT_SESSION_LIFETIME"] == timedelta(hours=12), "session lifetime is configured (12 hours)")
check(app.config["REMEMBER_COOKIE_DURATION"] == timedelta(days=14), "remember-me lifetime is configured (14 days)")
check(app.config["SESSION_COOKIE_HTTPONLY"] and app.config["REMEMBER_COOKIE_HTTPONLY"], "session cookies are HttpOnly")
check(app.config["SESSION_COOKIE_SAMESITE"] == "Lax", "session cookies use SameSite=Lax")
check(app.config["MAX_CONTENT_LENGTH"] == 1024 * 1024, "request body size limit is configured")

fresh = app.test_client()
response = fresh.post(
    "/login",
    data={"email": "bob.other@example.com", "password": "Password123", "remember": "on"},
)
check(response.status_code == 302, "login with remember me succeeds")
set_cookie = response.headers.get("Set-Cookie", "")
check("Expires=" in set_cookie or "Max-Age=" in set_cookie, "permanent session cookie has an expiry")
check("remember_token=" in set_cookie, "remember token cookie is issued")

# CSRF enforcement on budget POST: no token must not change budgets.
app.config["WTF_CSRF_ENABLED"] = True
response = alice_client.post(
    "/budget",
    data={"year": str(today.year), "month": str(today.month), "category": "", "amount": "9999.00"},
)
check(response.status_code == 302, "budget POST without CSRF token is rejected")
with app.app_context():
    check(Budget.query.filter_by(user_id=alice_id, category="").one().amount == Decimal("500.00"), "rejected CSRF budget POST did not modify data")
page = alice_client.get("/budget").get_data(as_text=True)
token = csrf_token_from(page)
response = alice_client.post(
    "/budget",
    data={
        "csrf_token": token,
        "year": str(today.year),
        "month": str(today.month),
        "category": "",
        "amount": "500.00",
    },
    follow_redirects=True,
)
check(response.status_code == 200 and b"budget saved" in response.data, "budget POST with valid CSRF token succeeds")
app.config["WTF_CSRF_ENABLED"] = False

# ---------------------------------------------------------------------------
# Password reset invalidates only the target user's sessions
# ---------------------------------------------------------------------------
other_alice = app.test_client()
other_alice.post("/login", data={"email": "alice.owner@example.com", "password": "Password123"})
check(other_alice.get("/dashboard").status_code == 200, "Alice second session active before reset")
check(bob_client.get("/dashboard").status_code == 200, "Bob session active before Alice reset")

app.config["MAIL_OUTBOX"] = []
anon = app.test_client()
response = anon.post("/forgot-password", data={"email": "alice.owner@example.com"})
check(response.status_code == 200 and len(app.config["MAIL_OUTBOX"]) == 1, "Alice reset email sent")
body = app.config["MAIL_OUTBOX"][0]["body"]
match = re.search(r"https?://\S+/reset-password/(\S+)", body)
check(match is not None, "reset link present in email body")
reset_token = match.group(1)
with app.app_context():
    stored = PasswordResetToken.query.filter_by(token_hash=hash_reset_token(reset_token)).one()
    check(stored.user_id == alice_id, "reset token belongs to Alice")
    check(stored.used_at is None and stored.expires_at > stored.created_at, "reset token is unused and has future expiry")
check(reset_token.encode() not in response.data, "reset page response does not expose token")
response = anon.post(
    f"/reset-password/{reset_token}",
    data={"password": "AliceNewPass456", "confirm_password": "AliceNewPass456"},
    follow_redirects=True,
)
check(response.status_code == 200 and b"password has been reset" in response.data, "Alice resets password")
check(alice_client.get("/dashboard").status_code == 302, "Alice original session invalidated after reset")
check(other_alice.get("/dashboard").status_code == 302, "Alice second session invalidated after reset")
check(bob_client.get("/dashboard").status_code == 200, "Bob session is unaffected by Alice password reset")
with app.app_context():
    stored = PasswordResetToken.query.filter_by(token_hash=hash_reset_token(reset_token)).one()
    check(stored.used_at is not None, "reset token marked used")
    check(db.session.get(User, bob_id).session_version == 1, "Bob session_version unchanged by Alice reset")
response = anon.post("/login", data={"email": "alice.owner@example.com", "password": "Password123"})
check(response.status_code == 401, "Alice old password no longer works")
response = anon.post("/login", data={"email": "alice.owner@example.com", "password": "AliceNewPass456"})
check(response.status_code == 302, "Alice new password works")

# Logout all devices for Bob does not affect Alice's new session.
new_alice = app.test_client()
new_alice.post("/login", data={"email": "alice.owner@example.com", "password": "AliceNewPass456"})
check(new_alice.get("/dashboard").status_code == 200, "Alice new session active")
response = bob_client.post("/logout-all", follow_redirects=True)
check(response.status_code == 200 and b"all devices" in response.data, "Bob logs out from all devices")
check(bob_client.get("/dashboard").status_code == 302, "Bob is signed out")
check(new_alice.get("/dashboard").status_code == 200, "Alice remains signed in after Bob logout-all")

# ---------------------------------------------------------------------------
# UI/UX required markup and assets
# ---------------------------------------------------------------------------
anon = app.test_client()
register_html = anon.get("/register").get_data(as_text=True)
check('data-toggle-password="password"' in register_html, "register page has show/hide password control")
check("password-strength" in register_html and "strength-bars" in register_html, "register page has password strength indicator")
check('name="confirm_password"' in register_html, "register page has confirm password field")
check("Full Name" in register_html and "Email Address" in register_html, "register page has required fields")
login_html = anon.get("/login").get_data(as_text=True)
check('name="remember"' in login_html, "login page has remember me")
check('href="/forgot-password"' in login_html, "login page links to forgot password")
dashboard_html = new_alice.get("/dashboard").get_data(as_text=True)
check('id="pageLoadingBar"' in dashboard_html, "loading indicator markup exists")
check('id="deleteExpenseModal"' in dashboard_html, "delete confirmation modal exists")
base_source = (ROOT / "app/templates/base.html").read_text()
check("flash-stack" in base_source and "toast-alert" in base_source, "toast/flash notification region exists")
check('data-bs-theme="dark"' in (ROOT / "app/static/css/style.css").read_text(), "dark theme styles exist")
check("mobile-bottom-nav" in (ROOT / "app/static/css/style.css").read_text(), "mobile bottom navigation styles exist")
check("chart.js" in dashboard_html.lower() or "chart.umd" in dashboard_html.lower(), "Chart.js is loaded on dashboard")
check("No expenses recorded yet" in dashboard_html or "Recent Transactions" in dashboard_html, "empty/recent transaction state exists")
settings_html = new_alice.get("/settings").get_data(as_text=True)
check("Change Password" in settings_html and "Sign Out of All Devices" in settings_html, "settings page exposes password and logout-all controls")

# ---------------------------------------------------------------------------
# Real database untouched
# ---------------------------------------------------------------------------
real_hash_after = hashlib.sha256(REAL_DB.read_bytes()).hexdigest() if REAL_DB.exists() else None
check(real_hash_before == real_hash_after, "real expenses.db is unchanged by multiuser tests")

print(f"\nAll {passed} Phase 8 multi-user checks passed.")
