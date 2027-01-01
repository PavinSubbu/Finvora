"""Controlled owner-account setup and legacy-expense assignment.

Examples (never pass passwords on the command line):

    export OWNER_EMAIL="owner@example.com"
    export OWNER_FULL_NAME="Your Name"
    export OWNER_PASSWORD="..."   # or leave unset to be prompted securely
    python manage_owner.py setup --assign-legacy --confirm-owner-email owner@example.com
    python manage_owner.py status

This command does not run schema migrations. On an existing installation:
1. Back up the database (this command creates a backup automatically when possible).
2. `flask db upgrade 0001_multiuser_foundation`
3. Run this command with --assign-legacy and explicit --confirm-owner-email.
4. `flask db upgrade head` to enforce NOT NULL ownership.

Existing expenses with user_id NULL are assigned ONLY to the explicitly named
owner account, never to the first registered public user. The command is safe
to retry: already-assigned rows are skipped.
"""

import argparse
import getpass
import os
import shutil
import subprocess
import sys
from datetime import datetime
from decimal import Decimal
from pathlib import Path
from urllib.parse import urlsplit, urlunsplit

from dotenv import load_dotenv

# Do not let importing the app create tables unexpectedly while inspecting or
# migrating an existing database.
load_dotenv()
os.environ.setdefault("DB_AUTO_CREATE", "false")

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from sqlalchemy import inspect, text  # noqa: E402
from sqlalchemy.exc import SQLAlchemyError  # noqa: E402

from app.utils.security import (  # noqa: E402
    normalize_email,
    validate_email,
    validate_full_name,
    validate_password,
)


def _load_app():
    from types import SimpleNamespace
    from app import create_app
    from app.extensions import db

    return SimpleNamespace(app=create_app(), db=db)


def _sqlite_path_from_uri(uri):
    if not uri.startswith("sqlite:///"):
        return None
    path = uri.replace("sqlite:///", "", 1)
    if not path or path == ":memory:":
        return None
    if not os.path.isabs(path):
        path = os.path.join(os.getcwd(), path)
    return path


def create_backup(app_module, backup_dir):
    """Create a timestamped backup with owner-only permissions."""
    db_uri = app_module.app.config["SQLALCHEMY_DATABASE_URI"]
    backup_dir = Path(backup_dir)
    backup_dir.mkdir(parents=True, exist_ok=True)
    try:
        os.chmod(backup_dir, 0o700)
    except OSError:
        pass
    stamp = datetime.now().strftime("%Y%m%d_%H%M%S")

    sqlite_path = _sqlite_path_from_uri(db_uri)
    if sqlite_path:
        if not os.path.exists(sqlite_path):
            raise RuntimeError(f"SQLite database file does not exist: {sqlite_path}")
        target = backup_dir / f"owner_setup_{stamp}.db"
        shutil.copy2(sqlite_path, target)
        os.chmod(target, 0o600)
        return str(target)

    if db_uri.startswith(("postgresql://", "postgresql+")):
        pg_dump = shutil.which("pg_dump")
        if not pg_dump:
            raise RuntimeError(
                "pg_dump is not installed. Create a manual Neon backup/snapshot "
                "first, then re-run with --skip-backup."
            )
        parts = urlsplit(db_uri)
        username = parts.username or ""
        password = parts.password or ""
        netloc = parts.hostname or ""
        if ":" in netloc:
            netloc = f"[{netloc}]"
        if parts.port:
            netloc += f":{parts.port}"
        if username:
            netloc = f"{username}@{netloc}"
        safe_uri = urlunsplit(
            (parts.scheme, netloc, parts.path, parts.query, parts.fragment)
        )
        target = backup_dir / f"owner_setup_{stamp}.dump"
        env = os.environ.copy()
        if password:
            env["PGPASSWORD"] = password
        result = subprocess.run(
            [
                pg_dump,
                "--dbname",
                safe_uri,
                "--format=custom",
                "--no-owner",
                "--no-privileges",
                "--file",
                str(target),
            ],
            env=env,
            capture_output=True,
            text=True,
        )
        if result.returncode != 0:
            raise RuntimeError(
                "pg_dump backup failed. Create a manual backup, then re-run "
                "with --skip-backup. Details were not printed to avoid leaking "
                "connection information."
            )
        os.chmod(target, 0o600)
        return str(target)

    raise RuntimeError("Unsupported database URL for backup.")


