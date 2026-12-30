"""Safe, idempotent migration script from local SQLite (expenses.db) to PostgreSQL.

- Creates a timestamped backup of expenses.db before reading it.
- Reads rows from expenses.db read-only and never modifies or deletes it.
- Creates the PostgreSQL `expenses` table if it does not exist yet.
- Preserves original IDs, amounts, categories, dates, descriptions and
  created_at timestamps.
- Skips exact duplicates on repeated execution (idempotent).
- Detects ID conflicts without overwriting PostgreSQL records and rolls back
  the entire data migration so conflicts can be reviewed safely.
- Resets the PostgreSQL id sequence after migration.
- Verifies migrated records and totals before reporting success.
- Never prints or exposes DATABASE_URL credentials in logs or errors.
"""

import os
import re
import shutil
import sqlite3
from datetime import date, datetime, timezone
from dotenv import load_dotenv
from sqlalchemy import create_engine, inspect, text
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.utils.database import BASE_DIR, DEFAULT_SQLITE_PATH, normalize_database_url
from app.models import Expense

BACKUP_DIR = os.path.join(BASE_DIR, "backups")
_SEQUENCE_NAME_RE = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*(\.[A-Za-z_][A-Za-z0-9_]*)?$")


class MigrationConflictError(Exception):
    """Raised when one or more SQLite rows conflict with existing PostgreSQL IDs."""

    def __init__(self, conflicts):
        self.conflicts = conflicts
        super().__init__(f"{len(conflicts)} ID conflict(s) detected")


class MigrationVerificationError(Exception):
    """Raised when post-migration verification does not match the SQLite source."""


def _parse_sqlite_date(value):
    """Convert a SQLite date value into a Python `date` object."""
    if isinstance(value, date) and not isinstance(value, datetime):
        return value
    return date.fromisoformat(str(value)[:10])


def _parse_sqlite_datetime(value):
    """Convert a SQLite datetime string/value into a naive UTC datetime.

    The `created_at` column is PostgreSQL `TIMESTAMP WITHOUT TIME ZONE`, so
    storing naive UTC values preserves the exact timestamp stored in SQLite.
    """
    if isinstance(value, datetime):
        parsed = value
    elif not value:
        return datetime.now(timezone.utc).replace(tzinfo=None)
    else:
        try:
            parsed = datetime.fromisoformat(str(value))
        except ValueError:
            return datetime.now(timezone.utc).replace(tzinfo=None)

    if parsed.tzinfo is not None:
        parsed = parsed.astimezone(timezone.utc).replace(tzinfo=None)
    return parsed


def _normalize_amount(value):
    return round(float(value or 0.0), 2)


def _content_key(title, amount, category, exp_date, description):
    """Normalized content key used to detect duplicates already in PostgreSQL."""
    return (
        (title or "").strip(),
        _normalize_amount(amount),
        (category or "").strip(),
        exp_date,
        (description or "").strip(),
    )


def _row_fingerprint(item):
    """Full identity fingerprint including created_at for exact record checks."""
    return _content_key(
        item["title"],
        item["amount"],
        item["category"],
        item["date"],
        item["description"],
    ) + (
        _parse_sqlite_datetime(item["created_at"]).isoformat(),
    )


def _expense_fingerprint(expense):
    return _row_fingerprint(
        {
            "title": expense.title,
            "amount": expense.amount,
            "category": expense.category,
            "date": expense.date,
            "description": expense.description,
            "created_at": expense.created_at,
        }
    )


def create_sqlite_backup(sqlite_path, backup_dir=BACKUP_DIR):
    """Create a timestamped copy of the SQLite database and return its path."""
    if not os.path.exists(sqlite_path):
        raise FileNotFoundError(f"SQLite database not found at: {sqlite_path}")

    os.makedirs(backup_dir, exist_ok=True)
    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    base_name = os.path.splitext(os.path.basename(sqlite_path))[0]
    backup_path = os.path.join(backup_dir, f"{base_name}_{timestamp}.db")
    counter = 1
    while os.path.exists(backup_path):
        backup_path = os.path.join(backup_dir, f"{base_name}_{timestamp}_{counter}.db")
        counter += 1

    # copy2 only reads the source file; the original SQLite DB is never altered.
    shutil.copy2(sqlite_path, backup_path)
    return backup_path


