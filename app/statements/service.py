"""Bank statement preview, duplicate/transfer detection, and atomic import service."""

import hashlib
from decimal import Decimal
from typing import List, Optional

from sqlalchemy.exc import SQLAlchemyError

from app.ai.category_engine import suggest_category, suggest_income_category
from app.utils.database import db
from app.models import (
    CATEGORIES,
    INCOME_CATEGORIES,
    Expense,
    Income,
    StatementImport,
    StatementTransaction,
    utcnow,
)
from app.statements.parser import StatementParseError, parse_statement_bytes

MAX_STATEMENT_BYTES = 10 * 1024 * 1024
MAX_STATEMENT_PDF_BYTES = 15 * 1024 * 1024


class StatementServiceError(Exception):
    def __init__(self, message: str, status_code: int = 400):
        super().__init__(message)
        self.message = message
        self.status_code = status_code


def _sanitize_name(raw_name: str) -> str:
    return (raw_name or "statement").replace("\\", "/").split("/")[-1][:180]


def serialize_import(imp: StatementImport, include_rows: bool = False) -> dict:
    data = {
        "id": imp.id,
        "filename": imp.filename,
        "file_type": imp.file_type,
        "bank_format": imp.bank_format,
        "status": imp.status,
        "row_count": imp.row_count,
        "imported_count": imp.imported_count,
        "skipped_count": imp.skipped_count,
        "imported_at": imp.imported_at.isoformat() if imp.imported_at else None,
        "created_at": imp.created_at.isoformat() if imp.created_at else None,
    }
    if include_rows:
        data["transactions"] = [
            {
                "id": tx.id,
                "tx_date": tx.tx_date.isoformat(),
                "description": tx.description,
                "debit": f"{tx.debit:.2f}" if tx.debit is not None else "",
                "credit": f"{tx.credit:.2f}" if tx.credit is not None else "",
                "balance": f"{tx.balance:.2f}" if tx.balance is not None else "",
                "reference": tx.reference,
                "tx_type": tx.tx_type,
                "category": tx.category,
                "is_duplicate": bool(tx.is_duplicate),
                "duplicate_reason": tx.duplicate_reason,
                "is_internal_transfer": bool(tx.is_internal_transfer),
                "selected": bool(tx.selected),
                "created_expense_id": tx.created_expense_id,
                "created_income_id": tx.created_income_id,
            }
            for tx in imp.transactions
        ]
    return data


def create_statement_preview(user_id: int, file_storage) -> StatementImport:
    if file_storage is None or not getattr(file_storage, "filename", ""):
        raise StatementServiceError("Please choose a CSV or PDF bank statement file.")

    filename = _sanitize_name(file_storage.filename)
    is_pdf = filename.lower().endswith(".pdf")
    limit = MAX_STATEMENT_PDF_BYTES if is_pdf else MAX_STATEMENT_BYTES
    data = file_storage.stream.read(limit + 1)
    if len(data) > limit:
        raise StatementServiceError(
            f"Statement exceeds the {limit // (1024 * 1024)} MB upload limit.", 413
        )

    try:
        rows, file_type, bank_format = parse_statement_bytes(data, filename)
    except StatementParseError as exc:
        raise StatementServiceError(str(exc), 400) from exc

    digest = hashlib.sha256(data).hexdigest()

    # Load existing user expenses/incomes inside statement date window for dedupe.
    min_date = min(r.tx_date for r in rows)
    max_date = max(r.tx_date for r in rows)
    existing_exp = {
        (e.date, round(float(e.amount or 0), 2), (e.title or "").lower()[:20])
        for e in Expense.query.filter(
            Expense.user_id == user_id,
            Expense.date >= min_date,
            Expense.date <= max_date,
        ).all()
    }
    existing_exp_amt = {
        (e.date, round(float(e.amount or 0), 2))
        for e in Expense.query.filter(
            Expense.user_id == user_id,
            Expense.date >= min_date,
            Expense.date <= max_date,
        ).all()
    }
    existing_inc_amt = {
        (i.income_date, round(float(i.amount or 0), 2))
        for i in Income.query.filter(
            Income.user_id == user_id,
            Income.income_date >= min_date,
            Income.income_date <= max_date,
        ).all()
    }

    seen_in_file = set()
    imp = StatementImport(
        user_id=user_id,
        filename=filename,
        file_type=file_type,
        bank_format=bank_format,
        sha256_hash=digest,
        status="preview",
        row_count=len(rows),
    )
    try:
        db.session.add(imp)
        db.session.flush()
        for idx, row in enumerate(rows):
            if row.is_internal_transfer:
                tx_type = "transfer"
                category = "Others"
            elif row.credit is not None and (row.debit is None or row.credit > row.debit):
                tx_type = "income"
                category = suggest_income_category(row.description)
            else:
                tx_type = "expense"
                category, _ = suggest_category(user_id, row.description)

            amt = float(row.credit if tx_type == "income" else (row.debit or row.credit or Decimal("0.00")))
            amt_key = (row.tx_date, round(amt, 2))
            file_key = (row.tx_date, round(amt, 2), row.description.lower()[:40], row.reference)

            is_dup = False
            dup_reason = ""
            if file_key in seen_in_file:
                is_dup = True
                dup_reason = "Duplicate row inside statement"
            elif tx_type == "expense" and (
                (row.tx_date, round(amt, 2), row.description.lower()[:20]) in existing_exp
                or amt_key in existing_exp_amt
            ):
                is_dup = True
                dup_reason = "Matches existing expense on same date & amount"
            elif tx_type == "income" and amt_key in existing_inc_amt:
                is_dup = True
                dup_reason = "Matches existing income on same date & amount"
            seen_in_file.add(file_key)

            selected = not is_dup and not row.is_internal_transfer
            db.session.add(
                StatementTransaction(
                    import_id=imp.id,
                    user_id=user_id,
                    tx_date=row.tx_date,
                    description=row.description,
                    debit=row.debit,
                    credit=row.credit,
                    balance=row.balance,
                    reference=row.reference,
                    tx_type=tx_type,
                    category=category,
                    is_duplicate=is_dup,
                    duplicate_reason=dup_reason,
                    is_internal_transfer=row.is_internal_transfer,
                    selected=selected,
                    sort_order=idx,
                )
            )
        db.session.commit()
    except SQLAlchemyError as exc:
        db.session.rollback()
        raise StatementServiceError("Could not save statement preview.", 500) from exc
    return imp


