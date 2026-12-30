"""Core personal finance ORM models: expenses, budgets, income, savings, debt, reminders."""

from decimal import Decimal

import sqlalchemy as sa

from app.extensions import db
from app.models.constants import (
    CATEGORIES,
    DEBT_PAYMENT_TYPES,
    DEBT_STATUSES,
    INCOME_CATEGORIES,
    INCOME_PAYMENT_METHODS,
    INCOME_STATUSES,
    INTEREST_METHODS,
    LOAN_TYPES,
    RECURRING_FREQUENCIES,
    REMINDER_FREQUENCIES,
    REMINDER_STATUSES,
    REMINDER_TYPES,
    SAVINGS_PRIORITIES,
    SAVINGS_STATUSES,
    SAVINGS_TRANSACTION_TYPES,
    utcnow,
)

class Expense(db.Model):
    """Represents a single recorded expense owned by one user."""

    __tablename__ = "expenses"
    __table_args__ = (
        db.Index("ix_expenses_user_date", "user_id", "date"),
        db.Index("ix_expenses_user_category", "user_id", "category"),
    )

    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(
        db.Integer,
        db.ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    title = db.Column(db.String(120), nullable=False)
    amount = db.Column(db.Float, nullable=False)
    category = db.Column(db.String(50), nullable=False, index=True)
    date = db.Column(db.Date, nullable=False, index=True)
    payment_method = db.Column(
        db.String(40), nullable=False, default="Cash", server_default="Cash"
    )
    description = db.Column(db.Text, nullable=False, default="")
    is_demo_sample = db.Column(
        db.Boolean, nullable=False, default=False, server_default=sa.false()
    )
    created_at = db.Column(
        db.DateTime,
        nullable=False,
        default=utcnow,
    )

    user = db.relationship("User", back_populates="expenses")

    def __repr__(self):
        return (
            f"<Expense id={self.id} user_id={self.user_id} "
            f"title={self.title!r} amount={self.amount}>"
        )


class Budget(db.Model):
    """Monthly overall or category budget for a user.

    `category` is an empty string for the overall monthly budget and one of
    CATEGORIES for a category-specific budget.
    """

    __tablename__ = "budgets"
    __table_args__ = (
        db.UniqueConstraint(
            "user_id",
            "year",
            "month",
            "category",
            name="uq_budgets_user_period_category",
        ),
        db.Index("ix_budgets_user_period", "user_id", "year", "month"),
        db.CheckConstraint(
            "month >= 1 AND month <= 12", name="ck_budgets_month_range"
        ),
    )

    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(
        db.Integer,
        db.ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    year = db.Column(db.Integer, nullable=False)
    month = db.Column(db.Integer, nullable=False)
    category = db.Column(db.String(50), nullable=False, default="")
    amount = db.Column(
        db.Numeric(14, 2), nullable=False, default=Decimal("0.00")
    )
    created_at = db.Column(db.DateTime, nullable=False, default=utcnow)
    updated_at = db.Column(
        db.DateTime, nullable=False, default=utcnow, onupdate=utcnow
    )

    user = db.relationship("User", back_populates="budgets")

    def __repr__(self):
        return (
            f"<Budget id={self.id} user_id={self.user_id} "
            f"{self.year}-{self.month:02d} category={self.category!r} "
            f"amount={self.amount}>"
        )



class RecurringIncome(db.Model):
    """Recurring income schedule; generated occurrences live in `incomes`."""

    __tablename__ = "recurring_incomes"
    __table_args__ = (
        db.UniqueConstraint(
            "user_id",
            "title",
            "category",
            "amount",
            "frequency",
            "start_date",
            name="uq_recurring_incomes_identity",
        ),
        db.CheckConstraint("amount > 0", name="ck_recurring_incomes_amount_positive"),
        db.CheckConstraint(
            "frequency IN ('weekly','monthly','quarterly','yearly')",
            name="ck_recurring_incomes_frequency",
        ),
        db.Index("ix_recurring_incomes_user_active", "user_id", "is_active"),
    )

    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(
        db.Integer,
        db.ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    title = db.Column(db.String(120), nullable=False)
    amount = db.Column(db.Numeric(14, 2), nullable=False)
    category = db.Column(db.String(50), nullable=False)
    payment_method = db.Column(db.String(40), nullable=False, default="Bank Transfer")
    description = db.Column(db.Text, nullable=False, default="")
    frequency = db.Column(db.String(20), nullable=False, default="monthly")
    start_date = db.Column(db.Date, nullable=False)
    end_date = db.Column(db.Date, nullable=True)
    is_active = db.Column(db.Boolean, nullable=False, default=True)
    created_at = db.Column(db.DateTime, nullable=False, default=utcnow)
    updated_at = db.Column(
        db.DateTime, nullable=False, default=utcnow, onupdate=utcnow
    )

    user = db.relationship("User", back_populates="recurring_incomes")
    incomes = db.relationship(
        "Income",
        back_populates="recurring_schedule",
        lazy="dynamic",
        passive_deletes=True,
    )


class Income(db.Model):
    """Income record; can be received or expected and may come from a schedule."""

    __tablename__ = "incomes"
    __table_args__ = (
        db.Index("ix_incomes_user_date", "user_id", "income_date"),
        db.Index("ix_incomes_user_category", "user_id", "category"),
        db.UniqueConstraint(
            "recurring_income_id",
            "income_date",
            name="uq_incomes_recurring_occurrence",
        ),
        db.CheckConstraint("amount > 0", name="ck_incomes_amount_positive"),
        db.CheckConstraint(
            "income_status IN ('received','expected')",
            name="ck_incomes_status",
        ),
    )

    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(
        db.Integer,
        db.ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    title = db.Column(db.String(120), nullable=False)
    amount = db.Column(db.Numeric(14, 2), nullable=False)
    category = db.Column(db.String(50), nullable=False, index=True)
    income_date = db.Column(db.Date, nullable=False, index=True)
    payment_method = db.Column(db.String(40), nullable=False, default="Bank Transfer")
    description = db.Column(db.Text, nullable=False, default="")
    is_recurring = db.Column(db.Boolean, nullable=False, default=False)
    recurring_frequency = db.Column(db.String(20), nullable=True)
    recurring_start_date = db.Column(db.Date, nullable=True)
    recurring_end_date = db.Column(db.Date, nullable=True)
    recurring_income_id = db.Column(
        db.Integer,
        db.ForeignKey("recurring_incomes.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )
    income_status = db.Column(db.String(12), nullable=False, default="received")
    is_demo_sample = db.Column(
        db.Boolean, nullable=False, default=False, server_default=sa.false()
    )
    created_at = db.Column(db.DateTime, nullable=False, default=utcnow)
    updated_at = db.Column(
        db.DateTime, nullable=False, default=utcnow, onupdate=utcnow
    )

    user = db.relationship("User", back_populates="incomes")
    recurring_schedule = db.relationship("RecurringIncome", back_populates="incomes")


class SavingsGoal(db.Model):
    """User savings goal funded by SavingsTransaction contributions."""

    __tablename__ = "savings_goals"
    __table_args__ = (
        db.Index("ix_savings_goals_user_status", "user_id", "status"),
        db.CheckConstraint("target_amount > 0", name="ck_savings_goals_target_positive"),
        db.CheckConstraint(
            "priority IN ('high','medium','low')", name="ck_savings_goals_priority"
        ),
        db.CheckConstraint(
            "status IN ('active','completed','archived')",
            name="ck_savings_goals_status",
        ),
    )

    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(
        db.Integer,
        db.ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    goal_name = db.Column(db.String(120), nullable=False)
    target_amount = db.Column(db.Numeric(14, 2), nullable=False)
    target_date = db.Column(db.Date, nullable=True)
    description = db.Column(db.Text, nullable=False, default="")
    priority = db.Column(db.String(10), nullable=False, default="medium")
    status = db.Column(db.String(10), nullable=False, default="active")
    created_at = db.Column(db.DateTime, nullable=False, default=utcnow)
    updated_at = db.Column(
        db.DateTime, nullable=False, default=utcnow, onupdate=utcnow
    )

    user = db.relationship("User", back_populates="savings_goals")
    transactions = db.relationship(
        "SavingsTransaction",
        back_populates="goal",
        lazy="dynamic",
        cascade="all, delete-orphan",
        passive_deletes=True,
    )


class SavingsTransaction(db.Model):
    """Contribution to or withdrawal from a savings goal (never an expense)."""

    __tablename__ = "savings_transactions"
    __table_args__ = (
        db.Index("ix_savings_tx_user_date", "user_id", "transaction_date"),
        db.Index("ix_savings_tx_goal_date", "goal_id", "transaction_date"),
        db.CheckConstraint("amount > 0", name="ck_savings_tx_amount_positive"),
        db.CheckConstraint(
            "transaction_type IN ('contribution','withdrawal')",
            name="ck_savings_tx_type",
        ),
    )

    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(
        db.Integer,
        db.ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    goal_id = db.Column(
        db.Integer,
        db.ForeignKey("savings_goals.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    amount = db.Column(db.Numeric(14, 2), nullable=False)
    transaction_type = db.Column(db.String(12), nullable=False, default="contribution")
    transaction_date = db.Column(db.Date, nullable=False, index=True)
    notes = db.Column(db.Text, nullable=False, default="")
    created_at = db.Column(db.DateTime, nullable=False, default=utcnow)

    user = db.relationship("User", back_populates="savings_transactions")
    goal = db.relationship("SavingsGoal", back_populates="transactions")


class Debt(db.Model):
    """Loan, credit card, or informal debt tracked per user."""

    __tablename__ = "debts"
    __table_args__ = (
        db.Index("ix_debts_user_status", "user_id", "status"),
        db.Index("ix_debts_user_due", "user_id", "due_date"),
        db.CheckConstraint(
            "original_principal > 0", name="ck_debts_principal_positive"
        ),
        db.CheckConstraint(
            "opening_outstanding_balance >= 0",
            name="ck_debts_opening_nonnegative",
        ),
        db.CheckConstraint(
            "annual_interest_rate >= 0", name="ck_debts_rate_nonnegative"
        ),
        db.CheckConstraint(
            "tenure_months >= 1 AND tenure_months <= 600",
            name="ck_debts_tenure_range",
        ),
        db.CheckConstraint("emi_amount >= 0", name="ck_debts_emi_nonnegative"),
        db.CheckConstraint(
            "status IN ('active','closed','archived')", name="ck_debts_status"
        ),
        db.CheckConstraint(
            "interest_method IN ('reducing_balance','flat_rate','revolving')",
            name="ck_debts_interest_method",
        ),
    )

    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(
        db.Integer,
        db.ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    lender_name = db.Column(db.String(120), nullable=False)
    loan_type = db.Column(db.String(40), nullable=False)
    original_principal = db.Column(db.Numeric(14, 2), nullable=False)
    opening_outstanding_balance = db.Column(db.Numeric(14, 2), nullable=False)
    annual_interest_rate = db.Column(
        db.Numeric(7, 3), nullable=False, default=Decimal("0.000")
    )
    interest_method = db.Column(
        db.String(20), nullable=False, default="reducing_balance"
    )
    tenure_months = db.Column(db.Integer, nullable=False)
    start_date = db.Column(db.Date, nullable=False)
    due_date = db.Column(db.Date, nullable=False)
    emi_amount = db.Column(
        db.Numeric(14, 2), nullable=False, default=Decimal("0.00")
    )
    minimum_payment = db.Column(
        db.Numeric(14, 2), nullable=False, default=Decimal("0.00")
    )
    notes = db.Column(db.Text, nullable=False, default="")
    status = db.Column(db.String(10), nullable=False, default="active")
    created_at = db.Column(db.DateTime, nullable=False, default=utcnow)
    updated_at = db.Column(
        db.DateTime, nullable=False, default=utcnow, onupdate=utcnow
    )

    user = db.relationship("User", back_populates="debts")
    payments = db.relationship(
        "DebtPayment",
        back_populates="debt",
        lazy="dynamic",
        cascade="all, delete-orphan",
        passive_deletes=True,
    )
    reminders = db.relationship("Reminder", back_populates="source_debt")


class DebtPayment(db.Model):
    """Repayment history for a debt; principal reduces liability, interest is expense."""

    __tablename__ = "debt_payments"
    __table_args__ = (
        db.Index("ix_debt_payments_debt_date", "debt_id", "payment_date"),
        db.Index("ix_debt_payments_user_date", "user_id", "payment_date"),
        db.UniqueConstraint(
            "debt_id",
            "payment_date",
            "payment_type",
            "amount",
            name="uq_debt_payments_duplicate_guard",
        ),
        db.CheckConstraint("amount > 0", name="ck_debt_payments_amount_positive"),
        db.CheckConstraint(
            "principal_component >= 0", name="ck_debt_payments_principal_nonnegative"
        ),
        db.CheckConstraint(
            "interest_component >= 0", name="ck_debt_payments_interest_nonnegative"
        ),
        db.CheckConstraint(
            "payment_type IN ('emi','partial','extra_principal','settlement')",
            name="ck_debt_payments_type",
        ),
    )

    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(
        db.Integer,
        db.ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    debt_id = db.Column(
        db.Integer,
        db.ForeignKey("debts.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    amount = db.Column(db.Numeric(14, 2), nullable=False)
    principal_component = db.Column(
        db.Numeric(14, 2), nullable=False, default=Decimal("0.00")
    )
    interest_component = db.Column(
        db.Numeric(14, 2), nullable=False, default=Decimal("0.00")
    )
    payment_type = db.Column(db.String(20), nullable=False, default="emi")
    payment_date = db.Column(db.Date, nullable=False, index=True)
    notes = db.Column(db.Text, nullable=False, default="")
    created_at = db.Column(db.DateTime, nullable=False, default=utcnow)

    user = db.relationship("User", back_populates="debt_payments")
    debt = db.relationship("Debt", back_populates="payments")


class Reminder(db.Model):
    """In-app bill/EMI reminder with read, paid, and snooze state."""

    __tablename__ = "reminders"
    __table_args__ = (
        db.Index("ix_reminders_user_due", "user_id", "due_date"),
        db.Index("ix_reminders_user_status", "user_id", "status"),
        db.UniqueConstraint(
            "user_id",
            "reminder_type",
            "title",
            "due_date",
            name="uq_reminders_user_type_title_due",
        ),
        db.CheckConstraint(
            "status IN ('pending','paid','dismissed')", name="ck_reminders_status"
        ),
        db.CheckConstraint(
            "reminder_type IN ('emi','credit_card','rent','electricity','internet','subscription','custom','other')",
            name="ck_reminders_type",
        ),
    )

    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(
        db.Integer,
        db.ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    title = db.Column(db.String(120), nullable=False)
    reminder_type = db.Column(db.String(20), nullable=False, default="custom")
    due_date = db.Column(db.Date, nullable=False, index=True)
    amount = db.Column(db.Numeric(14, 2), nullable=True)
    notes = db.Column(db.Text, nullable=False, default="")
    status = db.Column(db.String(12), nullable=False, default="pending")
    is_recurring = db.Column(db.Boolean, nullable=False, default=False)
    frequency = db.Column(db.String(12), nullable=False, default="none")
    recurrence_end_date = db.Column(db.Date, nullable=True)
    is_read = db.Column(db.Boolean, nullable=False, default=False)
    snooze_until = db.Column(db.Date, nullable=True)
    paid_at = db.Column(db.DateTime, nullable=True)
    source_debt_id = db.Column(
        db.Integer,
        db.ForeignKey("debts.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )
    created_at = db.Column(db.DateTime, nullable=False, default=utcnow)
    updated_at = db.Column(
        db.DateTime, nullable=False, default=utcnow, onupdate=utcnow
    )

    user = db.relationship("User", back_populates="reminders")
    source_debt = db.relationship("Debt", back_populates="reminders")

    @property
    def interval_label(self):
        from app.services.planning import reminder_interval_label

        return reminder_interval_label(self.due_date)


