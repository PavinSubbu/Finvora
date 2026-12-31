"""Phase 9 migration tests using isolated SQLite databases.

Verifies fresh upgrade, upgrade from the Phase 8 head preserving existing data,
downgrade back to Phase 8, and re-upgrade. Never touches expenses.db or any
production database.

Run from repository root with: python tests/phase9_migration_test.py
"""

import hashlib
import os
import pathlib
import shutil
import sqlite3
import subprocess
import sys
import tempfile

ROOT = pathlib.Path(__file__).resolve().parents[1]
TMP = pathlib.Path(tempfile.mkdtemp(prefix="cloud-expense-phase9-migration-"))
REAL_DB = ROOT / "expenses.db"
real_hash_before = (
    hashlib.sha256(REAL_DB.read_bytes()).hexdigest() if REAL_DB.exists() else None
)

PHASE9_TABLES = {
    "incomes",
    "recurring_incomes",
    "savings_goals",
    "savings_transactions",
    "debts",
    "debt_payments",
    "reminders",
}
PHASE8_TABLES = {
    "users",
    "expenses",
    "budgets",
    "password_reset_tokens",
    "rate_limits",
    "alembic_version",
}

passed = 0


def check(condition, message):
    global passed
    if not condition:
        print(f"FAIL - {message}")
        raise SystemExit(1)
    passed += 1
    print(f"PASS - {message}")


def base_env(db_path, extra=None):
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
            "OWNER_EMAIL",
            "OWNER_FULL_NAME",
            "OWNER_PASSWORD",
        }:
            env.pop(key, None)
    env.update(
        {
            "APP_ENV": "development",
            "SECRET_KEY": "p9-migration-test-secret-key-" + "m" * 16,
            "DATABASE_URL": f"sqlite:///{db_path}",
            "DB_AUTO_CREATE": "false",
            "PYTHONPATH": str(ROOT),
        }
    )
    if extra:
        env.update(extra)
    return env


def flask(db_path, *args):
    return subprocess.run(
        [sys.executable, "-m", "flask", "--app", "wsgi", *args],
        cwd=str(ROOT),
        env=base_env(db_path),
        capture_output=True,
        text=True,
        timeout=90,
    )


def table_names(path):
    conn = sqlite3.connect(path)
    try:
        return {
            row[0]
            for row in conn.execute(
                "SELECT name FROM sqlite_master WHERE type='table'"
            )
        }
    finally:
        conn.close()


def index_names(path, table):
    conn = sqlite3.connect(path)
    try:
        return {
            row[1] for row in conn.execute(f"PRAGMA index_list('{table}')")
        }
    finally:
        conn.close()


# ---------------------------------------------------------------------------
# Fresh database: upgrade to head creates all Phase 9 tables
# ---------------------------------------------------------------------------
fresh_db = TMP / "fresh.db"
result = flask(fresh_db, "db", "upgrade", "head")
check(result.returncode == 0, "fresh SQLite database upgrades to head")
tables = table_names(fresh_db)
check(PHASE8_TABLES | PHASE9_TABLES <= tables, "fresh upgrade creates Phase 8 and Phase 9 tables")
check(PHASE9_TABLES <= tables, "all seven Phase 9 tables exist")

def get_alembic_head():
    from alembic.config import Config
    from alembic.script import ScriptDirectory

    cfg = Config(str(ROOT / "migrations" / "alembic.ini"))
    cfg.set_main_option("script_location", str(ROOT / "migrations"))
    return ScriptDirectory.from_config(cfg).get_current_head()


EXPECTED_HEAD = get_alembic_head()
conn = sqlite3.connect(fresh_db)
revision = conn.execute("SELECT version_num FROM alembic_version").fetchone()[0]
check(revision == EXPECTED_HEAD, f"fresh upgrade records head revision ({EXPECTED_HEAD})")