def confirm_statement_import(user_id: int, imp: StatementImport, edits: Optional[list] = None) -> StatementImport:
    """Atomically import selected transactions into Expense/Income tables."""
    if imp.status == "imported":
        raise StatementServiceError("This statement has already been imported.", 409)
    if imp.status == "discarded":
        raise StatementServiceError("Discarded statements cannot be imported.", 409)

    edit_map = {}
    for entry in (edits or []):
        if isinstance(entry, dict) and entry.get("id") is not None:
            try:
                edit_map[int(entry["id"])] = entry
            except (TypeError, ValueError):
                continue

    imported = 0
    skipped = 0
    try:
        for tx in imp.transactions:
            override = edit_map.get(tx.id)
            if override:
                if "selected" in override:
                    tx.selected = bool(override["selected"])
                if override.get("description"):
                    tx.description = " ".join(str(override["description"]).split())[:255]
                if override.get("tx_type") in {"expense", "income", "transfer"}:
                    tx.tx_type = override["tx_type"]
                if override.get("category"):
                    tx.category = str(override["category"]).strip()[:50]

            if not tx.selected or tx.tx_type == "transfer":
                skipped += 1
                continue

            if tx.tx_type == "income":
                amt = tx.credit or tx.debit
                if not amt or amt <= 0:
                    skipped += 1
                    continue
                cat = tx.category if tx.category in INCOME_CATEGORIES else "Other"
                inc = Income(
                    user_id=user_id,
                    title=tx.description[:120] or "Bank Credit",
                    category=cat,
                    amount=amt,
                    income_date=tx.tx_date,
                    payment_method="Bank Transfer",
                    income_status="received",
                    description=f"Ref: {tx.reference}" if tx.reference else "Imported from bank statement",
                )
                db.session.add(inc)
                db.session.flush()
                tx.created_income_id = inc.id
                imported += 1
            else:
                amt = tx.debit or tx.credit
                if not amt or amt <= 0:
                    skipped += 1
                    continue
                cat = tx.category if tx.category in CATEGORIES else "Others"
                exp = Expense(
                    user_id=user_id,
                    title=tx.description[:120] or "Bank Debit",
                    amount=float(amt),
                    category=cat,
                    date=tx.tx_date,
                    payment_method="Bank Transfer",
                    description=f"Ref: {tx.reference}" if tx.reference else "Imported from bank statement",
                )
                db.session.add(exp)
                db.session.flush()
                tx.created_expense_id = exp.id
                imported += 1

        imp.status = "imported"
        imp.imported_count = imported
        imp.skipped_count = skipped
        imp.imported_at = utcnow()
        db.session.commit()
    except SQLAlchemyError as exc:
        db.session.rollback()
        raise StatementServiceError("Atomic import failed; all changes were rolled back.", 500) from exc
    return imp
