"""Phase 12: Bank statement import and recurring transaction decisions.

Revision ID: 0009_phase12_final
Revises: 0008_phase11_receipts
Create Date: 2026-12-30
"""

from alembic import op
import sqlalchemy as sa

revision = "0009_phase12_final"
down_revision = "0008_phase11_receipts"
branch_labels = None
depends_on = None


def _table_exists(inspector, name):
    return name in inspector.get_table_names()


def _indexes(inspector, table):
    if not _table_exists(inspector, table):
        return set()
    return {index["name"] for index in inspector.get_indexes(table)}


def upgrade():
    bind = op.get_bind()
    inspector = sa.inspect(bind)

    if not _table_exists(inspector, "statement_imports"):
        op.create_table(
            "statement_imports",
            sa.Column("id", sa.Integer(), primary_key=True),
            sa.Column("user_id", sa.Integer(), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
            sa.Column("filename", sa.String(length=255), nullable=False, server_default="statement"),
            sa.Column("file_type", sa.String(length=12), nullable=False, server_default="csv"),
            sa.Column("bank_format", sa.String(length=24), nullable=False, server_default="generic"),
            sa.Column("sha256_hash", sa.String(length=64), nullable=False, server_default=""),
            sa.Column("status", sa.String(length=20), nullable=False, server_default="preview"),
            sa.Column("row_count", sa.Integer(), nullable=False, server_default="0"),
            sa.Column("imported_count", sa.Integer(), nullable=False, server_default="0"),
            sa.Column("skipped_count", sa.Integer(), nullable=False, server_default="0"),
            sa.Column("imported_at", sa.DateTime(), nullable=True),
            sa.Column("created_at", sa.DateTime(), nullable=False),
            sa.CheckConstraint("status IN ('preview','imported','discarded')", name="ck_statement_imports_status"),
        )
        op.create_index("ix_statement_imports_user_id", "statement_imports", ["user_id"])
        op.create_index("ix_statement_imports_user_created", "statement_imports", ["user_id", "created_at"])
        op.create_index("ix_statement_imports_user_hash", "statement_imports", ["user_id", "sha256_hash"])

    if not _table_exists(inspector, "statement_transactions"):
        op.create_table(
            "statement_transactions",
            sa.Column("id", sa.Integer(), primary_key=True),
            sa.Column("import_id", sa.Integer(), sa.ForeignKey("statement_imports.id", ondelete="CASCADE"), nullable=False),
            sa.Column("user_id", sa.Integer(), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
            sa.Column("tx_date", sa.Date(), nullable=False),
            sa.Column("description", sa.String(length=255), nullable=False, server_default=""),
            sa.Column("debit", sa.Numeric(precision=14, scale=2), nullable=True),
            sa.Column("credit", sa.Numeric(precision=14, scale=2), nullable=True),
            sa.Column("balance", sa.Numeric(precision=14, scale=2), nullable=True),
            sa.Column("reference", sa.String(length=100), nullable=False, server_default=""),
            sa.Column("tx_type", sa.String(length=16), nullable=False, server_default="expense"),
            sa.Column("category", sa.String(length=50), nullable=False, server_default="Others"),
            sa.Column("is_duplicate", sa.Boolean(), nullable=False, server_default=sa.false()),
            sa.Column("duplicate_reason", sa.String(length=160), nullable=False, server_default=""),
            sa.Column("is_internal_transfer", sa.Boolean(), nullable=False, server_default=sa.false()),
            sa.Column("selected", sa.Boolean(), nullable=False, server_default=sa.true()),
            sa.Column("created_expense_id", sa.Integer(), sa.ForeignKey("expenses.id", ondelete="SET NULL"), nullable=True),
            sa.Column("created_income_id", sa.Integer(), sa.ForeignKey("incomes.id", ondelete="SET NULL"), nullable=True),
            sa.Column("sort_order", sa.Integer(), nullable=False, server_default="0"),
            sa.CheckConstraint("tx_type IN ('expense','income','transfer')", name="ck_statement_tx_type"),
        )
        op.create_index("ix_statement_transactions_import_id", "statement_transactions", ["import_id"])
        op.create_index("ix_statement_transactions_user_id", "statement_transactions", ["user_id"])
        op.create_index("ix_statement_tx_import_order", "statement_transactions", ["import_id", "sort_order"])

    if not _table_exists(inspector, "recurring_decisions"):
        op.create_table(
            "recurring_decisions",
            sa.Column("id", sa.Integer(), primary_key=True),
            sa.Column("user_id", sa.Integer(), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
            sa.Column("pattern_key", sa.String(length=120), nullable=False),
            sa.Column("title", sa.String(length=160), nullable=False, server_default=""),
            sa.Column("status", sa.String(length=20), nullable=False, server_default="confirmed"),
            sa.Column("amount", sa.Numeric(precision=14, scale=2), nullable=False, server_default="0.00"),
            sa.Column("frequency", sa.String(length=20), nullable=False, server_default="monthly"),
            sa.Column("category", sa.String(length=50), nullable=False, server_default="Bills"),
            sa.Column("next_due_date", sa.Date(), nullable=True),
            sa.Column("reminder_id", sa.Integer(), sa.ForeignKey("reminders.id", ondelete="SET NULL"), nullable=True),
            sa.Column("created_at", sa.DateTime(), nullable=False),
            sa.Column("updated_at", sa.DateTime(), nullable=False),
            sa.UniqueConstraint("user_id", "pattern_key", name="uq_recurring_user_pattern"),
            sa.CheckConstraint("status IN ('confirmed','dismissed')", name="ck_recurring_decision_status"),
        )
        op.create_index("ix_recurring_decisions_user_id", "recurring_decisions", ["user_id"])
        op.create_index("ix_recurring_decisions_user_status", "recurring_decisions", ["user_id", "status"])


def downgrade():
    bind = op.get_bind()
    inspector = sa.inspect(bind)

    if _table_exists(inspector, "recurring_decisions"):
        for idx in ("ix_recurring_decisions_user_status", "ix_recurring_decisions_user_id"):
            if idx in _indexes(inspector, "recurring_decisions"):
                op.drop_index(idx, table_name="recurring_decisions")
        op.drop_table("recurring_decisions")

    if _table_exists(inspector, "statement_transactions"):
        for idx in (
            "ix_statement_tx_import_order",
            "ix_statement_transactions_user_id",
            "ix_statement_transactions_import_id",
        ):
            if idx in _indexes(inspector, "statement_transactions"):
                op.drop_index(idx, table_name="statement_transactions")
        op.drop_table("statement_transactions")

    if _table_exists(inspector, "statement_imports"):
        for idx in (
            "ix_statement_imports_user_hash",
            "ix_statement_imports_user_created",
            "ix_statement_imports_user_id",
        ):
            if idx in _indexes(inspector, "statement_imports"):
                op.drop_index(idx, table_name="statement_imports")
        op.drop_table("statement_imports")