for table in PHASE9_TABLES:
    cols = {row[1]: row for row in conn.execute(f"PRAGMA table_info('{table}')")}
    check("user_id" in cols and cols["user_id"][3] == 1, f"{table}.user_id is NOT NULL")
    fk_targets = {
        row[2] for row in conn.execute(f"PRAGMA foreign_key_list('{table}')")
    }
    check("users" in fk_targets, f"{table} has a foreign key to users")

schema_sql = "\n".join(
    row[0]
    for row in conn.execute(
        "SELECT sql FROM sqlite_master WHERE type='table' AND sql IS NOT NULL"
    )
)
for constraint_name in (
    "uq_recurring_incomes_identity",
    "uq_incomes_recurring_occurrence",
    "ck_incomes_amount_positive",
    "ck_incomes_status",
    "ck_savings_goals_target_positive",
    "ck_savings_tx_type",
    "ck_debts_principal_positive",
    "ck_debts_tenure_range",
    "ck_debts_status",
    "uq_debt_payments_duplicate_guard",
    "ck_debt_payments_type",
    "uq_reminders_user_type_title_due",
    "ck_reminders_type",
):
    check(constraint_name in schema_sql, f"constraint {constraint_name} exists in schema")

income_cols = {row[1]: row for row in conn.execute("PRAGMA table_info('incomes')")}
check(income_cols["amount"][2].upper().startswith("NUMERIC"), "incomes.amount is NUMERIC")
debt_cols = {row[1]: row for row in conn.execute("PRAGMA table_info('debts')")}
check(debt_cols["annual_interest_rate"][2].upper().startswith("NUMERIC"), "debts.annual_interest_rate is NUMERIC")
check(debt_cols["opening_outstanding_balance"][2].upper().startswith("NUMERIC"), "debts balances are NUMERIC")
conn.close()

check(
    {
        "ix_incomes_user_date",
        "ix_incomes_recurring_income_id",
        "ix_savings_tx_user_date",
        "ix_debt_payments_debt_date",
        "ix_reminders_user_due",
    }
    <= index_names(fresh_db, "incomes")
    | index_names(fresh_db, "savings_transactions")
    | index_names(fresh_db, "debt_payments")
    | index_names(fresh_db, "reminders"),
    "user-scoped composite indexes exist on Phase 9 tables",
)

# Downgrade to Phase 8 head removes Phase 9 tables.
result = flask(fresh_db, "db", "downgrade", "0002_enforce_expense_owner")
check(result.returncode == 0, "fresh database downgrades to 0002_enforce_expense_owner")
tables = table_names(fresh_db)
check(PHASE9_TABLES.isdisjoint(tables), "downgrade removes all Phase 9 tables")
check(PHASE8_TABLES <= tables, "downgrade preserves all Phase 8 tables")
conn = sqlite3.connect(fresh_db)
check(
    conn.execute("SELECT version_num FROM alembic_version").fetchone()[0]
    == "0002_enforce_expense_owner",
    "downgrade records 0002_enforce_expense_owner",
)
conn.close()

# Re-upgrade to head.
result = flask(fresh_db, "db", "upgrade", "head")
check(result.returncode == 0, "re-upgrade to head succeeds")
check(PHASE9_TABLES <= table_names(fresh_db), "re-upgrade recreates all Phase 9 tables")

# ---------------------------------------------------------------------------
# Existing Phase 8 database: upgrade preserves data, downgrade preserves data
# ---------------------------------------------------------------------------
existing_db = TMP / "existing.db"
result = flask(existing_db, "db", "upgrade", "0002_enforce_expense_owner")
check(result.returncode == 0, "Phase 8 fixture database upgrades to 0002")

