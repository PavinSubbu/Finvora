"""Phase 8 migration/backfill/rollback tests using isolated SQLite databases.

Runs Flask-Migrate and manage_owner.py in subprocesses against temporary
legacy-schema databases. Never touches expenses.db or any production database.

Run from repository root with: python tests/phase8_migration_test.py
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
TMP = pathlib.Path(tempfile.mkdtemp(prefix="cloud-expense-migration-"))
REAL_DB = ROOT / "expenses.db"
real_hash_before = hashlib.sha256(REAL_DB.read_bytes()).hexdigest() if REAL_DB.exists() else None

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
            "SECRET_KEY": "migration-test-secret-key-" + "m" * 20,
            "DATABASE_URL": f"sqlite:///{db_path}",
            "DB_AUTO_CREATE": "false",
            "PYTHONPATH": str(ROOT),
        }
    )
    if extra:
        env.update(extra)
    return env


def run_cmd(args, db_path, extra_env=None):
    return subprocess.run(
        args,
        cwd=str(ROOT),
        env=base_env(db_path, extra_env),
        capture_output=True,
        text=True,
        timeout=90,
    )


def flask(db_path, *args):
    return run_cmd([sys.executable, "-m", "flask", "--app", "wsgi", *args], db_path)


def owner_cmd(db_path, *args, extra_env=None):
    return run_cmd([sys.executable, "scripts/manage_owner.py", *args], db_path, extra_env)


def create_legacy_db(path):
    conn = sqlite3.connect(path)
    conn.executescript(
        """
        CREATE TABLE expenses (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            title VARCHAR(120) NOT NULL,
            amount FLOAT NOT NULL,
            category VARCHAR(50) NOT NULL,
            date DATE NOT NULL,
            description TEXT NOT NULL,
            created_at DATETIME NOT NULL
        );
        INSERT INTO expenses (title, amount, category, date, description, created_at) VALUES
            ('Legacy Coffee', 12.50, 'Food', '2026-12-01', 'Coffee', '2026-12-01 10:00:00'),
            ('Legacy Flight', 185.64, 'Travel', '2026-12-02', 'Flight', '2026-12-02 10:00:00');
        """
    )
    conn.commit()
    conn.close()


def read_legacy_rows(path):
    conn = sqlite3.connect(path)
    try:
        return conn.execute(
            "SELECT id, title, amount, category, date, description FROM expenses ORDER BY id"
        ).fetchall()
    finally:
        conn.close()


# ---------------------------------------------------------------------------
# Fresh database: upgrade head and rollback base
# ---------------------------------------------------------------------------
fresh_db = TMP / "fresh.db"
result = flask(fresh_db, "db", "upgrade", "head")
check(result.returncode == 0, "fresh SQLite database upgrades to head")
conn = sqlite3.connect(fresh_db)
tables = {row[0] for row in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")}
check(
    {"users", "expenses", "budgets", "password_reset_tokens", "rate_limits", "alembic_version"} <= tables,
    "fresh migration creates all Phase 8 tables",
)
user_id_col = [row for row in conn.execute("PRAGMA table_info(expenses)") if row[1] == "user_id"][0]
check(user_id_col[3] == 1, "fresh migration enforces expenses.user_id NOT NULL")
def get_alembic_head():
    from alembic.config import Config
    from alembic.script import ScriptDirectory

    cfg = Config(str(ROOT / "migrations" / "alembic.ini"))
    cfg.set_main_option("script_location", str(ROOT / "migrations"))
    return ScriptDirectory.from_config(cfg).get_current_head()


EXPECTED_HEAD = get_alembic_head()
revision = conn.execute("SELECT version_num FROM alembic_version").fetchone()[0]
check(revision == EXPECTED_HEAD, f"fresh migration records head revision ({EXPECTED_HEAD})")
conn.close()

result = flask(fresh_db, "db", "downgrade", "base")
check(result.returncode == 0, "fresh database can downgrade back to base")
conn = sqlite3.connect(fresh_db)
tables = {row[0] for row in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")}
check(
    {"users", "budgets", "password_reset_tokens", "rate_limits"}.isdisjoint(tables),
    "base downgrade removes Phase 8 tables",
)
fresh_expense_cols = {row[1] for row in conn.execute("PRAGMA table_info(expenses)")}
check("user_id" not in fresh_expense_cols, "base downgrade restores pre-Phase-8 expenses schema")
conn.close()

# ---------------------------------------------------------------------------
# Legacy existing install: staged migration + explicit owner backfill
# ---------------------------------------------------------------------------
legacy_db = TMP / "legacy.db"
create_legacy_db(legacy_db)
original_rows = read_legacy_rows(legacy_db)
original_total = round(sum(row[2] for row in original_rows), 2)
check(len(original_rows) == 2 and original_total == 198.14, "legacy fixture has 2 rows totaling 198.14")

result = flask(legacy_db, "db", "upgrade", "0001_multiuser_foundation")
check(result.returncode == 0, "revision 0001 upgrades an existing legacy expenses table")
conn = sqlite3.connect(legacy_db)
columns = {row[1]: row for row in conn.execute("PRAGMA table_info(expenses)")}
check("user_id" in columns and columns["user_id"][3] == 0, "revision 0001 adds nullable user_id")
rows = conn.execute("SELECT id, user_id, title, amount, category, date, description FROM expenses ORDER BY id").fetchall()
check(all(row[1] is None for row in rows), "legacy rows start unassigned after 0001")
check(len(rows) == 2 and round(sum(row[3] for row in rows), 2) == original_total, "revision 0001 preserves legacy rows and totals")
conn.close()

# Enforcing NOT NULL before backfill must fail safely.
result = flask(legacy_db, "db", "upgrade", "head")
check(result.returncode != 0, "revision 0002 refuses to run while legacy rows are unowned")
check("have no owner" in (result.stderr + result.stdout), "unowned-row refusal explains the cause")
conn = sqlite3.connect(legacy_db)
check(conn.execute("SELECT version_num FROM alembic_version").fetchone()[0] == "0001_multiuser_foundation", "failed 0002 leaves revision at 0001")
check(
    [row[3] for row in conn.execute("PRAGMA table_info(expenses)") if row[1] == "user_id"][0] == 0,
    "failed 0002 leaves user_id nullable",
)
conn.close()

# A public registrant must never inherit legacy expenses.
public_script = (
    "from app import create_app\nfrom app.extensions import db\n"
    "from datetime import datetime\nfrom sqlalchemy import text\n"
    "from werkzeug.security import generate_password_hash\n"
    "app = create_app()\n"
    "with app.app_context():\n"
    "    now = datetime(2026, 12, 1, 10, 0, 0)\n"
    "    db.session.execute(\n"
    "        text('INSERT INTO users (full_name, email, password_hash, created_at, updated_at, is_active, email_verified, currency, theme, session_version) '\n"
    "             'VALUES (:fn, :em, :ph, :ca, :ua, :ia, :ev, :cu, :th, :sv)'),\n"
    "        {'fn': 'Public Registrant', 'em': 'public@example.com', 'ph': generate_password_hash('PublicPass123', method='scrypt'),\n"
    "         'ca': now, 'ua': now, 'ia': True, 'ev': False, 'cu': 'INR', 'th': 'light', 'sv': 1},\n"
    "    )\n"
    "    db.session.commit()\n"
    "    uid = db.session.execute(text(\"SELECT id FROM users WHERE email='public@example.com'\")).scalar()\n"
    "    print(uid)\n"
)
result = run_cmd([sys.executable, "-c", public_script], legacy_db)
check(result.returncode == 0, "a public user can register after revision 0001")
public_id = int(result.stdout.strip().splitlines()[-1])

# Wrong confirmation/email must refuse to touch legacy data.
result = owner_cmd(
    legacy_db,
    "setup",
    "--email",
    "owner@example.com",
    "--full-name",
    "Legacy Owner",
    "--assign-legacy",
    "--confirm-owner-email",
    "wrong@example.com",
    "--skip-backup",
    extra_env={"OWNER_PASSWORD": "OwnerPass12345"},
)
check(result.returncode != 0 and "does not match" in (result.stderr + result.stdout), "owner setup requires matching explicit confirmation email")
conn = sqlite3.connect(legacy_db)
check(conn.execute("SELECT COUNT(*) FROM users WHERE email='owner@example.com'").fetchone()[0] == 0, "refused owner setup creates no owner")
check(conn.execute("SELECT COUNT(*) FROM expenses WHERE user_id IS NULL").fetchone()[0] == 2, "refused owner setup leaves legacy rows unassigned")
conn.close()

# Explicit owner setup with automatic backup and backfill.
backup_dir = TMP / "backups"
owner_env = {
    "OWNER_EMAIL": "owner@example.com",
    "OWNER_FULL_NAME": "Legacy Owner",
    "OWNER_PASSWORD": "OwnerPass12345",
}
result = owner_cmd(
    legacy_db,
    "setup",
    "--assign-legacy",
    "--confirm-owner-email",
    "owner@example.com",
    "--backup-dir",
    str(backup_dir),
    extra_env=owner_env,
)
output = result.stdout + result.stderr
check(result.returncode == 0, "owner setup with explicit confirmation succeeds")
check("Verification: PASS" in output, "owner setup verifies preserved data")
check("Backup created:" in output and any(backup_dir.iterdir()), "owner setup creates a pre-change backup")
check("OwnerPass12345" not in output, "owner setup never prints the password")
check("scrypt:" not in output, "owner setup never prints password hashes")

conn = sqlite3.connect(legacy_db)
owner_row = conn.execute(
    "SELECT id, email, full_name, password_hash, is_active, email_verified FROM users WHERE email='owner@example.com'"
).fetchone()
check(owner_row is not None, "owner account exists")
owner_id = owner_row[0]
check(owner_id != public_id, "owner is a distinct account from the first public registrant")
check(owner_row[3].startswith("scrypt:") and "OwnerPass12345" not in owner_row[3], "owner password is stored with scrypt hash")
check(owner_row[4] == 1 and owner_row[5] == 1, "owner account is active and marked verified")
rows = conn.execute("SELECT id, user_id, title, amount, category, date, description FROM expenses ORDER BY id").fetchall()
check(len(rows) == 2, "legacy expense count preserved after backfill")
check(round(sum(row[3] for row in rows), 2) == original_total, "legacy expense total preserved after backfill")
check(
    [(row[0], row[2], row[3], row[4], row[5], row[6]) for row in rows] == original_rows,
    "legacy expense IDs, titles, amounts, categories, dates, descriptions are unchanged",
)
check(all(row[1] == owner_id for row in rows), "legacy expenses belong to the explicit owner, not public registrant")
check(
    conn.execute("SELECT COUNT(*) FROM expenses WHERE user_id = ?", (public_id,)).fetchone()[0] == 0,
    "first public registrant owns no legacy expenses",
)
conn.close()

# Idempotent retry.
result = owner_cmd(
    legacy_db,
    "setup",
    "--assign-legacy",
    "--confirm-owner-email",
    "owner@example.com",
    "--skip-backup",
    extra_env=owner_env,
)
check(result.returncode == 0, "owner setup retry is idempotent")
check("Legacy rows assigned this run: 0" in result.stdout, "retry assigns zero additional rows")
check("Owner account created: no (existing account)" in result.stdout, "retry reuses the existing owner")
conn = sqlite3.connect(legacy_db)
check(conn.execute("SELECT COUNT(*) FROM users").fetchone()[0] == 2, "retry does not create duplicate accounts")
check(conn.execute("SELECT COUNT(*) FROM expenses WHERE user_id IS NULL").fetchone()[0] == 0, "retry leaves no unassigned rows")
conn.close()

# Enforce NOT NULL now succeeds.
result = flask(legacy_db, "db", "upgrade", "head")
check(result.returncode == 0, "revision 0002 succeeds after owner backfill")
conn = sqlite3.connect(legacy_db)
check(
    [row[3] for row in conn.execute("PRAGMA table_info(expenses)") if row[1] == "user_id"][0] == 1,
    "revision 0002 enforces user_id NOT NULL",
)
check(
    conn.execute("SELECT version_num FROM alembic_version").fetchone()[0] == EXPECTED_HEAD,
    f"legacy database reaches head revision ({EXPECTED_HEAD})",
)
conn.close()

result = owner_cmd(legacy_db, "status")
check(result.returncode == 0 and "Unassigned legacy expenses: 0" in result.stdout, "owner status reports zero unassigned expenses")
check("OwnerPass12345" not in (result.stdout + result.stderr), "status output leaks no password")

# Rollback to 0001 keeps ownership data, then to base restores legacy schema and preserves expenses.
result = flask(legacy_db, "db", "downgrade", "0001_multiuser_foundation")
check(result.returncode == 0, "downgrade 0002 -> 0001 succeeds")
conn = sqlite3.connect(legacy_db)
check(
    [row[3] for row in conn.execute("PRAGMA table_info(expenses)") if row[1] == "user_id"][0] == 0,
    "downgrade makes user_id nullable",
)
check(conn.execute("SELECT COUNT(*) FROM expenses WHERE user_id = ?", (owner_id,)).fetchone()[0] == 2, "downgrade keeps ownership assignments")
conn.close()

result = flask(legacy_db, "db", "downgrade", "base")
check(result.returncode == 0, "downgrade 0001 -> base succeeds")
conn = sqlite3.connect(legacy_db)
tables = {row[0] for row in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")}
check("users" not in tables and "budgets" not in tables and "rate_limits" not in tables, "base downgrade removes Phase 8 tables")
check("expenses" in tables, "base downgrade keeps original expenses table")
cols = [row[1] for row in conn.execute("PRAGMA table_info(expenses)")]
check("user_id" not in cols, "base downgrade removes expenses.user_id")
rows_after_rollback = conn.execute(
    "SELECT id, title, amount, category, date, description FROM expenses ORDER BY id"
).fetchall()
check(rows_after_rollback == original_rows, "rollback preserves all original expense data")
conn.close()

# ---------------------------------------------------------------------------
# Real local database untouched
# ---------------------------------------------------------------------------
real_hash_after = hashlib.sha256(REAL_DB.read_bytes()).hexdigest() if REAL_DB.exists() else None
check(real_hash_before == real_hash_after, "real expenses.db is unchanged by migration tests")

shutil.rmtree(TMP, ignore_errors=True)
print(f"\nAll {passed} Phase 8 migration checks passed.")