def _ensure_owner_schema(app_module):
    inspector = inspect(app_module.db.engine)
    tables = set(inspector.get_table_names())
    if "users" not in tables:
        raise RuntimeError(
            "users table is missing. Run: flask db upgrade 0001_multiuser_foundation"
        )
    if "expenses" not in tables:
        raise RuntimeError("expenses table is missing.")
    columns = {col["name"] for col in inspector.get_columns("expenses")}
    if "user_id" not in columns:
        raise RuntimeError(
            "expenses.user_id is missing. Run: flask db upgrade 0001_multiuser_foundation"
        )
    return inspector


def _read_password(update_existing=False):
    password = os.environ.get("OWNER_PASSWORD", "")
    if password:
        return password
    if not sys.stdin.isatty():
        raise RuntimeError(
            "Set OWNER_PASSWORD in the environment or run interactively to enter "
            "the owner password securely."
        )
    prompt = "New owner password: " if update_existing else "Owner password: "
    first = getpass.getpass(prompt)
    second = getpass.getpass("Confirm password: ")
    if first != second:
        raise RuntimeError("Passwords do not match.")
    return first


def _expense_rows(db, where_sql="", params=None):
    """Read legacy expense rows without depending on columns added later.

    manage_owner.py is documented to run between revisions 0001 and 0002, while
    the ORM model reflects the latest schema (for example a later
    expenses.payment_method column). Selecting only the stable legacy columns
    keeps owner backfill working at every intermediate migration revision.
    """
    sql = (
        "SELECT id, user_id, title, amount, category, date, description "
        "FROM expenses"
    )
    if where_sql:
        sql += " WHERE " + where_sql
    sql += " ORDER BY id ASC"
    result = db.session.execute(text(sql), params or {})
    return [dict(row._mapping) for row in result]


def _snapshot_rows(rows):
    return [
        (
            row["id"],
            str(row["date"]),
            Decimal(str(row["amount"])).quantize(Decimal("0.01")),
            row["description"] or "",
        )
        for row in rows
    ]


def _totals(rows):
    total = sum(
        (Decimal(str(row["amount"])).quantize(Decimal("0.01")) for row in rows),
        Decimal("0.00"),
    )
    return len(rows), total


def _table_columns(db, table_name):
    inspector = inspect(db.engine)
    if table_name not in inspector.get_table_names():
        return set()
    return {col["name"] for col in inspector.get_columns(table_name)}


def _find_user_by_email(db, email, user_cols):
    """Fetch a user row using only columns present at the active migration revision."""
    wanted = [
        "id",
        "full_name",
        "email",
        "password_hash",
        "is_active",
        "email_verified",
        "currency",
        "theme",
        "session_version",
    ]
    select_cols = [col for col in wanted if col in user_cols]
    row = db.session.execute(
        text(f"SELECT {', '.join(select_cols)} FROM users WHERE email = :email LIMIT 1"),
        {"email": email},
    ).first()
    return dict(row._mapping) if row is not None else None


def _insert_legacy_safe_user(db, user_cols, values):
    """Insert a user row referencing only columns present in the current schema."""
    filtered = {col: val for col, val in values.items() if col in user_cols}
    cols_sql = ", ".join(filtered.keys())
    params_sql = ", ".join(f":{col}" for col in filtered.keys())
    db.session.execute(
        text(f"INSERT INTO users ({cols_sql}) VALUES ({params_sql})"),
        filtered,
    )
    row = db.session.execute(
        text("SELECT id FROM users WHERE email = :email LIMIT 1"),
        {"email": values["email"]},
    ).first()
    return row[0]


def _update_legacy_safe_user(db, user_cols, user_id, values):
    """Update a user row referencing only columns present in the current schema."""
    filtered = {col: val for col, val in values.items() if col in user_cols}
    if not filtered:
        return
    set_sql = ", ".join(f"{col} = :{col}" for col in filtered.keys())
    params = dict(filtered)
    params["_user_id"] = user_id
    db.session.execute(
        text(f"UPDATE users SET {set_sql} WHERE id = :_user_id"),
        params,
    )