insert_script = """
from app import create_app
from app.extensions import db
from types import SimpleNamespace
m = SimpleNamespace(app=create_app(), db=db)
from datetime import date, datetime
from decimal import Decimal
from sqlalchemy import text
from werkzeug.security import generate_password_hash
from app.models import Budget

with m.app.app_context():
    now = datetime(2026, 12, 1, 10, 0, 0)
    m.db.session.execute(
        text(
            'INSERT INTO users (full_name, email, password_hash, created_at, updated_at, is_active, email_verified, currency, theme, session_version) '
            'VALUES (:fn, :em, :ph, :ca, :ua, :ia, :ev, :cu, :th, :sv)'
        ),
        {
            'fn': 'Existing Owner',
            'em': 'existing@example.com',
            'ph': generate_password_hash('ExistingPass123', method='scrypt'),
            'ca': now,
            'ua': now,
            'ia': True,
            'ev': True,
            'cu': 'INR',
            'th': 'light',
            'sv': 1,
        },
    )
    uid = m.db.session.execute(text("SELECT id FROM users WHERE email='existing@example.com'")).scalar()
    m.db.session.execute(
        text(
            'INSERT INTO expenses (user_id, title, amount, category, date, description, created_at) '
            'VALUES (:user_id, :title, :amount, :category, :date, :description, :created_at)'
        ),
        {
            'user_id': uid,
            'title': 'Existing Rent',
            'amount': 1200.0,
            'category': 'Bills',
            'date': date(2026, 12, 1),
            'description': 'Phase 8 data',
            'created_at': now,
        },
    )
    m.db.session.add(Budget(user_id=uid, year=2026, month=12, category='', amount=Decimal('3000.00')))
    m.db.session.commit()
    print(uid)
"""
result = subprocess.run(
    [sys.executable, "-c", insert_script],
    cwd=str(ROOT),
    env=base_env(existing_db),
    capture_output=True,
    text=True,
    timeout=90,
)
check(result.returncode == 0, "Phase 8 fixture data can be inserted at 0002")
existing_user_id = int(result.stdout.strip().splitlines()[-1])

conn = sqlite3.connect(existing_db)
phase8_snapshot = {
    "users": conn.execute(
        "SELECT id, full_name, email FROM users ORDER BY id"
    ).fetchall(),
    "expenses": conn.execute(
        "SELECT id, user_id, title, amount, category, date, description FROM expenses ORDER BY id"
    ).fetchall(),
    "budgets": conn.execute(
        "SELECT id, user_id, year, month, category, amount FROM budgets ORDER BY id"
    ).fetchall(),
}
conn.close()
check(len(phase8_snapshot["users"]) == 1 and len(phase8_snapshot["expenses"]) == 1, "Phase 8 fixture snapshot captured")

result = flask(existing_db, "db", "upgrade", "head")
check(result.returncode == 0, "existing Phase 8 database upgrades to Phase 9 head")
check(PHASE9_TABLES <= table_names(existing_db), "upgrade adds Phase 9 tables to existing database")
conn = sqlite3.connect(existing_db)
check(
    conn.execute("SELECT version_num FROM alembic_version").fetchone()[0]
    == EXPECTED_HEAD,
    f"existing database records head revision ({EXPECTED_HEAD})",
)
check(
    conn.execute("SELECT id, full_name, email FROM users ORDER BY id").fetchall()
    == phase8_snapshot["users"],
    "upgrade preserves existing users",
)
check(
    conn.execute(
        "SELECT id, user_id, title, amount, category, date, description FROM expenses ORDER BY id"
    ).fetchall()
    == phase8_snapshot["expenses"],
    "upgrade preserves existing expenses",
)
check(
    conn.execute(
        "SELECT id, user_id, year, month, category, amount FROM budgets ORDER BY id"
    ).fetchall()
    == phase8_snapshot["budgets"],
    "upgrade preserves existing budgets",
)

