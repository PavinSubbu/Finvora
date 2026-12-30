"""Enforce non-null owner on every expense after legacy owner backfill.

Revision ID: 0002_enforce_expense_owner
Revises: 0001_multiuser_foundation
Create Date: 2026-12-28
"""

from alembic import op
import sqlalchemy as sa

revision = "0002_enforce_expense_owner"
down_revision = "0001_multiuser_foundation"
branch_labels = None
depends_on = None


def upgrade():
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    if "expenses" not in inspector.get_table_names():
        return
    columns = {col["name"]: col for col in inspector.get_columns("expenses")}
    user_id_column = columns.get("user_id")
    if user_id_column is None:
        raise RuntimeError("expenses.user_id is missing; run revision 0001 first.")
    if not user_id_column["nullable"]:
        return

    unassigned = bind.execute(
        sa.text("SELECT COUNT(*) FROM expenses WHERE user_id IS NULL")
    ).scalar()
    if unassigned:
        raise RuntimeError(
            f"Cannot enforce expenses.user_id NOT NULL: {unassigned} legacy "
            "expense row(s) have no owner. Run manage_owner.py setup "
            "--assign-legacy with explicit owner confirmation first."
        )

    with op.batch_alter_table("expenses", recreate="auto") as batch:
        batch.alter_column(
            "user_id", existing_type=sa.Integer(), nullable=False
        )


def downgrade():
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    if "expenses" not in inspector.get_table_names():
        return
    columns = {col["name"]: col for col in inspector.get_columns("expenses")}
    if "user_id" not in columns:
        return
    with op.batch_alter_table("expenses", recreate="auto") as batch:
        batch.alter_column(
            "user_id", existing_type=sa.Integer(), nullable=True
        )
