"""Multi-user foundation: users, budgets, reset tokens, rate limits, expense owner column.

Revision ID: 0001_multiuser_foundation
Revises:
Create Date: 2026-12-28
"""

from alembic import op
import sqlalchemy as sa

revision = "0001_multiuser_foundation"
down_revision = None
branch_labels = None
depends_on = None


def _table_exists(inspector, name):
    return name in inspector.get_table_names()


def upgrade():
    bind = op.get_bind()
    inspector = sa.inspect(bind)

    if not _table_exists(inspector, "users"):
        op.create_table(
            "users",
            sa.Column("id", sa.Integer(), primary_key=True),
            sa.Column("full_name", sa.String(length=120), nullable=False),
            sa.Column("email", sa.String(length=255), nullable=False),
            sa.Column("password_hash", sa.String(length=255), nullable=False),
            sa.Column("created_at", sa.DateTime(), nullable=False),
            sa.Column("updated_at", sa.DateTime(), nullable=False),
            sa.Column("last_login", sa.DateTime(), nullable=True),
            sa.Column("last_login_ip", sa.String(length=45), nullable=True),
            sa.Column("last_login_user_agent", sa.String(length=255), nullable=True),
            sa.Column("is_active", sa.Boolean(), nullable=False),
            sa.Column("email_verified", sa.Boolean(), nullable=False),
            sa.Column("currency", sa.String(length=3), nullable=False),
            sa.Column("theme", sa.String(length=10), nullable=False),
            sa.Column("session_version", sa.Integer(), nullable=False),
        )
        op.create_index("ix_users_email", "users", ["email"], unique=True)

    if not _table_exists(inspector, "budgets"):
        op.create_table(
            "budgets",
            sa.Column("id", sa.Integer(), primary_key=True),
            sa.Column(
                "user_id",
                sa.Integer(),
                sa.ForeignKey("users.id", ondelete="CASCADE"),
                nullable=False,
            ),
            sa.Column("year", sa.Integer(), nullable=False),
            sa.Column("month", sa.Integer(), nullable=False),
            sa.Column("category", sa.String(length=50), nullable=False),
            sa.Column("amount", sa.Numeric(14, 2), nullable=False),
            sa.Column("created_at", sa.DateTime(), nullable=False),
            sa.Column("updated_at", sa.DateTime(), nullable=False),
            sa.CheckConstraint(
                "month >= 1 AND month <= 12", name="ck_budgets_month_range"
            ),
            sa.UniqueConstraint(
                "user_id",
                "year",
                "month",
                "category",
                name="uq_budgets_user_period_category",
            ),
        )
        op.create_index("ix_budgets_user_id", "budgets", ["user_id"])
        op.create_index(
            "ix_budgets_user_period", "budgets", ["user_id", "year", "month"]
        )

    if not _table_exists(inspector, "password_reset_tokens"):
        op.create_table(
            "password_reset_tokens",
            sa.Column("id", sa.Integer(), primary_key=True),
            sa.Column(
                "user_id",
                sa.Integer(),
                sa.ForeignKey("users.id", ondelete="CASCADE"),
                nullable=False,
            ),
            sa.Column("token_hash", sa.String(length=64), nullable=False),
            sa.Column("expires_at", sa.DateTime(), nullable=False),
            sa.Column("used_at", sa.DateTime(), nullable=True),
            sa.Column("created_at", sa.DateTime(), nullable=False),
            sa.Column("request_ip", sa.String(length=45), nullable=True),
        )
        op.create_index(
            "ix_password_reset_tokens_user_id",
            "password_reset_tokens",
            ["user_id"],
        )
        op.create_index(
            "ix_password_reset_tokens_token_hash",
            "password_reset_tokens",
            ["token_hash"],
            unique=True,
        )

    if not _table_exists(inspector, "rate_limits"):
        op.create_table(
            "rate_limits",
            sa.Column("id", sa.Integer(), primary_key=True),
            sa.Column("scope", sa.String(length=40), nullable=False),
            sa.Column("key", sa.String(length=255), nullable=False),
            sa.Column("attempts", sa.Integer(), nullable=False),
            sa.Column("window_started_at", sa.DateTime(), nullable=False),
            sa.Column("locked_until", sa.DateTime(), nullable=True),
            sa.Column("updated_at", sa.DateTime(), nullable=False),
            sa.UniqueConstraint(
                "scope", "key", name="uq_rate_limits_scope_key"
            ),
        )

    if not _table_exists(inspector, "expenses"):
        op.create_table(
            "expenses",
            sa.Column("id", sa.Integer(), primary_key=True),
            sa.Column(
                "user_id",
                sa.Integer(),
                sa.ForeignKey("users.id", ondelete="CASCADE"),
                nullable=True,
            ),
            sa.Column("title", sa.String(length=120), nullable=False),
            sa.Column("amount", sa.Float(), nullable=False),
            sa.Column("category", sa.String(length=50), nullable=False),
            sa.Column("date", sa.Date(), nullable=False),
            sa.Column("description", sa.Text(), nullable=False),
            sa.Column("created_at", sa.DateTime(), nullable=False),
        )
        op.create_index("ix_expenses_category", "expenses", ["category"])
        op.create_index("ix_expenses_date", "expenses", ["date"])
        op.create_index("ix_expenses_user_id", "expenses", ["user_id"])
        op.create_index(
            "ix_expenses_user_date", "expenses", ["user_id", "date"]
        )
        op.create_index(
            "ix_expenses_user_category", "expenses", ["user_id", "category"]
        )
        return

    # Existing installation: add nullable user_id first. The owner-assignment
    # command backfills rows; revision 0002 enforces NOT NULL only after that.
    expense_columns = {col["name"] for col in inspector.get_columns("expenses")}
    if "user_id" not in expense_columns:
        with op.batch_alter_table("expenses", recreate="auto") as batch:
            batch.add_column(sa.Column("user_id", sa.Integer(), nullable=True))
            batch.create_foreign_key(
                "fk_expenses_user_id_users",
                "users",
                ["user_id"],
                ["id"],
                ondelete="CASCADE",
            )
            batch.create_index("ix_expenses_user_id", ["user_id"])
            batch.create_index("ix_expenses_user_date", ["user_id", "date"])
            batch.create_index(
                "ix_expenses_user_category", ["user_id", "category"]
            )


def downgrade():
    bind = op.get_bind()
    inspector = sa.inspect(bind)

    if _table_exists(inspector, "expenses"):
        columns = {col["name"] for col in inspector.get_columns("expenses")}
        if "user_id" in columns:
            with op.batch_alter_table("expenses", recreate="auto") as batch:
                existing_indexes = {
                    idx["name"] for idx in inspector.get_indexes("expenses")
                }
                for index_name in (
                    "ix_expenses_user_category",
                    "ix_expenses_user_date",
                    "ix_expenses_user_id",
                ):
                    if index_name in existing_indexes:
                        batch.drop_index(index_name)
                existing_fks = {
                    fk["name"] for fk in inspector.get_foreign_keys("expenses")
                }
                if "fk_expenses_user_id_users" in existing_fks:
                    batch.drop_constraint(
                        "fk_expenses_user_id_users", type_="foreignkey"
                    )
                batch.drop_column("user_id")

    for table_name in (
        "rate_limits",
        "password_reset_tokens",
        "budgets",
        "users",
    ):
        if _table_exists(inspector, table_name):
            op.drop_table(table_name)