def read_sqlite_expenses(sqlite_path):
    """Read all expense rows from the local SQLite database read-only."""
    if not os.path.exists(sqlite_path):
        raise FileNotFoundError(f"SQLite database not found at: {sqlite_path}")

    conn = sqlite3.connect(f"file:{sqlite_path}?mode=ro", uri=True)
    conn.row_factory = sqlite3.Row
    try:
        cursor = conn.execute(
            "SELECT id, title, amount, category, date, description, created_at "
            "FROM expenses ORDER BY id ASC"
        )
        rows = cursor.fetchall()
    finally:
        conn.close()

    return [
        {
            "id": int(row["id"]),
            "title": row["title"],
            "amount": _normalize_amount(row["amount"]),
            "category": row["category"],
            "date": _parse_sqlite_date(row["date"]),
            "description": row["description"] or "",
            "created_at": _parse_sqlite_datetime(row["created_at"]),
        }
        for row in rows
    ]


def get_sqlite_summary(sqlite_path):
    """Return a credential-free summary of the SQLite expenses table."""
    if not os.path.exists(sqlite_path):
        raise FileNotFoundError(f"SQLite database not found at: {sqlite_path}")

    conn = sqlite3.connect(f"file:{sqlite_path}?mode=ro", uri=True)
    try:
        columns = [row[1] for row in conn.execute("PRAGMA table_info(expenses)")]
        count, total = conn.execute(
            "SELECT COUNT(*), COALESCE(SUM(amount), 0) FROM expenses"
        ).fetchone()
    finally:
        conn.close()
    return {"columns": columns, "count": int(count), "total": round(float(total), 2)}


def get_postgres_summary(engine):
    """Return a credential-free summary of the PostgreSQL expenses table."""
    inspector = inspect(engine)
    if "expenses" not in inspector.get_table_names():
        return {"exists": False, "columns": [], "count": 0, "total": 0.0}

    columns = [column["name"] for column in inspector.get_columns("expenses")]
    with engine.connect() as conn:
        count, total = conn.execute(
            text("SELECT COUNT(*), COALESCE(SUM(amount), 0) FROM expenses")
        ).one()
    return {
        "exists": True,
        "columns": columns,
        "count": int(count),
        "total": round(float(total), 2),
    }


def _describe_differences(existing, source):
    differences = []
    if (existing.title or "") != (source["title"] or ""):
        differences.append("title")
    if _normalize_amount(existing.amount) != source["amount"]:
        differences.append("amount")
    if (existing.category or "") != (source["category"] or ""):
        differences.append("category")
    if existing.date != source["date"]:
        differences.append("date")
    if (existing.description or "") != (source["description"] or ""):
        differences.append("description")
    if _parse_sqlite_datetime(existing.created_at) != source["created_at"]:
        differences.append("created_at")
    return differences


def _reset_postgres_sequence(engine):
    """Advance the expenses id sequence past the current maximum ID."""
    with engine.begin() as conn:
        max_id = conn.execute(text("SELECT COALESCE(MAX(id), 0) FROM expenses")).scalar()
        sequence_name = conn.execute(
            text("SELECT pg_get_serial_sequence('expenses', 'id')")
        ).scalar()
        if not sequence_name:
            raise MigrationVerificationError(
                "Could not find the PostgreSQL id sequence for expenses.id"
            )
        if not _SEQUENCE_NAME_RE.match(sequence_name):
            raise MigrationVerificationError("Unexpected PostgreSQL sequence name format")
        if max_id and int(max_id) > 0:
            conn.execute(
                text("SELECT setval(:seq, :value, true)"),
                {"seq": sequence_name, "value": int(max_id)},
            )
        else:
            conn.execute(
                text("SELECT setval(:seq, 1, false)"),
                {"seq": sequence_name},
            )
    return sequence_name, int(max_id or 0)


