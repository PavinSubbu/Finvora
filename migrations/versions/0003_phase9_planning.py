"""Phase 9: income, recurring income, savings, debts, repayments, reminders.

Revision ID: 0003_phase9_planning
Revises: 0002_enforce_expense_owner
Create Date: 2026-12-28
"""

from alembic import op
import sqlalchemy as sa

revision = "0003_phase9_planning"
down_revision = "0002_enforce_expense_owner"
branch_labels = None
depends_on = None


def _table_exists(inspector, name):
    return name in inspector.get_table_names()


def upgrade():
    bind = op.get_bind()
    inspector = sa.inspect(bind)

    if not _table_exists(inspector, "recurring_incomes"):
        op.create_table(
            "recurring_incomes",
            sa.Column("id", sa.Integer(), primary_key=True),
            sa.Column(
                "user_id",
                sa.Integer(),
                sa.ForeignKey("users.id", ondelete="CASCADE"),
                nullable=False,
            ),
            sa.Column("title", sa.String(length=120), nullable=False),
            sa.Column("amount", sa.Numeric(14, 2), nullable=False),
            sa.Column("category", sa.String(length=50), nullable=False),
            sa.Column("payment_method", sa.String(length=40), nullable=False),
            sa.Column("description", sa.Text(), nullable=False),
            sa.Column("frequency", sa.String(length=20), nullable=False),
            sa.Column("start_date", sa.Date(), nullable=False),
            sa.Column("end_date", sa.Date(), nullable=True),
            sa.Column("is_active", sa.Boolean(), nullable=False),
            sa.Column("created_at", sa.DateTime(), nullable=False),
            sa.Column("updated_at", sa.DateTime(), nullable=False),
            sa.UniqueConstraint(
                "user_id",
                "title",
                "category",
                "amount",
                "frequency",
                "start_date",
                name="uq_recurring_incomes_identity",
            ),
            sa.CheckConstraint(
                "amount > 0", name="ck_recurring_incomes_amount_positive"
            ),
            sa.CheckConstraint(
                "frequency IN ('weekly','monthly','quarterly','yearly')",
                name="ck_recurring_incomes_frequency",
            ),
        )
        op.create_index(
            "ix_recurring_incomes_user_id", "recurring_incomes", ["user_id"]
        )
        op.create_index(
            "ix_recurring_incomes_user_active",
            "recurring_incomes",
            ["user_id", "is_active"],
        )

    if not _table_exists(inspector, "incomes"):
        op.create_table(
            "incomes",
            sa.Column("id", sa.Integer(), primary_key=True),
            sa.Column(
                "user_id",
                sa.Integer(),
                sa.ForeignKey("users.id", ondelete="CASCADE"),
                nullable=False,
            ),
            sa.Column("title", sa.String(length=120), nullable=False),
            sa.Column("amount", sa.Numeric(14, 2), nullable=False),
            sa.Column("category", sa.String(length=50), nullable=False),
            sa.Column("income_date", sa.Date(), nullable=False),
            sa.Column("payment_method", sa.String(length=40), nullable=False),
            sa.Column("description", sa.Text(), nullable=False),
            sa.Column("is_recurring", sa.Boolean(), nullable=False),
            sa.Column("recurring_frequency", sa.String(length=20), nullable=True),
            sa.Column("recurring_start_date", sa.Date(), nullable=True),
            sa.Column("recurring_end_date", sa.Date(), nullable=True),
            sa.Column(
                "recurring_income_id",
                sa.Integer(),
                sa.ForeignKey("recurring_incomes.id", ondelete="SET NULL"),
                nullable=True,
            ),
            sa.Column("income_status", sa.String(length=12), nullable=False),
            sa.Column("created_at", sa.DateTime(), nullable=False),
            sa.Column("updated_at", sa.DateTime(), nullable=False),
            sa.UniqueConstraint(
                "recurring_income_id",
                "income_date",
                name="uq_incomes_recurring_occurrence",
            ),
            sa.CheckConstraint("amount > 0", name="ck_incomes_amount_positive"),
            sa.CheckConstraint(
                "income_status IN ('received','expected')",
                name="ck_incomes_status",
            ),
        )
        op.create_index("ix_incomes_user_id", "incomes", ["user_id"])
        op.create_index("ix_incomes_category", "incomes", ["category"])
        op.create_index("ix_incomes_income_date", "incomes", ["income_date"])
        op.create_index(
            "ix_incomes_recurring_income_id",
            "incomes",
            ["recurring_income_id"],
        )
        op.create_index(
            "ix_incomes_user_date", "incomes", ["user_id", "income_date"]
        )
        op.create_index(
            "ix_incomes_user_category", "incomes", ["user_id", "category"]
        )

    if not _table_exists(inspector, "savings_goals"):
        op.create_table(
            "savings_goals",
            sa.Column("id", sa.Integer(), primary_key=True),
            sa.Column(
                "user_id",
                sa.Integer(),
                sa.ForeignKey("users.id", ondelete="CASCADE"),
                nullable=False,
            ),
            sa.Column("goal_name", sa.String(length=120), nullable=False),
            sa.Column("target_amount", sa.Numeric(14, 2), nullable=False),
            sa.Column("target_date", sa.Date(), nullable=True),
            sa.Column("description", sa.Text(), nullable=False),
            sa.Column("priority", sa.String(length=10), nullable=False),
            sa.Column("status", sa.String(length=10), nullable=False),
            sa.Column("created_at", sa.DateTime(), nullable=False),
            sa.Column("updated_at", sa.DateTime(), nullable=False),
            sa.CheckConstraint(
                "target_amount > 0",
                name="ck_savings_goals_target_positive",
            ),
            sa.CheckConstraint(
                "priority IN ('high','medium','low')",
                name="ck_savings_goals_priority",
            ),
            sa.CheckConstraint(
                "status IN ('active','completed','archived')",
                name="ck_savings_goals_status",
            ),
        )
        op.create_index(
            "ix_savings_goals_user_id", "savings_goals", ["user_id"]
        )
        op.create_index(
            "ix_savings_goals_user_status",
            "savings_goals",
            ["user_id", "status"],
        )

    if not _table_exists(inspector, "savings_transactions"):
        op.create_table(
            "savings_transactions",
            sa.Column("id", sa.Integer(), primary_key=True),
            sa.Column(
                "user_id",
                sa.Integer(),
                sa.ForeignKey("users.id", ondelete="CASCADE"),
                nullable=False,
            ),
            sa.Column(
                "goal_id",
                sa.Integer(),
                sa.ForeignKey("savings_goals.id", ondelete="CASCADE"),
                nullable=False,
            ),
            sa.Column("amount", sa.Numeric(14, 2), nullable=False),
            sa.Column("transaction_type", sa.String(length=12), nullable=False),
            sa.Column("transaction_date", sa.Date(), nullable=False),
            sa.Column("notes", sa.Text(), nullable=False),
            sa.Column("created_at", sa.DateTime(), nullable=False),
            sa.CheckConstraint(
                "amount > 0", name="ck_savings_tx_amount_positive"
            ),
            sa.CheckConstraint(
                "transaction_type IN ('contribution','withdrawal')",
                name="ck_savings_tx_type",
            ),
        )
        op.create_index(
            "ix_savings_transactions_user_id",
            "savings_transactions",
            ["user_id"],
        )
        op.create_index(
            "ix_savings_transactions_goal_id",
            "savings_transactions",
            ["goal_id"],
        )
        op.create_index(
            "ix_savings_transactions_transaction_date",
            "savings_transactions",
            ["transaction_date"],
        )
        op.create_index(
            "ix_savings_tx_user_date",
            "savings_transactions",
            ["user_id", "transaction_date"],
        )
        op.create_index(
            "ix_savings_tx_goal_date",
            "savings_transactions",
            ["goal_id", "transaction_date"],
        )

    if not _table_exists(inspector, "debts"):
        op.create_table(
            "debts",
            sa.Column("id", sa.Integer(), primary_key=True),
            sa.Column(
                "user_id",
                sa.Integer(),
                sa.ForeignKey("users.id", ondelete="CASCADE"),
                nullable=False,
            ),
            sa.Column("lender_name", sa.String(length=120), nullable=False),
            sa.Column("loan_type", sa.String(length=40), nullable=False),
            sa.Column("original_principal", sa.Numeric(14, 2), nullable=False),
            sa.Column(
                "opening_outstanding_balance", sa.Numeric(14, 2), nullable=False
            ),
            sa.Column("annual_interest_rate", sa.Numeric(7, 3), nullable=False),
            sa.Column("interest_method", sa.String(length=20), nullable=False),
            sa.Column("tenure_months", sa.Integer(), nullable=False),
            sa.Column("start_date", sa.Date(), nullable=False),
            sa.Column("due_date", sa.Date(), nullable=False),
            sa.Column("emi_amount", sa.Numeric(14, 2), nullable=False),
            sa.Column("minimum_payment", sa.Numeric(14, 2), nullable=False),
            sa.Column("notes", sa.Text(), nullable=False),
            sa.Column("status", sa.String(length=10), nullable=False),
            sa.Column("created_at", sa.DateTime(), nullable=False),
            sa.Column("updated_at", sa.DateTime(), nullable=False),
            sa.CheckConstraint(
                "original_principal > 0", name="ck_debts_principal_positive"
            ),
            sa.CheckConstraint(
                "opening_outstanding_balance >= 0",
                name="ck_debts_opening_nonnegative",
            ),
            sa.CheckConstraint(
                "annual_interest_rate >= 0", name="ck_debts_rate_nonnegative"
            ),
            sa.CheckConstraint(
                "tenure_months >= 1 AND tenure_months <= 600",
                name="ck_debts_tenure_range",
            ),
            sa.CheckConstraint(
                "emi_amount >= 0", name="ck_debts_emi_nonnegative"
            ),
            sa.CheckConstraint(
                "status IN ('active','closed','archived')",
                name="ck_debts_status",
            ),
            sa.CheckConstraint(
                "interest_method IN ('reducing_balance','flat_rate','revolving')",
                name="ck_debts_interest_method",
            ),
        )
        op.create_index("ix_debts_user_id", "debts", ["user_id"])
        op.create_index(
            "ix_debts_user_status", "debts", ["user_id", "status"]
        )
        op.create_index("ix_debts_user_due", "debts", ["user_id", "due_date"])

    if not _table_exists(inspector, "debt_payments"):
        op.create_table(
            "debt_payments",
            sa.Column("id", sa.Integer(), primary_key=True),
            sa.Column(
                "user_id",
                sa.Integer(),
                sa.ForeignKey("users.id", ondelete="CASCADE"),
                nullable=False,
            ),
            sa.Column(
                "debt_id",
                sa.Integer(),
                sa.ForeignKey("debts.id", ondelete="CASCADE"),
                nullable=False,
            ),
            sa.Column("amount", sa.Numeric(14, 2), nullable=False),
            sa.Column("principal_component", sa.Numeric(14, 2), nullable=False),
            sa.Column("interest_component", sa.Numeric(14, 2), nullable=False),
            sa.Column("payment_type", sa.String(length=20), nullable=False),
            sa.Column("payment_date", sa.Date(), nullable=False),
            sa.Column("notes", sa.Text(), nullable=False),
            sa.Column("created_at", sa.DateTime(), nullable=False),
            sa.UniqueConstraint(
                "debt_id",
                "payment_date",
                "payment_type",
                "amount",
                name="uq_debt_payments_duplicate_guard",
            ),
            sa.CheckConstraint(
                "amount > 0", name="ck_debt_payments_amount_positive"
            ),
            sa.CheckConstraint(
                "principal_component >= 0",
                name="ck_debt_payments_principal_nonnegative",
            ),
            sa.CheckConstraint(
                "interest_component >= 0",
                name="ck_debt_payments_interest_nonnegative",
            ),
            sa.CheckConstraint(
                "payment_type IN ('emi','partial','extra_principal','settlement')",
                name="ck_debt_payments_type",
            ),
        )
        op.create_index(
            "ix_debt_payments_user_id", "debt_payments", ["user_id"]
        )
        op.create_index(
            "ix_debt_payments_debt_id", "debt_payments", ["debt_id"]
        )
        op.create_index(
            "ix_debt_payments_payment_date",
            "debt_payments",
            ["payment_date"],
        )
        op.create_index(
            "ix_debt_payments_debt_date",
            "debt_payments",
            ["debt_id", "payment_date"],
        )
        op.create_index(
            "ix_debt_payments_user_date",
            "debt_payments",
            ["user_id", "payment_date"],
        )

    if not _table_exists(inspector, "reminders"):
        op.create_table(
            "reminders",
            sa.Column("id", sa.Integer(), primary_key=True),
            sa.Column(
                "user_id",
                sa.Integer(),
                sa.ForeignKey("users.id", ondelete="CASCADE"),
                nullable=False,
            ),
            sa.Column("title", sa.String(length=120), nullable=False),
            sa.Column("reminder_type", sa.String(length=20), nullable=False),
            sa.Column("due_date", sa.Date(), nullable=False),
            sa.Column("amount", sa.Numeric(14, 2), nullable=True),
            sa.Column("notes", sa.Text(), nullable=False),
            sa.Column("status", sa.String(length=12), nullable=False),
            sa.Column("is_recurring", sa.Boolean(), nullable=False),
            sa.Column("frequency", sa.String(length=12), nullable=False),
            sa.Column("recurrence_end_date", sa.Date(), nullable=True),
            sa.Column("is_read", sa.Boolean(), nullable=False),
            sa.Column("snooze_until", sa.Date(), nullable=True),
            sa.Column("paid_at", sa.DateTime(), nullable=True),
            sa.Column(
                "source_debt_id",
                sa.Integer(),
                sa.ForeignKey("debts.id", ondelete="SET NULL"),
                nullable=True,
            ),
            sa.Column("created_at", sa.DateTime(), nullable=False),
            sa.Column("updated_at", sa.DateTime(), nullable=False),
            sa.UniqueConstraint(
                "user_id",
                "reminder_type",
                "title",
                "due_date",
                name="uq_reminders_user_type_title_due",
            ),
            sa.CheckConstraint(
                "status IN ('pending','paid','dismissed')",
                name="ck_reminders_status",
            ),
            sa.CheckConstraint(
                "reminder_type IN ('emi','credit_card','rent','electricity','internet','subscription','custom','other')",
                name="ck_reminders_type",
            ),
        )
        op.create_index("ix_reminders_user_id", "reminders", ["user_id"])
        op.create_index("ix_reminders_due_date", "reminders", ["due_date"])
        op.create_index(
            "ix_reminders_source_debt_id", "reminders", ["source_debt_id"]
        )
        op.create_index(
            "ix_reminders_user_due", "reminders", ["user_id", "due_date"]
        )
        op.create_index(
            "ix_reminders_user_status", "reminders", ["user_id", "status"]
        )


def downgrade():
    bind = op.get_bind()
    inspector = sa.inspect(bind)

    for table_name in (
        "reminders",
        "debt_payments",
        "debts",
        "savings_transactions",
        "savings_goals",
        "incomes",
        "recurring_incomes",
    ):
        if _table_exists(inspector, table_name):
            op.drop_table(table_name)