def setup_owner(args):
    app_module = _load_app()
    app = app_module.app
    db = app_module.db
    from app.models import utcnow
    from werkzeug.security import generate_password_hash

    email_raw = args.email or os.environ.get("OWNER_EMAIL", "")
    email, email_error = validate_email(email_raw)
    if email_error:
        raise RuntimeError(f"Owner email is invalid: {email_error}")

    full_name_raw = args.full_name or os.environ.get("OWNER_FULL_NAME", "")
    if not full_name_raw and sys.stdin.isatty():
        full_name_raw = input("Owner full name: ")
    full_name, name_error = validate_full_name(full_name_raw)
    if name_error:
        raise RuntimeError(f"Owner full name is invalid: {name_error}")

    with app.app_context():
        _ensure_owner_schema(app_module)

        if args.assign_legacy:
            if not args.confirm_owner_email:
                raise RuntimeError(
                    "--assign-legacy requires --confirm-owner-email matching the owner email."
                )
            confirmed = normalize_email(args.confirm_owner_email)
            if confirmed != email:
                raise RuntimeError(
                    "--confirm-owner-email does not match the owner email. Refusing to assign legacy data."
                )

        if not args.skip_backup:
            try:
                backup_path = create_backup(app_module, args.backup_dir)
                print(f"Backup created: {backup_path}")
            except RuntimeError as exc:
                raise RuntimeError(
                    f"{exc} Re-run with --skip-backup only after creating a manual backup."
                ) from exc
        else:
            print("Backup skipped by explicit --skip-backup flag.")

        _ensure_owner_schema(app_module)
        user_cols = _table_columns(db, "users")

        admin = _find_user_by_email(db, email, user_cols)
        created_user = False
        password_changed = False
        now = utcnow()
        if admin is None:
            raw_password = _read_password(update_existing=False)
            password_error = validate_password(raw_password, min_length=12)
            if password_error:
                raise RuntimeError(
                    f"Owner password is not strong enough: {password_error}"
                )
            password_hash = generate_password_hash(raw_password, method="scrypt")
            admin_id = _insert_legacy_safe_user(
                db,
                user_cols,
                {
                    "full_name": full_name,
                    "email": email,
                    "password_hash": password_hash,
                    "created_at": now,
                    "updated_at": now,
                    "is_active": True,
                    "email_verified": True,
                    "currency": "INR",
                    "theme": "light",
                    "session_version": 1,
                    "is_guest": False,
                    "onboarding_completed": True,
                },
            )
            admin = {"id": admin_id, "email": email, "full_name": full_name}
            created_user = True
        else:
            updates = {"is_active": True, "email_verified": True, "updated_at": now}
            if args.update_password:
                raw_password = _read_password(update_existing=True)
                password_error = validate_password(raw_password, min_length=12)
                if password_error:
                    raise RuntimeError(
                        f"Owner password is not strong enough: {password_error}"
                    )
                updates["password_hash"] = generate_password_hash(
                    raw_password, method="scrypt"
                )
                password_changed = True
            if args.full_name:
                updates["full_name"] = full_name
            _update_legacy_safe_user(db, user_cols, admin["id"], updates)

        db.session.flush()
        owner_id = admin["id"]
        owner_email = admin["email"]

        assigned_count = 0
        legacy_rows = []
        legacy_snapshot = []
        if args.assign_legacy:
            legacy_rows = _expense_rows(db, "user_id IS NULL")
            legacy_snapshot = _snapshot_rows(legacy_rows)
            legacy_ids = [row[0] for row in legacy_snapshot]
            legacy_count, legacy_total = _totals(legacy_rows)
            if legacy_ids:
                from sqlalchemy import bindparam

                update_stmt = text(
                    "UPDATE expenses SET user_id = :owner_id "
                    "WHERE user_id IS NULL AND id IN :legacy_ids"
                ).bindparams(bindparam("legacy_ids", expanding=True))
                db.session.execute(
                    update_stmt,
                    {"owner_id": owner_id, "legacy_ids": legacy_ids},
                )
                db.session.flush()
                assigned_count = legacy_count

                remaining_null = db.session.execute(
                    text("SELECT COUNT(*) FROM expenses WHERE user_id IS NULL")
                ).scalar()
                if remaining_null:
                    db.session.rollback()
                    raise RuntimeError(
                        f"Verification failed: {remaining_null} unassigned expense rows remain."
                    )

                from sqlalchemy import bindparam as _bindparam

                after_stmt = text(
                    "SELECT id, user_id, title, amount, category, date, description "
                    "FROM expenses WHERE id IN :legacy_ids ORDER BY id ASC"
                ).bindparams(_bindparam("legacy_ids", expanding=True))
                after_rows = [
                    dict(row._mapping)
                    for row in db.session.execute(
                        after_stmt, {"legacy_ids": legacy_ids}
                    )
                ]
                after_snapshot = _snapshot_rows(after_rows)
                after_total = sum(
                    (row[2] for row in after_snapshot), Decimal("0.00")
                )
                if after_snapshot != legacy_snapshot:
                    db.session.rollback()
                    raise RuntimeError(
                        "Verification failed: expense fields changed during owner assignment."
                    )
                if after_total != legacy_total:
                    db.session.rollback()
                    raise RuntimeError(
                        "Verification failed: expense totals changed during owner assignment."
                    )
                if any(row["user_id"] != owner_id for row in after_rows):
                    db.session.rollback()
                    raise RuntimeError(
                        "Verification failed: an assigned expense does not belong to the explicit owner."
                    )

        try:
            db.session.commit()
        except SQLAlchemyError:
            db.session.rollback()
            raise

        owner_rows = _expense_rows(db, "user_id = :owner_id", {"owner_id": owner_id})
        owner_count, owner_total = _totals(owner_rows)
        unassigned_count = db.session.execute(
            text("SELECT COUNT(*) FROM expenses WHERE user_id IS NULL")
        ).scalar()
        total_expenses = db.session.execute(
            text("SELECT COUNT(*) FROM expenses")
        ).scalar()
        all_total = sum(
            (
                Decimal(str(row["amount"])).quantize(Decimal("0.01"))
                for row in _expense_rows(db)
            ),
            Decimal("0.00"),
        )

        print("Owner setup completed successfully.")
        print(f"Owner user id: {owner_id}")
        print(f"Owner email: {owner_email}")
        print(f"Owner account created: {'yes' if created_user else 'no (existing account)'}")
        print(f"Owner password updated: {'yes' if password_changed else 'no'}")
        print(f"Legacy rows assigned this run: {assigned_count}")
        print(f"Unassigned legacy rows remaining: {unassigned_count}")
        print(f"Owner expense count: {owner_count}")
        print(f"Owner expense total: {owner_total:.2f}")
        print(f"All expense count: {total_expenses}")
        print(f"All expense total: {all_total:.2f}")
        if legacy_snapshot:
            print(
                "Verification: PASS (IDs, dates, amounts, descriptions preserved; "
                "all legacy rows assigned to explicit owner)"
            )
        else:
            print("Verification: PASS (no unassigned legacy expenses existed)")