def _verify_migration(engine, source_rows, skipped_source_ids):
    """Confirm every source row is represented in PostgreSQL and totals match."""
    source_total = round(sum(row["amount"] for row in source_rows), 2)
    with Session(engine) as session:
        target_rows = session.query(Expense).order_by(Expense.id.asc()).all()

    target_by_id = {row.id: row for row in target_rows}
    target_content = {
        _content_key(
            row.title, row.amount, row.category, row.date, row.description
        )
        for row in target_rows
    }

    verified = 0
    missing = []
    mismatched = []
    for row in source_rows:
        source_fp = _row_fingerprint(row)
        existing = target_by_id.get(row["id"])
        if existing is not None:
            if _expense_fingerprint(existing) == source_fp:
                verified += 1
            else:
                mismatched.append(row["id"])
            continue
        if row["id"] in skipped_source_ids:
            content_key = _content_key(
                row["title"],
                row["amount"],
                row["category"],
                row["date"],
                row["description"],
            )
            if content_key in target_content:
                verified += 1
                continue
        missing.append(row["id"])

    if missing or mismatched:
        raise MigrationVerificationError(
            f"Verification failed (missing IDs: {missing}, mismatched IDs: {mismatched})"
        )

    target_total = round(sum(_normalize_amount(row.amount) for row in target_rows), 2)
    if verified != len(source_rows):
        raise MigrationVerificationError(
            f"Only {verified}/{len(source_rows)} SQLite records were verified"
        )
    if target_total < source_total - 0.001:
        raise MigrationVerificationError(
            f"PostgreSQL total ({target_total}) is less than SQLite total ({source_total})"
        )

    return {
        "verified_count": verified,
        "source_count": len(source_rows),
        "source_total": source_total,
        "target_count": len(target_rows),
        "target_total": target_total,
    }


def migrate_expenses(sqlite_path, target_db_url, backup_dir=BACKUP_DIR):
    """Copy expenses from `sqlite_path` into `target_db_url` safely.

    Returns a result dictionary containing counts, totals, backup path and
    sequence details. Raises MigrationConflictError without modifying existing
    PostgreSQL rows if any ID conflicts are detected.
    """
    source_rows = read_sqlite_expenses(sqlite_path)
    backup_path = create_sqlite_backup(sqlite_path, backup_dir)
    normalized_url = normalize_database_url(target_db_url)

    engine_kwargs = {}
    if normalized_url.startswith(("postgresql://", "postgresql+")):
        engine_kwargs = {
            "pool_pre_ping": True,
            "connect_args": {"connect_timeout": 10},
        }

    engine = create_engine(normalized_url, **engine_kwargs)
    skipped_source_ids = set()
    try:
        # Create the table/indexes only if missing; never drops or truncates.
        with engine.begin() as conn:
            Expense.__table__.create(bind=conn, checkfirst=True)

        with Session(engine) as session:
            try:
                existing_rows = session.query(Expense).order_by(Expense.id.asc()).all()
                existing_by_id = {row.id: row for row in existing_rows}
                existing_content = {}
                for row in existing_rows:
                    key = _content_key(
                        row.title,
                        row.amount,
                        row.category,
                        row.date,
                        row.description,
                    )
                    existing_content.setdefault(key, []).append(row)

                migrated_count = 0
                skipped_count = 0
                conflicts = []

                for item in source_rows:
                    source_id = item["id"]
                    existing = existing_by_id.get(source_id)
                    if existing is not None:
                        if _expense_fingerprint(existing) == _row_fingerprint(item):
                            skipped_count += 1
                            skipped_source_ids.add(source_id)
                            continue
                        conflicts.append(
                            {
                                "id": source_id,
                                "differing_fields": _describe_differences(existing, item),
                            }
                        )
                        continue

                    content_key = _content_key(
                        item["title"],
                        item["amount"],
                        item["category"],
                        item["date"],
                        item["description"],
                    )
                    if existing_content.get(content_key):
                        # Identical record already exists under a different ID
                        # (e.g. from an older migration run); do not duplicate it.
                        skipped_count += 1
                        skipped_source_ids.add(source_id)
                        continue

                    new_expense = Expense(
                        id=source_id,
                        title=item["title"],
                        amount=item["amount"],
                        category=item["category"],
                        date=item["date"],
                        description=item["description"],
                        created_at=item["created_at"],
                    )
                    session.add(new_expense)
                    existing_by_id[source_id] = new_expense
                    migrated_count += 1

                if conflicts:
                    session.rollback()
                    raise MigrationConflictError(conflicts)

                session.commit()
            except Exception:
                session.rollback()
                raise

        sequence_name, max_id = _reset_postgres_sequence(engine)
        verification = _verify_migration(engine, source_rows, skipped_source_ids)

        return {
            "backup_path": backup_path,
            "migrated": migrated_count,
            "skipped": skipped_count,
            "sequence_name": sequence_name,
            "sequence_max_id": max_id,
            **verification,
        }
    finally:
        engine.dispose()


