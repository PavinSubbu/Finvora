"""Phase 8 PostgreSQL integration suite on isolated Neon test schemas.

Creates temporary schemas, runs Flask-Migrate and manage_owner.py against them,
verifies session auth, CRUD, isolation, analytics, budgets, CSV, health checks,
legacy owner backfill, and rollback on PostgreSQL, then drops both schemas and
confirms the real public.expenses data is untouched.

Run from repository root with: python tests/phase6_postgres_test.py
Requires a working PostgreSQL DATABASE_URL (loaded from .env or environment).
"""

import csv
import io
import os
import pathlib
import re
import subprocess
import sys
from datetime import datetime
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

from dotenv import load_dotenv
from sqlalchemy import create_engine, text
from sqlalchemy.exc import SQLAlchemyError

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

load_dotenv(ROOT / ".env")

from app.utils.database import normalize_database_url  # noqa: E402

RAW_URL = os.environ.get("DATABASE_URL", "").strip()
if not RAW_URL:
    print("FAIL - DATABASE_URL is not configured")
    raise SystemExit(1)

BASE_URL = normalize_database_url(RAW_URL)
if not BASE_URL.startswith(("postgresql://", "postgresql+")):
    print("FAIL - DATABASE_URL does not point to PostgreSQL")
    raise SystemExit(1)


def build_schema_url(base_url, schema):
    parts = urlsplit(base_url)
    query = [
        (key, value)
        for key, value in parse_qsl(parts.query, keep_blank_values=True)
        if key != "options"
    ]
    query.append(("options", f"-csearch_path={schema}"))
    return urlunsplit(
        (parts.scheme, parts.netloc, parts.path, urlencode(query), parts.fragment)
    )


STAMP = f"{datetime.now().strftime('%Y%m%d_%H%M%S')}_{os.getpid()}"
SCHEMA = f"phase8_test_{STAMP}"
LEGACY_SCHEMA = f"phase8_legacy_{STAMP}"

base_engine = create_engine(
    BASE_URL,
    pool_pre_ping=True,
    connect_args={"connect_timeout": 10},
)

with base_engine.connect() as conn:
    public_before = conn.execute(
        text("SELECT COUNT(*), COALESCE(SUM(amount), 0) FROM public.expenses")
    ).one()

with base_engine.begin() as conn:
    conn.execute(text(f'CREATE SCHEMA "{SCHEMA}"'))
    conn.execute(text(f'CREATE SCHEMA "{LEGACY_SCHEMA}"'))

passed = 0


def check(condition, message):
    global passed
    if not condition:
        print(f"FAIL - {message}")
        raise SystemExit(1)
    passed += 1
    print(f"PASS - {message}")


def clean_env(db_url, extra=None):
    env = os.environ.copy()
    for key in ("RENDER", "APP_ENV", "SECRET_KEY", "DATABASE_URL", "DB_AUTO_CREATE",
                "OWNER_EMAIL", "OWNER_FULL_NAME", "OWNER_PASSWORD", "APP_USERNAME", "APP_PASSWORD"):
        env.pop(key, None)
    env.update(
        {
            "APP_ENV": "development",
            "SECRET_KEY": "postgres-test-secret-key-" + "p" * 20,
            "DATABASE_URL": db_url,
            "DB_AUTO_CREATE": "false",
            "PYTHONPATH": str(ROOT),
        }
    )
    if extra:
        env.update(extra)
    return env


def run_flask(db_url, *args):
    return subprocess.run(
        [sys.executable, "-m", "flask", "--app", "wsgi", *args],
        cwd=str(ROOT),
        env=clean_env(db_url),
        capture_output=True,
        text=True,
        timeout=120,
    )


def run_owner(db_url, *args, extra_env=None):
    return subprocess.run(
        [sys.executable, "scripts/manage_owner.py", *args],
        cwd=str(ROOT),
        env=clean_env(db_url, extra_env),
        capture_output=True,
        text=True,
        timeout=120,
    )