def show_status(args):
    app_module = _load_app()
    app = app_module.app

    with app.app_context():
        inspector = inspect(app_module.db.engine)
        tables = set(inspector.get_table_names())
        print(f"DB backend: {app.config.get('DB_BACKEND_LABEL')}")
        print(f"Tables present: {', '.join(sorted(tables))}")
        if "expenses" in tables:
            cols = {col["name"] for col in inspector.get_columns("expenses")}
            print(f"expenses.user_id column present: {'yes' if 'user_id' in cols else 'no'}")
        if "alembic_version" in tables:
            revision = app_module.db.session.execute(
                text("SELECT version_num FROM alembic_version")
            ).scalar()
            print(f"Migration revision: {revision}")
        if "users" in tables:
            user_count = app_module.db.session.execute(
                text("SELECT COUNT(*) FROM users")
            ).scalar()
            print(f"User count: {int(user_count or 0)}")
        if "expenses" in tables:
            cols = {col["name"] for col in inspector.get_columns("expenses")}
            if "user_id" in cols:
                unassigned = app_module.db.session.execute(
                    text("SELECT COUNT(*) FROM expenses WHERE user_id IS NULL")
                ).scalar()
                print(f"Unassigned legacy expenses: {int(unassigned or 0)}")
                rows = app_module.db.session.execute(
                    text(
                        "SELECT users.email AS email, COUNT(expenses.id) AS count, "
                        "COALESCE(SUM(expenses.amount), 0) AS total "
                        "FROM users LEFT JOIN expenses ON expenses.user_id = users.id "
                        "GROUP BY users.id, users.email ORDER BY users.email"
                    )
                ).all()
                for email, count, total in rows:
                    print(
                        f"  {email}: {int(count)} expense(s), total {Decimal(str(total)):.2f}"
                    )
            else:
                print("Unassigned legacy expenses: schema not migrated yet")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    subparsers = parser.add_subparsers(dest="command")

    setup_parser = subparsers.add_parser("setup", help="Create/verify owner and assign legacy expenses")
    setup_parser.add_argument("--email", default="", help="Owner email (or OWNER_EMAIL env)")
    setup_parser.add_argument("--full-name", default="", help="Owner full name (or OWNER_FULL_NAME env)")
    setup_parser.add_argument("--assign-legacy", action="store_true", help="Assign unowned legacy expenses to this owner")
    setup_parser.add_argument("--confirm-owner-email", default="", help="Explicit confirmation matching owner email")
    setup_parser.add_argument("--update-password", action="store_true", help="Update existing owner's password")
    setup_parser.add_argument("--skip-backup", action="store_true", help="Skip automatic pre-change backup")
    setup_parser.add_argument("--backup-dir", default=str(ROOT / "backups"), help="Backup directory")
    setup_parser.set_defaults(func=setup_owner)

    status_parser = subparsers.add_parser("status", help="Show migration/owner assignment status")
    status_parser.set_defaults(func=show_status)

    args = parser.parse_args()
    if not args.command:
        parser.print_help()
        return 1
    try:
        args.func(args)
    except RuntimeError as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
