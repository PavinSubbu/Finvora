"""Guest demo mode isolation, expiration, onboarding, and sample tags.

Revision ID: 0010_guest_demo_mode
Revises: 0009_phase12_final
Create Date: 2026-12-30
"""

from alembic import op
import sqlalchemy as sa

revision = "0010_guest_demo_mode"
down_revision = "0009_phase12_final"
branch_labels = None
depends_on = None


def _table_exists(inspector, name):
    return name in inspector.get_table_names()


def _columns(inspector, table):
    if not _table_exists(inspector, table):
        return set()
    return {col["name"] for col in inspector.get_columns(table)}


def _indexes(inspector, table):
    if not _table_exists(inspector, table):
        return set()
    return {idx["name"] for idx in inspector.get_indexes(table)}


def upgrade():
    bind = op.get_bind()
    inspector = sa.inspect(bind)

    user_cols = _columns(inspector, "users")
    if user_cols:
        with op.batch_alter_table("users") as batch:
            if "is_guest" not in user_cols:
                batch.add_column(
                    sa.Column(
                        "is_guest",
                        sa.Boolean(),
                        nullable=False,
                        server_default=sa.false(),
                    )
                )
            if "demo_expires_at" not in user_cols:
                batch.add_column(
                    sa.Column("demo_expires_at", sa.DateTime(), nullable=True)
                )
            if "onboarding_completed" not in user_cols:
                batch.add_column(
                    sa.Column(
                        "onboarding_completed",
                        sa.Boolean(),
                        nullable=False,
                        server_default=sa.true(),
                    )
                )
        if "ix_users_demo_expires_at" not in _indexes(inspector, "users"):
            op.create_index(
                "ix_users_demo_expires_at", "users", ["demo_expires_at"]
            )

    expense_cols = _columns(inspector, "expenses")
    if expense_cols and "is_demo_sample" not in expense_cols:
        with op.batch_alter_table("expenses") as batch:
            batch.add_column(
                sa.Column(
                    "is_demo_sample",
                    sa.Boolean(),
                    nullable=False,
                    server_default=sa.false(),
                )
            )

    income_cols = _columns(inspector, "incomes")
    if income_cols and "is_demo_sample" not in income_cols:
        with op.batch_alter_table("incomes") as batch:
            batch.add_column(
                sa.Column(
                    "is_demo_sample",
                    sa.Boolean(),
                    nullable=False,
                    server_default=sa.false(),
                )
            )


def downgrade():
    bind = op.get_bind()
    inspector = sa.inspect(bind)

    income_cols = _columns(inspector, "incomes")
    if "is_demo_sample" in income_cols:
        with op.batch_alter_table("incomes") as batch:
            batch.drop_column("is_demo_sample")

    expense_cols = _columns(inspector, "expenses")
    if "is_demo_sample" in expense_cols:
        with op.batch_alter_table("expenses") as batch:
            batch.drop_column("is_demo_sample")

    if "ix_users_demo_expires_at" in _indexes(inspector, "users"):
        op.drop_index("ix_users_demo_expires_at", table_name="users")

    user_cols = _columns(inspector, "users")
    if user_cols:
        with op.batch_alter_table("users") as batch:
            if "onboarding_completed" in user_cols:
                batch.drop_column("onboarding_completed")
            if "demo_expires_at" in user_cols:
                batch.drop_column("demo_expires_at")
            if "is_guest" in user_cols:
                batch.drop_column("is_guest")
