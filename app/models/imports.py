"""Receipt OCR, bank statement import, and recurring decision ORM models."""

from decimal import Decimal

from app.extensions import db
from app.models.constants import (
    RECEIPT_OCR_LANGUAGES,
    RECEIPT_PREPROCESSING_PROFILES,
    RECEIPT_STATUSES,
    utcnow,
)

class ReceiptScan(db.Model):
    """Scanned receipt metadata, OCR output and parsed expense preview."""

    __tablename__ = "receipt_scans"
    __table_args__ = (
        db.CheckConstraint(
            "status IN ('pending','parsed','confirmed','discarded','failed')",
            name="ck_receipt_scans_status",
        ),
        db.Index("ix_receipt_scans_user_created", "user_id", "created_at"),
        db.Index("ix_receipt_scans_user_status", "user_id", "status"),
        db.Index("ix_receipt_scans_user_hash", "user_id", "sha256_hash"),
    )

    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(
        db.Integer,
        db.ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    expense_id = db.Column(
        db.Integer,
        db.ForeignKey("expenses.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )
    original_filename = db.Column(db.String(255), nullable=False, default="receipt")
    stored_filename = db.Column(db.String(120), nullable=True, unique=True)
    content_type = db.Column(
        db.String(80), nullable=False, default="application/octet-stream"
    )
    file_size = db.Column(db.Integer, nullable=False, default=0)
    sha256_hash = db.Column(db.String(64), nullable=False, default="")
    image_width = db.Column(db.Integer, nullable=True)
    image_height = db.Column(db.Integer, nullable=True)
    page_count = db.Column(db.Integer, nullable=False, default=1)
    status = db.Column(db.String(24), nullable=False, default="parsed")
    ocr_engine = db.Column(db.String(40), nullable=False, default="tesseract")
    ocr_language = db.Column(db.String(24), nullable=False, default="eng")
    preprocessing_profile = db.Column(db.String(40), nullable=False, default="auto")
    raw_text = db.Column(db.Text, nullable=False, default="")
    parsed_merchant = db.Column(db.String(160), nullable=False, default="")
    parsed_date = db.Column(db.Date, nullable=True)
    parsed_total = db.Column(db.Numeric(14, 2), nullable=True)
    parsed_subtotal = db.Column(db.Numeric(14, 2), nullable=True)
    parsed_tax = db.Column(db.Numeric(14, 2), nullable=True)
    parsed_discount = db.Column(db.Numeric(14, 2), nullable=True)
    parsed_currency = db.Column(db.String(3), nullable=False, default="INR")
    parsed_payment_method = db.Column(db.String(40), nullable=False, default="")
    parsed_invoice_number = db.Column(db.String(80), nullable=False, default="")
    parsed_category = db.Column(db.String(50), nullable=False, default="Others")
    category_source = db.Column(db.String(30), nullable=False, default="fallback")
    confidence_score = db.Column(
        db.Numeric(5, 2), nullable=False, default=Decimal("0.00")
    )
    field_confidence_json = db.Column(db.Text, nullable=False, default="{}")
    warnings_json = db.Column(db.Text, nullable=False, default="[]")
    duplicate_of_scan_id = db.Column(
        db.Integer,
        db.ForeignKey("receipt_scans.id", ondelete="SET NULL"),
        nullable=True,
    )
    duplicate_expense_id = db.Column(
        db.Integer,
        db.ForeignKey("expenses.id", ondelete="SET NULL"),
        nullable=True,
    )
    processing_ms = db.Column(db.Integer, nullable=False, default=0)
    error_message = db.Column(db.String(300), nullable=False, default="")
    confirmed_at = db.Column(db.DateTime, nullable=True)
    created_at = db.Column(db.DateTime, nullable=False, default=utcnow)
    updated_at = db.Column(
        db.DateTime, nullable=False, default=utcnow, onupdate=utcnow
    )

    user = db.relationship("User", back_populates="receipt_scans")
    expense = db.relationship("Expense", foreign_keys=[expense_id])
    duplicate_expense = db.relationship(
        "Expense", foreign_keys=[duplicate_expense_id]
    )
    line_items = db.relationship(
        "ReceiptLineItem",
        back_populates="scan",
        order_by="ReceiptLineItem.sort_order",
        cascade="all, delete-orphan",
        passive_deletes=True,
    )


class ReceiptLineItem(db.Model):
    """Extracted line item associated with a ReceiptScan."""

    __tablename__ = "receipt_line_items"
    __table_args__ = (
        db.Index("ix_receipt_line_items_scan_order", "scan_id", "sort_order"),
    )

    id = db.Column(db.Integer, primary_key=True)
    scan_id = db.Column(
        db.Integer,
        db.ForeignKey("receipt_scans.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    user_id = db.Column(
        db.Integer,
        db.ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    description = db.Column(db.String(200), nullable=False, default="")
    quantity = db.Column(db.Numeric(10, 3), nullable=True)
    unit_price = db.Column(db.Numeric(14, 2), nullable=True)
    amount = db.Column(db.Numeric(14, 2), nullable=True)
    sort_order = db.Column(db.Integer, nullable=False, default=0)

    scan = db.relationship("ReceiptScan", back_populates="line_items")


class StatementImport(db.Model):
    """Bank statement CSV/PDF upload and import preview metadata."""

    __tablename__ = "statement_imports"
    __table_args__ = (
        db.CheckConstraint(
            "status IN ('preview','imported','discarded')",
            name="ck_statement_imports_status",
        ),
        db.Index("ix_statement_imports_user_created", "user_id", "created_at"),
        db.Index("ix_statement_imports_user_hash", "user_id", "sha256_hash"),
    )

    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(
        db.Integer,
        db.ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    filename = db.Column(db.String(255), nullable=False, default="statement")
    file_type = db.Column(db.String(12), nullable=False, default="csv")
    bank_format = db.Column(db.String(24), nullable=False, default="generic")
    sha256_hash = db.Column(db.String(64), nullable=False, default="")
    status = db.Column(db.String(20), nullable=False, default="preview")
    row_count = db.Column(db.Integer, nullable=False, default=0)
    imported_count = db.Column(db.Integer, nullable=False, default=0)
    skipped_count = db.Column(db.Integer, nullable=False, default=0)
    imported_at = db.Column(db.DateTime, nullable=True)
    created_at = db.Column(db.DateTime, nullable=False, default=utcnow)

    transactions = db.relationship(
        "StatementTransaction",
        back_populates="statement_import",
        order_by="StatementTransaction.sort_order",
        cascade="all, delete-orphan",
        passive_deletes=True,
    )


class StatementTransaction(db.Model):
    """Parsed bank statement row awaiting user review or already imported."""

    __tablename__ = "statement_transactions"
    __table_args__ = (
        db.CheckConstraint(
            "tx_type IN ('expense','income','transfer')",
            name="ck_statement_tx_type",
        ),
        db.Index("ix_statement_tx_import_order", "import_id", "sort_order"),
    )

    id = db.Column(db.Integer, primary_key=True)
    import_id = db.Column(
        db.Integer,
        db.ForeignKey("statement_imports.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    user_id = db.Column(
        db.Integer,
        db.ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    tx_date = db.Column(db.Date, nullable=False)
    description = db.Column(db.String(255), nullable=False, default="")
    debit = db.Column(db.Numeric(14, 2), nullable=True)
    credit = db.Column(db.Numeric(14, 2), nullable=True)
    balance = db.Column(db.Numeric(14, 2), nullable=True)
    reference = db.Column(db.String(100), nullable=False, default="")
    tx_type = db.Column(db.String(16), nullable=False, default="expense")
    category = db.Column(db.String(50), nullable=False, default="Others")
    is_duplicate = db.Column(db.Boolean, nullable=False, default=False)
    duplicate_reason = db.Column(db.String(160), nullable=False, default="")
    is_internal_transfer = db.Column(db.Boolean, nullable=False, default=False)
    selected = db.Column(db.Boolean, nullable=False, default=True)
    created_expense_id = db.Column(
        db.Integer,
        db.ForeignKey("expenses.id", ondelete="SET NULL"),
        nullable=True,
    )
    created_income_id = db.Column(
        db.Integer,
        db.ForeignKey("incomes.id", ondelete="SET NULL"),
        nullable=True,
    )
    sort_order = db.Column(db.Integer, nullable=False, default=0)

    statement_import = db.relationship("StatementImport", back_populates="transactions")


class RecurringDecision(db.Model):
    """User confirmation or dismissal for detected recurring expenses."""

    __tablename__ = "recurring_decisions"
    __table_args__ = (
        db.UniqueConstraint("user_id", "pattern_key", name="uq_recurring_user_pattern"),
        db.CheckConstraint(
            "status IN ('confirmed','dismissed')",
            name="ck_recurring_decision_status",
        ),
        db.Index("ix_recurring_decisions_user_status", "user_id", "status"),
    )

    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(
        db.Integer,
        db.ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    pattern_key = db.Column(db.String(120), nullable=False)
    title = db.Column(db.String(160), nullable=False, default="")
    status = db.Column(db.String(20), nullable=False, default="confirmed")
    amount = db.Column(db.Numeric(14, 2), nullable=False, default=Decimal("0.00"))
    frequency = db.Column(db.String(20), nullable=False, default="monthly")
    category = db.Column(db.String(50), nullable=False, default="Bills")
    next_due_date = db.Column(db.Date, nullable=True)
    reminder_id = db.Column(
        db.Integer,
        db.ForeignKey("reminders.id", ondelete="SET NULL"),
        nullable=True,
    )
    created_at = db.Column(db.DateTime, nullable=False, default=utcnow)
    updated_at = db.Column(
        db.DateTime, nullable=False, default=utcnow, onupdate=utcnow
    )