def main():
    """CLI entry point to migrate local expenses.db to Neon PostgreSQL."""
    load_dotenv()
    raw_database_url = os.environ.get("DATABASE_URL", "").strip()

    if not raw_database_url:
        print(
            "Error: DATABASE_URL is not set. Add your Neon PostgreSQL connection "
            "string to your .env file before running this migration."
        )
        raise SystemExit(1)

    normalized_url = normalize_database_url(raw_database_url)
    if not normalized_url.startswith(("postgresql://", "postgresql+")):
        print(
            "Error: DATABASE_URL does not point to PostgreSQL. "
            "Migration cancelled."
        )
        raise SystemExit(1)

    try:
        sqlite_info = get_sqlite_summary(DEFAULT_SQLITE_PATH)
    except FileNotFoundError as exc:
        print(f"Error: {exc}")
        raise SystemExit(1)

    print(
        "SQLite schema: expenses("
        + ", ".join(sqlite_info["columns"])
        + f") -- {sqlite_info['count']} record(s), total amount {sqlite_info['total']:.2f}"
    )

    try:
        inspect_engine = create_engine(
            normalized_url,
            pool_pre_ping=True,
            connect_args={"connect_timeout": 10},
        )
        try:
            pg_before = get_postgres_summary(inspect_engine)
        finally:
            inspect_engine.dispose()
    except SQLAlchemyError:
        print(
            "Error: Could not connect to PostgreSQL. Verify your Neon DATABASE_URL, "
            "SSL mode, and network access."
        )
        raise SystemExit(1)

    if pg_before["exists"]:
        print(
            "PostgreSQL schema: expenses("
            + ", ".join(pg_before["columns"])
            + f") -- {pg_before['count']} record(s), total amount {pg_before['total']:.2f}"
        )
    else:
        print("PostgreSQL schema: expenses table does not exist yet (will be created).")

    try:
        result = migrate_expenses(DEFAULT_SQLITE_PATH, normalized_url)
    except FileNotFoundError as exc:
        print(f"Error: {exc}")
        raise SystemExit(1)
    except MigrationConflictError as exc:
        print(
            "Error: Migration stopped and rolled back due to ID conflict(s) between "
            "SQLite and PostgreSQL. Existing PostgreSQL records were NOT overwritten."
        )
        for conflict in exc.conflicts:
            print(
                f"  - ID {conflict['id']} differs in: "
                + ", ".join(conflict["differing_fields"])
            )
        raise SystemExit(2)
    except MigrationVerificationError as exc:
        print(f"Error: Migration verification failed: {exc}")
        raise SystemExit(3)
    except SQLAlchemyError:
        print(
            "Error: Database migration failed due to a connection or query error. "
            "All changes were rolled back. Verify your Neon DATABASE_URL, SSL mode, "
            "and network access."
        )
        raise SystemExit(1)

    print(f"Backup created: {result['backup_path']}")
    print(
        f"Migration complete: {result['migrated']} new expense(s) copied, "
        f"{result['skipped']} duplicate(s) skipped."
    )
    print(
        f"Verification: {result['verified_count']}/{result['source_count']} SQLite "
        f"record(s) verified in PostgreSQL. SQLite total {result['source_total']:.2f}; "
        f"PostgreSQL count {result['target_count']}, total {result['target_total']:.2f}."
    )
    print(
        f"Sequence {result['sequence_name']} reset to max ID {result['sequence_max_id']}."
    )
    print("Original SQLite file (expenses.db) was preserved.")


if __name__ == "__main__":
    main()
