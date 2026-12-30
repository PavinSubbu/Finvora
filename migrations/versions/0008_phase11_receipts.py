"""Phase 11: Receipt Scanner and OCR tables.

Revision ID: 0008_phase11_receipts
Revises: 0007_phase10e_astra
Create Date: 2026-12-30
"""

from alembic import op
import sqlalchemy as sa

revision = "0008_phase11_receipts"
down_revision = "0007_phase10e_astra"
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

    if not _table_exists(inspector, "receipt_scans"):
        op.create_table(
            "receipt_scans",
            sa.Column("id", sa.Integer(), primary_key=True),
            sa.Column(
                "user_id",
                sa.Integer(),
                sa.ForeignKey("users.id", ondelete="CASCADE"),
                nullable=False,
            ),
            sa.Column(
                "expense_id",
                sa.Integer(),
                sa.ForeignKey("expenses.id", ondelete="SET NULL"),
                nullable=True,
            ),
            sa.Column(
                "original_filename",
                sa.String(length=255),
                nullable=False,
                server_default="receipt",
            ),
            sa.Column("stored_filename", sa.String(length=120), nullable=True),
            sa.Column(
                "content_type",
                sa.String(length=80),
                nullable=False,
                server_default="application/octet-stream",
            ),
            sa.Column("file_size", sa.Integer(), nullable=False, server_default="0"),
            sa.Column(
                "sha256_hash", sa.String(length=64), nullable=False, server_default=""
            ),
            sa.Column("image_width", sa.Integer(), nullable=True),
            sa.Column("image_height", sa.Integer(), nullable=True),
            sa.Column("page_count", sa.Integer(), nullable=False, server_default="1"),
            sa.Column(
                "status", sa.String(length=24), nullable=False, server_default="parsed"
            ),
            sa.Column(
                "ocr_engine",
                sa.String(length=40),
                nullable=False,
                server_default="tesseract",
            ),
            sa.Column(
                "ocr_language",
                sa.String(length=24),
                nullable=False,
                server_default="eng",
            ),
            sa.Column(
                "preprocessing_profile",
                sa.String(length=40),
                nullable=False,
                server_default="auto",
            ),
            sa.Column("raw_text", sa.Text(), nullable=False, server_default=""),
            sa.Column(
                "parsed_merchant",
                sa.String(length=160),
                nullable=False,
                server_default="",
            ),
            sa.Column("parsed_date", sa.Date(), nullable=True),
            sa.Column("parsed_total", sa.Numeric(precision=14, scale=2), nullable=True),
            sa.Column(
                "parsed_subtotal", sa.Numeric(precision=14, scale=2), nullable=True
            ),
            sa.Column("parsed_tax", sa.Numeric(precision=14, scale=2), nullable=True),
            sa.Column(
                "parsed_discount", sa.Numeric(precision=14, scale=2), nullable=True
            ),
            sa.Column(
                "parsed_currency",
                sa.String(length=3),
                nullable=False,
                server_default="INR",
            ),
            sa.Column(
                "parsed_payment_method",
                sa.String(length=40),
                nullable=False,
                server_default="",
            ),
            sa.Column(
                "parsed_invoice_number",
                sa.String(length=80),
                nullable=False,
                server_default="",
            ),
            sa.Column(
                "parsed_category",
                sa.String(length=50),
                nullable=False,
                server_default="Others",
            ),
            sa.Column(
                "category_source",
                sa.String(length=30),
                nullable=False,
                server_default="fallback",
            ),
            sa.Column(
                "confidence_score",
                sa.Numeric(precision=5, scale=2),
                nullable=False,
                server_default="0.00",
            ),
            sa.Column(
                "field_confidence_json",
                sa.Text(),
                nullable=False,
                server_default="{}",
            ),
            sa.Column("warnings_json", sa.Text(), nullable=False, server_default="[]"),
            sa.Column(
                "duplicate_of_scan_id",
                sa.Integer(),
                sa.ForeignKey("receipt_scans.id", ondelete="SET NULL"),
                nullable=True,
            ),
            sa.Column(
                "duplicate_expense_id",
                sa.Integer(),
                sa.ForeignKey("expenses.id", ondelete="SET NULL"),
                nullable=True,
            ),
            sa.Column("processing_ms", sa.Integer(), nullable=False, server_default="0"),
            sa.Column(
                "error_message",
                sa.String(length=300),
                nullable=False,
                server_default="",
            ),
            sa.Column("confirmed_at", sa.DateTime(), nullable=True),
            sa.Column("created_at", sa.DateTime(), nullable=False),
            sa.Column("updated_at", sa.DateTime(), nullable=False),
            sa.UniqueConstraint(
                "stored_filename", name="uq_receipt_scans_stored_filename"
            ),
            sa.CheckConstraint(
                "status IN ('pending','parsed','confirmed','discarded','failed')",
                name="ck_receipt_scans_status",
            ),
        )
        op.create_index("ix_receipt_scans_user_id", "receipt_scans", ["user_id"])
        op.create_index("ix_receipt_scans_expense_id", "receipt_scans", ["expense_id"])
        op.create_index(
            "ix_receipt_scans_user_created",
            "receipt_scans",
            ["user_id", "created_at"],
        )
        op.create_index(
            "ix_receipt_scans_user_status", "receipt_scans", ["user_id", "status"]
        )
        op.create_index(
            "ix_receipt_scans_user_hash", "receipt_scans", ["user_id", "sha256_hash"]
        )

    if not _table_exists(inspector, "receipt_line_items"):
        op.create_table(
            "receipt_line_items",
            sa.Column("id", sa.Integer(), primary_key=True),
            sa.Column(
                "scan_id",
                sa.Integer(),
                sa.ForeignKey("receipt_scans.id", ondelete="CASCADE"),
                nullable=False,
            ),
            sa.Column(
                "user_id",
                sa.Integer(),
                sa.ForeignKey("users.id", ondelete="CASCADE"),
                nullable=False,
            ),
            sa.Column(
                "description", sa.String(length=200), nullable=False, server_default=""
            ),
            sa.Column("quantity", sa.Numeric(precision=10, scale=3), nullable=True),
            sa.Column("unit_price", sa.Numeric(precision=14, scale=2), nullable=True),
            sa.Column("amount", sa.Numeric(precision=14, scale=2), nullable=True),
            sa.Column("sort_order", sa.Integer(), nullable=False, server_default="0"),
        )
        op.create_index(
            "ix_receipt_line_items_scan_id", "receipt_line_items", ["scan_id"]
        )
        op.create_index(
            "ix_receipt_line_items_user_id", "receipt_line_items", ["user_id"]
        )
        op.create_index(
            "ix_receipt_line_items_scan_order",
            "receipt_line_items",
            ["scan_id", "sort_order"],
        )


def downgrade():
    bind = op.get_bind()
    inspector = sa.inspect(bind)

    if _table_exists(inspector, "receipt_line_items"):
        for index_name in (
            "ix_receipt_line_items_scan_order",
            "ix_receipt_line_items_user_id",
            "ix_receipt_line_items_scan_id",
        ):
            if index_name in _indexes(inspector, "receipt_line_items"):
                op.drop_index(index_name, table_name="receipt_line_items")
        op.drop_table("receipt_line_items")

    if _table_exists(inspector, "receipt_scans"):
        for index_name in (
            "ix_receipt_scans_user_hash",
            "ix_receipt_scans_user_status",
            "ix_receipt_scans_user_created",
            "ix_receipt_scans_expense_id",
            "ix_receipt_scans_user_id",
        ):
            if index_name in _indexes(inspector, "receipt_scans"):
                op.drop_index(index_name, table_name="receipt_scans")
        op.drop_table("receipt_scans")