def csrf_token_from(html):
    match = re.search(r'name="csrf_token"\s+value="([^"]+)"', html)
    return match.group(1) if match else None


app = None
db = None
try:
    # -----------------------------------------------------------------------
    # Fresh migrated schema: app auth, CRUD, isolation, analytics, budgets
    # -----------------------------------------------------------------------
    fresh_url = build_schema_url(BASE_URL, SCHEMA)
    result = run_flask(fresh_url, "db", "upgrade", "head")
    check(result.returncode == 0, "fresh PostgreSQL schema migrates to head")
    check("0002_enforce_expense_owner" in (result.stdout + result.stderr), "PostgreSQL migration ran revision 0002")

    os.environ["DATABASE_URL"] = fresh_url
    os.environ["APP_ENV"] = "development"
    os.environ["DB_AUTO_CREATE"] = "false"
    os.environ["SECRET_KEY"] = "postgres-test-secret-key-" + "p" * 20
    os.environ["MAIL_BACKEND"] = "test"
    os.environ.pop("RENDER", None)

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
    from app.utils.database import db as app_db  # noqa: E402
    from app.models import Budget, Expense, User  # noqa: E402
    from app.utils.security import hash_reset_token  # noqa: E402

    app = app_module.app
    db = app_db
    app.config.update(TESTING=True)
    app.config["WTF_CSRF_ENABLED"] = False
    app.config["MAIL_BACKEND"] = "test"
    app.config["MAIL_OUTBOX"] = []
    client = app.test_client()

    with app.app_context():
        active_schema = db.session.execute(text("SELECT current_schema()")).scalar()
        expense_schema = db.session.execute(
            text(
                "SELECT table_schema FROM information_schema.tables "
                "WHERE table_name = 'expenses' AND table_schema = :schema"
            ),
            {"schema": SCHEMA},
        ).scalar()
        public_table_exists = db.session.execute(
            text("SELECT to_regclass('public.expenses')")
        ).scalar()
        user_id_nullable = db.session.execute(
            text(
                "SELECT is_nullable FROM information_schema.columns "
                "WHERE table_schema = :schema AND table_name = 'expenses' AND column_name = 'user_id'"
            ),
            {"schema": SCHEMA},
        ).scalar()

    check(app.config["DB_INIT_ERROR"] is False, "PostgreSQL startup connectivity check succeeded")
    check(active_schema == SCHEMA, "app connects to the isolated test schema")
    check(expense_schema == SCHEMA, "expenses table exists inside the test schema")
    check(public_table_exists is not None, "public.expenses remains present")
    check(user_id_nullable == "NO", "PostgreSQL expenses.user_id is NOT NULL after migrations")

    expected_db_label = (
        "PostgreSQL (Neon)"
        if "neon.tech" in (urlsplit(BASE_URL).hostname or "").lower()
        else "PostgreSQL"
    )
    response = client.get("/healthz")
    check(
        response.status_code == 200
        and response.get_json()
        == {
            "status": "ok",
            "database": expected_db_label,
            "connection": "healthy",
        },
        "health check returns expected PostgreSQL payload",
    )
    check("password" not in response.get_data(as_text=True).lower(), "health response leaks no credentials")

    check(client.get("/dashboard").status_code == 302, "PostgreSQL dashboard requires login")

    # Register and login Alice and Bob.
    alice = app.test_client()
    response = alice.post(
        "/register",
        data={
            "full_name": "PG Alice",
            "email": "pg.alice@example.com",
            "password": "Password123",
            "confirm_password": "Password123",
        },
        follow_redirects=True,
    )
    check(response.status_code == 200 and b"Account created successfully" in response.data, "register Alice on PostgreSQL")
    response = alice.post("/login", data={"email": "pg.alice@example.com", "password": "Password123"}, follow_redirects=True)
    check(response.status_code == 200 and b"Welcome back" in response.data, "login Alice on PostgreSQL")

    bob = app.test_client()
    bob.post(
        "/register",
        data={
            "full_name": "PG Bob",
            "email": "pg.bob@example.com",
            "password": "Password123",
            "confirm_password": "Password123",
        },
    )
    bob.post("/login", data={"email": "pg.bob@example.com", "password": "Password123"})

    with app.app_context():
        alice_user = User.query.filter_by(email="pg.alice@example.com").one()
        bob_user = User.query.filter_by(email="pg.bob@example.com").one()
        alice_id, bob_id = alice_user.id, bob_user.id

    for path, label in [
        ("/dashboard", "dashboard"),
        ("/expenses", "expenses list"),
        ("/expenses/add", "add expense form"),
        ("/budget", "budget page"),
        ("/reports", "reports page"),
        ("/profile", "profile page"),
        ("/settings", "settings page"),
    ]:
        response = alice.get(path)
        check(response.status_code == 200, f"GET {path} renders the {label} on PostgreSQL")

    form_html = alice.get("/expenses/add").get_data(as_text=True)
    check(csrf_token_from(form_html) is not None, "add form renders a CSRF token on PostgreSQL")

    # Add Alice's expenses (also exercises the PostgreSQL id sequence).
    def add(client_obj, payload):
        return client_obj.post("/expenses/add", data=payload, follow_redirects=True)

    response = add(
        alice,
        {
            "title": "PG Test Coffee",
            "amount": "12.75",
            "category": "Food",
            "date": "2026-12-10",
            "description": "PostgreSQL test row",
        },
    )
    check(response.status_code == 200 and b"PG Test Coffee" in response.data, "POST /expenses/add succeeds on PostgreSQL")
    with app.app_context():
        created = Expense.query.filter_by(title="PG Test Coffee").one()
        created_id = created.id
        check(created_id == 1, "first inserted row receives sequence ID 1")
        check(created.amount == 12.75 and created.user_id == alice_id, "created amount/owner persisted correctly")

    for payload in [
        {"title": "100% Juice", "amount": "4.00", "category": "Food", "date": "2026-12-01", "description": "Juice"},
        {"title": "PG Test Flight", "amount": "70.00", "category": "Travel", "date": "2026-12-02", "description": "Flight"},
        {"title": "Old Bill", "amount": "10.00", "category": "Bills", "date": "2025-06-15", "description": "Old bill"},
    ]:
        add(alice, payload)
    add(
        bob,
        {
            "title": "PG Bob Secret",
            "amount": "500.00",
            "category": "Food",
            "date": "2026-12-10",
            "description": "Bob private row",
            "user_id": str(alice_id),
        },
    )

    # Edit Alice's expense.
    response = alice.get(f"/expenses/{created_id}/edit")
    check(response.status_code == 200 and b"PG Test Coffee" in response.data, "GET edit form prefilled on PostgreSQL")
    response = alice.post(
        f"/expenses/{created_id}/edit",
        data={
            "title": "PG Test Coffee Updated",
            "amount": "14.10",
            "category": "Bills",
            "date": "2026-12-09",
            "description": "Updated on PostgreSQL",
        },
        follow_redirects=True,
    )
    check(response.status_code == 200 and b"PG Test Coffee Updated" in response.data, "POST edit succeeds on PostgreSQL")
    with app.app_context():
        updated = db.session.get(Expense, created_id)
        check(updated.amount == 14.10 and updated.category == "Bills", "edited fields persisted in PostgreSQL")

    # Search, filters, and isolation.
    response = alice.get("/expenses?q=Juice")
    check(response.status_code == 200 and b"100% Juice" in response.data, "title search works on PostgreSQL")
    check(b"PG Test Flight" not in response.data and b"PG Bob Secret" not in response.data, "search excludes non-matching/other-user rows")
    response = alice.get("/expenses?q=%25")
    check(b"100% Juice" in response.data and b"Old Bill" not in response.data, "literal percent search works on PostgreSQL")
    response = alice.get("/expenses?category=Travel")
    check(b"PG Test Flight" in response.data and b"PG Test Coffee Updated" not in response.data, "category filter works on PostgreSQL")
    check(b"PG Bob Secret" not in response.data, "category filter hides Bob's rows")
    response = alice.get("/expenses?date=2025-06-15")
    check(b"Old Bill" in response.data and b"PG Test Flight" not in response.data, "date filter works on PostgreSQL")
    response = alice.get("/expenses?q=Bob")
    check(b"PG Bob Secret" not in response.data, "Alice cannot search Bob's expense on PostgreSQL")

    with app.app_context():
        bob_row = Expense.query.filter_by(title="PG Bob Secret").one()
        bob_row_id = bob_row.id
        check(bob_row.user_id == bob_id, "spoofed user_id ignored on PostgreSQL insert")

    response = alice.get(f"/expenses/{bob_row_id}/edit", follow_redirects=True)
    check(b"Expense not found" in response.data, "Alice cannot edit Bob's PostgreSQL expense")
    response = alice.post(f"/expenses/{bob_row_id}/delete", follow_redirects=True)
    check(b"not found or already deleted" in response.data, "Alice cannot delete Bob's PostgreSQL expense")
    with app.app_context():
        check(db.session.get(Expense, bob_row_id) is not None, "Bob's PostgreSQL expense remains after Alice delete attempt")

    # Dashboard analytics.
    response = alice.get("/dashboard")
    check(response.status_code == 200, "dashboard renders on PostgreSQL")
    with app.app_context():
        alice_count = Expense.query.filter_by(user_id=alice_id).count()
        alice_sum = round(sum(row.amount for row in Expense.query.filter_by(user_id=alice_id).all()), 2)
        bob_sum = round(sum(row.amount for row in Expense.query.filter_by(user_id=bob_id).all()), 2)
    check(alice_count == 4, "Alice has expected 4 rows on PostgreSQL")
    check(alice_sum == 98.10, "Alice total amount matches PostgreSQL data")
    check(bob_sum == 500.00, "Bob total amount isolated on PostgreSQL")
    response_html = response.get_data(as_text=True)
    check("₹98.10" in response_html and "₹500.00" not in response_html, "Alice dashboard shows only her PostgreSQL total")
    check("PG Bob Secret" not in response_html, "Alice dashboard hides Bob's transaction")

    # Reports, analytics, CSV.
    response = alice.get("/reports")
    check(response.status_code == 200, "reports page renders on PostgreSQL")
    check(b"Financial Summary" in response.data and b"Category Breakdown" in response.data, "reports page shows analytics sections")
    response = alice.get("/reports?category=Food&month=12&year=2026")
    check(response.status_code == 200, "filtered reports page renders on PostgreSQL")
    with app.app_context():
        all_filters, _ = parse_report_filters({})
        alice_data = build_reports_data(all_filters, alice_id)
        bob_data = build_reports_data(all_filters, bob_id)
        check(alice_data["financial_summary"]["transaction_count"] == 4, "report transaction count matches PostgreSQL")
        check(alice_data["financial_summary"]["total_spending"] == 98.10, "report total matches PostgreSQL")
        check(bob_data["financial_summary"]["transaction_count"] == 1, "report count scoped for Bob on PostgreSQL")
        check(bob_data["financial_summary"]["total_spending"] == 500.00, "report total scoped for Bob on PostgreSQL")
        december_filters, _ = parse_report_filters({"month": "12", "year": "2026"})
        december_data = build_reports_data(december_filters, alice_id)
        check(
            all(row["key"].startswith("2026-12") for row in december_data["monthly_analytics"]["rows"]),
            "monthly report filter works on PostgreSQL",
        )
        charts = alice_data["chart_payload"]
        check(
            len(charts["monthly"]["labels"]) == len(charts["monthly"]["totals"]) > 0
            and len(charts["category"]["labels"]) == len(charts["category"]["totals"]) > 0
            and len(charts["daily"]["labels"]) == len(charts["daily"]["totals"]) > 0,
            "chart payloads contain matching labels and totals",
        )

    response = alice.get("/reports/export")
    check(response.status_code == 200 and "text/csv" in response.headers.get("Content-Type", ""), "CSV export returns text/csv on PostgreSQL")
    rows = list(csv.reader(io.StringIO(response.get_data(as_text=True))))
    check(rows[0] == ["date", "title", "category", "amount", "description"], "CSV header is correct on PostgreSQL")
    check(any(row[1] == "PG Test Flight" for row in rows[1:]), "CSV export includes Alice's PostgreSQL rows")
    check(not any("Bob" in row[1] for row in rows[1:]), "CSV export excludes Bob's PostgreSQL rows")
    response = alice.get("/reports/export?category=Travel")
    travel_rows = list(csv.reader(io.StringIO(response.get_data(as_text=True))))
    check(len(travel_rows) == 2 and travel_rows[1][2] == "Travel", "CSV export respects category filter on PostgreSQL")

    # Budgets on PostgreSQL (Numeric column and isolation).
    response = alice.post(
        "/budget",
        data={"year": "2026", "month": "12", "category": "", "amount": "500.00"},
        follow_redirects=True,
    )
    check(response.status_code == 200 and b"budget saved" in response.data, "budget saves on PostgreSQL")
    response = alice.post(
        "/budget",
        data={"year": "2026", "month": "12", "category": "Food", "amount": "100.00"},
        follow_redirects=True,
    )
    check(response.status_code == 200 and b"Food budget saved" in response.data, "category budget saves on PostgreSQL")
    response = bob.post(
        "/budget",
        data={"year": "2026", "month": "12", "category": "", "amount": "2000.00"},
        follow_redirects=True,
    )
    check(response.status_code == 200 and b"budget saved" in response.data, "Bob budget saves on PostgreSQL")
    with app.app_context():
        check(Budget.query.filter_by(user_id=alice_id).count() == 2, "Alice owns her budget rows on PostgreSQL")
        check(Budget.query.filter_by(user_id=bob_id).count() == 1, "Bob owns his budget row on PostgreSQL")
    response = alice.get("/budget?year=2026&month=12")
    html = response.get_data(as_text=True)
    check("₹500.00" in html and "₹2,000.00" not in html, "budget page isolates PostgreSQL rows")

    # Delete Alice's expense and verify sequence continues.
    response = alice.post(f"/expenses/{created_id}/delete", follow_redirects=True)
    check(response.status_code == 200 and b"Deleted expense" in response.data, "POST delete succeeds on PostgreSQL")
    with app.app_context():
        check(db.session.get(Expense, created_id) is None, "deleted row is removed from PostgreSQL")
    add(
        alice,
        {
            "title": "After Delete",
            "amount": "1.00",
            "category": "Others",
            "date": "2026-12-11",
            "description": "Sequence continuation check",
        },
    )
    with app.app_context():
        after_delete = Expense.query.filter_by(title="After Delete").one()
        check(after_delete.id == 6, "PostgreSQL sequence continues after delete")

    # Password reset session invalidation on PostgreSQL.
    reset_client = app.test_client()
    reset_response = reset_client.post("/forgot-password", data={"email": "pg.alice@example.com"})
    check(reset_response.status_code == 200 and len(app.config["MAIL_OUTBOX"]) == 1, "password reset email sent on PostgreSQL")
    body = app.config["MAIL_OUTBOX"][0]["body"]
    match = re.search(r"https?://\S+/reset-password/(\S+)", body)
    check(match is not None, "reset link present in PostgreSQL test email")
    token = match.group(1)
    with app.app_context():
        from app.models import PasswordResetToken  # noqa: E402
        entry = PasswordResetToken.query.filter_by(token_hash=hash_reset_token(token)).one()
        check(entry.user_id == alice_id, "reset token stored for Alice on PostgreSQL")
    response = reset_client.post(
        f"/reset-password/{token}",
        data={"password": "NewPGPass456", "confirm_password": "NewPGPass456"},
        follow_redirects=True,
    )
    check(response.status_code == 200 and b"password has been reset" in response.data, "password reset succeeds on PostgreSQL")
    check(alice.get("/dashboard").status_code == 302, "Alice old session invalidated on PostgreSQL")
    check(bob.get("/dashboard").status_code == 200, "Bob session unaffected by Alice reset on PostgreSQL")

    # Health check failure handling.
    class BrokenSession:
        def execute(self, *_args, **_kwargs):
            raise SQLAlchemyError("simulated secret failure")

        def rollback(self):
            return None

    class BrokenDB:
        session = BrokenSession()

    original_db = core_module.db
    try:
        core_module.db = BrokenDB()
        response = client.get("/healthz")
        check(response.status_code == 503 and response.get_json()["connection"] == "unhealthy", "health check reports 503 on PostgreSQL failure")
        check("secret" not in response.get_data(as_text=True).lower(), "unhealthy response hides error details")
    finally:
        core_module.db = original_db

    # Dispose app engine before schema cleanup.
    with app.app_context():
        db.session.remove()
        db.engine.dispose()
    app = None
    db = None

    # -----------------------------------------------------------------------
    # Legacy PostgreSQL schema: staged migration + owner backfill + rollback
    # -----------------------------------------------------------------------
    with base_engine.begin() as conn:
        conn.execute(
            text(
                f'''
                CREATE TABLE "{LEGACY_SCHEMA}".expenses (
                    id SERIAL PRIMARY KEY,
                    title VARCHAR(120) NOT NULL,
                    amount DOUBLE PRECISION NOT NULL,
                    category VARCHAR(50) NOT NULL,
                    date DATE NOT NULL,
                    description TEXT NOT NULL,
                    created_at TIMESTAMP NOT NULL
                )
                '''
            )
        )
        conn.execute(
            text(
                f'''
                INSERT INTO "{LEGACY_SCHEMA}".expenses
                    (title, amount, category, date, description, created_at)
                VALUES
                    ('Legacy Coffee', 12.50, 'Food', '2026-12-01', 'Coffee', '2026-12-01 10:00:00'),
                    ('Legacy Flight', 185.64, 'Travel', '2026-12-02', 'Flight', '2026-12-02 10:00:00')
                '''
            )
        )

    legacy_url = build_schema_url(BASE_URL, LEGACY_SCHEMA)
    result = run_flask(legacy_url, "db", "upgrade", "0001_multiuser_foundation")
    check(result.returncode == 0, "legacy PostgreSQL schema upgrades to revision 0001")
    result = run_flask(legacy_url, "db", "upgrade", "head")
    check(result.returncode != 0 and "have no owner" in (result.stdout + result.stderr), "PostgreSQL 0002 refuses unowned legacy rows")

    owner_env = {
        "OWNER_EMAIL": "pg.owner@example.com",
        "OWNER_FULL_NAME": "PG Legacy Owner",
        "OWNER_PASSWORD": "OwnerPass12345",
    }
    result = run_owner(
        legacy_url,
        "setup",
        "--assign-legacy",
        "--confirm-owner-email",
        "pg.owner@example.com",
        "--skip-backup",
        extra_env=owner_env,
    )
    output = result.stdout + result.stderr
    check(result.returncode == 0 and "Verification: PASS" in output, "owner setup backfills legacy PostgreSQL rows")
    check("Legacy rows assigned this run: 2" in output, "owner setup assigns both legacy PostgreSQL rows")
    check("OwnerPass12345" not in output, "owner setup output leaks no password on PostgreSQL")

    with base_engine.connect() as conn:
        owner_row = conn.execute(
            text(f'SELECT id, password_hash FROM "{LEGACY_SCHEMA}".users WHERE email=:email'),
            {"email": "pg.owner@example.com"},
        ).fetchone()
        rows = conn.execute(
            text(f'SELECT id, user_id, title, amount, date, description FROM "{LEGACY_SCHEMA}".expenses ORDER BY id')
        ).fetchall()
    check(owner_row is not None and owner_row[1].startswith("scrypt:"), "owner stored with scrypt hash on PostgreSQL")
    check(len(rows) == 2 and round(sum(float(row[3]) for row in rows), 2) == 198.14, "legacy PostgreSQL totals preserved")
    check(
        [(row[0], row[2], float(row[3]), str(row[4]), row[5]) for row in rows]
        == [
            (1, "Legacy Coffee", 12.5, "2026-12-01", "Coffee"),
            (2, "Legacy Flight", 185.64, "2026-12-02", "Flight"),
        ],
        "legacy PostgreSQL fields preserved exactly",
    )
    check(all(row[1] == owner_row[0] for row in rows), "legacy PostgreSQL rows belong to explicit owner")

    result = run_flask(legacy_url, "db", "upgrade", "head")
    check(result.returncode == 0, "PostgreSQL legacy schema reaches head after backfill")
    with base_engine.connect() as conn:
        nullable = conn.execute(
            text(
                "SELECT is_nullable FROM information_schema.columns "
                "WHERE table_schema = :schema AND table_name = 'expenses' AND column_name = 'user_id'"
            ),
            {"schema": LEGACY_SCHEMA},
        ).scalar()
        revision = conn.execute(
            text(f'SELECT version_num FROM "{LEGACY_SCHEMA}".alembic_version')
        ).scalar()
    expected_head = None
    from alembic.config import Config as _AlembicConfig  # noqa: E402
    from alembic.script import ScriptDirectory as _ScriptDirectory  # noqa: E402
    _alembic_cfg = _AlembicConfig()
    _alembic_cfg.set_main_option("script_location", str(ROOT / "migrations"))
    _heads = _ScriptDirectory.from_config(_alembic_cfg).get_heads()
    check(len(_heads) == 1, "repository has a single Alembic head")
    expected_head = _heads[0]

    check(
        nullable == "NO" and revision == expected_head,
        f"legacy PostgreSQL schema ends at head ({expected_head}) with NOT NULL owner",
    )

    result = run_flask(legacy_url, "db", "downgrade", "base")
    check(result.returncode == 0, "legacy PostgreSQL schema downgrades to base")
    with base_engine.connect() as conn:
        tables = {
            row[0]
            for row in conn.execute(
                text(
                    "SELECT table_name FROM information_schema.tables WHERE table_schema = :schema"
                ),
                {"schema": LEGACY_SCHEMA},
            ).all()
        }
        rows_after = conn.execute(
            text(f'SELECT id, title, amount, date, description FROM "{LEGACY_SCHEMA}".expenses ORDER BY id')
        ).fetchall()
    check({"users", "budgets", "password_reset_tokens", "rate_limits"}.isdisjoint(tables), "PostgreSQL base downgrade removes Phase 8 tables")
    with base_engine.connect() as conn:
        legacy_cols = {
            row[0]
            for row in conn.execute(
                text(
                    "SELECT column_name FROM information_schema.columns "
                    "WHERE table_schema = :schema AND table_name = 'expenses'"
                ),
                {"schema": LEGACY_SCHEMA},
            ).all()
        }
    check("user_id" not in legacy_cols, "PostgreSQL base downgrade removes expenses.user_id")
    check(
        [(row[0], row[1], float(row[2]), str(row[3]), row[4]) for row in rows_after]
        == [
            (1, "Legacy Coffee", 12.5, "2026-12-01", "Coffee"),
            (2, "Legacy Flight", 185.64, "2026-12-02", "Flight"),
        ],
        "PostgreSQL rollback preserves legacy expense data",
    )

finally:
    if app is not None and db is not None:
        with app.app_context():
            db.session.remove()
            db.engine.dispose()
    with base_engine.begin() as conn:
        conn.execute(text(f'DROP SCHEMA IF EXISTS "{LEGACY_SCHEMA}" CASCADE'))
        conn.execute(text(f'DROP SCHEMA IF EXISTS "{SCHEMA}" CASCADE'))

with base_engine.connect() as conn:
    public_after = conn.execute(
        text("SELECT COUNT(*), COALESCE(SUM(amount), 0) FROM public.expenses")
    ).one()

check(tuple(public_before) == tuple(public_after), "real public.expenses records were not modified by tests")
base_engine.dispose()

print(f"\nAll {passed} Phase 8 PostgreSQL checks passed. Test schemas dropped.")