# Phase 9 rows are user-scoped and insertable after upgrade; unique duplicate guard works.
now = "2026-12-28 10:00:00"
conn.execute(
    "INSERT INTO incomes (user_id, title, amount, category, income_date, payment_method, description, is_recurring, income_status, created_at, updated_at) VALUES (?, 'Salary', 5000.00, 'Salary', '2026-12-01', 'Bank Transfer', '', 0, 'received', ?, ?)",
    (existing_user_id, now, now),
)
conn.execute(
    "INSERT INTO recurring_incomes (user_id, title, amount, category, payment_method, description, frequency, start_date, is_active, created_at, updated_at) VALUES (?, 'Monthly Rent', 1000.00, 'Rental Income', 'Bank Transfer', '', 'monthly', '2026-12-01', 1, ?, ?)",
    (existing_user_id, now, now),
)
recurring_id = conn.execute("SELECT id FROM recurring_incomes").fetchone()[0]
conn.execute(
    "INSERT INTO incomes (user_id, title, amount, category, income_date, payment_method, description, is_recurring, recurring_frequency, recurring_income_id, income_status, created_at, updated_at) VALUES (?, 'Monthly Rent', 1000.00, 'Rental Income', '2026-12-01', 'Bank Transfer', '', 1, 'monthly', ?, 'received', ?, ?)",
    (existing_user_id, recurring_id, now, now),
)
conn.commit()
try:
    conn.execute(
        "INSERT INTO incomes (user_id, title, amount, category, income_date, payment_method, description, is_recurring, recurring_income_id, income_status, created_at, updated_at) VALUES (?, 'Monthly Rent', 1000.00, 'Rental Income', '2026-12-01', 'Bank Transfer', '', 1, ?, 'received', ?, ?)",
        (existing_user_id, recurring_id, now, now),
    )
    duplicate_blocked = False
except sqlite3.IntegrityError:
    duplicate_blocked = True
conn.rollback()
check(duplicate_blocked, "duplicate recurring income occurrence is blocked by unique constraint")
conn.close()

# Downgrade to Phase 8 removes only Phase 9 tables and preserves Phase 8 data.
result = flask(existing_db, "db", "downgrade", "0002_enforce_expense_owner")
check(result.returncode == 0, "existing Phase 9 database downgrades to 0002")
tables = table_names(existing_db)
check(PHASE9_TABLES.isdisjoint(tables), "downgrade removes Phase 9 tables from existing database")
check(PHASE8_TABLES <= tables, "downgrade keeps Phase 8 tables on existing database")
conn = sqlite3.connect(existing_db)
check(
    conn.execute("SELECT id, full_name, email FROM users ORDER BY id").fetchall()
    == phase8_snapshot["users"],
    "downgrade preserves existing users",
)
check(
    conn.execute(
        "SELECT id, user_id, title, amount, category, date, description FROM expenses ORDER BY id"
    ).fetchall()
    == phase8_snapshot["expenses"],
    "downgrade preserves existing expenses",
)
check(
    conn.execute(
        "SELECT id, user_id, year, month, category, amount FROM budgets ORDER BY id"
    ).fetchall()
    == phase8_snapshot["budgets"],
    "downgrade preserves existing budgets",
)
conn.close()

# Final re-upgrade succeeds and existing data remains intact.
result = flask(existing_db, "db", "upgrade", "head")
check(result.returncode == 0, "final re-upgrade to head succeeds")
conn = sqlite3.connect(existing_db)
check(
    conn.execute("SELECT version_num FROM alembic_version").fetchone()[0]
    == EXPECTED_HEAD,
    f"final re-upgrade records head revision ({EXPECTED_HEAD})",
)
check(
    conn.execute(
        "SELECT id, user_id, title, amount, category, date, description FROM expenses ORDER BY id"
    ).fetchall()
    == phase8_snapshot["expenses"],
    "final re-upgrade preserves existing expense data",
)
conn.close()

# ---------------------------------------------------------------------------
# Real local database untouched
# ---------------------------------------------------------------------------
real_hash_after = (
    hashlib.sha256(REAL_DB.read_bytes()).hexdigest() if REAL_DB.exists() else None
)
check(real_hash_before == real_hash_after, "real expenses.db is unchanged by Phase 9 migration tests")

shutil.rmtree(TMP, ignore_errors=True)
print(f"\nAll {passed} Phase 9 migration checks passed.")
