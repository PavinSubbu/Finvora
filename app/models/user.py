"""User, authentication token, and rate-limit ORM models."""

from flask_login import UserMixin
import sqlalchemy as sa
from werkzeug.security import check_password_hash, generate_password_hash

from app.extensions import db
from app.models.constants import CURRENCIES, THEMES, utcnow

class User(UserMixin, db.Model):
    """Registered Finvora account."""

    __tablename__ = "users"

    id = db.Column(db.Integer, primary_key=True)
    full_name = db.Column(db.String(120), nullable=False)
    email = db.Column(db.String(255), nullable=False, unique=True, index=True)
    password_hash = db.Column(db.String(255), nullable=False)
    created_at = db.Column(db.DateTime, nullable=False, default=utcnow)
    updated_at = db.Column(
        db.DateTime, nullable=False, default=utcnow, onupdate=utcnow
    )
    last_login = db.Column(db.DateTime, nullable=True)
    last_login_ip = db.Column(db.String(45), nullable=True)
    last_login_user_agent = db.Column(db.String(255), nullable=True)
    is_active = db.Column(db.Boolean, nullable=False, default=True)
    email_verified = db.Column(db.Boolean, nullable=False, default=False)
    currency = db.Column(db.String(3), nullable=False, default="INR")
    theme = db.Column(db.String(10), nullable=False, default="light")
    # Incremented on password reset/change and "logout all devices" so older
    # session cookies stop working immediately.
    session_version = db.Column(db.Integer, nullable=False, default=1)
    # Isolated per-visitor guest demo session metadata (never shared).
    is_guest = db.Column(
        db.Boolean, nullable=False, default=False, server_default=sa.false()
    )
    demo_expires_at = db.Column(db.DateTime, nullable=True, index=True)
    # Existing migrated accounts default True; new registrations default False.
    onboarding_completed = db.Column(
        db.Boolean, nullable=False, default=False, server_default=sa.true()
    )

    expenses = db.relationship(
        "Expense",
        back_populates="user",
        lazy="dynamic",
        cascade="all, delete-orphan",
        passive_deletes=True,
    )
    budgets = db.relationship(
        "Budget",
        back_populates="user",
        lazy="dynamic",
        cascade="all, delete-orphan",
        passive_deletes=True,
    )
    incomes = db.relationship(
        "Income",
        back_populates="user",
        lazy="dynamic",
        cascade="all, delete-orphan",
        passive_deletes=True,
    )
    recurring_incomes = db.relationship(
        "RecurringIncome",
        back_populates="user",
        lazy="dynamic",
        cascade="all, delete-orphan",
        passive_deletes=True,
    )
    savings_goals = db.relationship(
        "SavingsGoal",
        back_populates="user",
        lazy="dynamic",
        cascade="all, delete-orphan",
        passive_deletes=True,
    )
    savings_transactions = db.relationship(
        "SavingsTransaction",
        back_populates="user",
        lazy="dynamic",
        cascade="all, delete-orphan",
        passive_deletes=True,
    )
    debts = db.relationship(
        "Debt",
        back_populates="user",
        lazy="dynamic",
        cascade="all, delete-orphan",
        passive_deletes=True,
    )
    debt_payments = db.relationship(
        "DebtPayment",
        back_populates="user",
        lazy="dynamic",
        cascade="all, delete-orphan",
        passive_deletes=True,
    )
    reminders = db.relationship(
        "Reminder",
        back_populates="user",
        lazy="dynamic",
        cascade="all, delete-orphan",
        passive_deletes=True,
    )
    ai_conversations = db.relationship(
        "AIConversation",
        back_populates="user",
        lazy="dynamic",
        cascade="all, delete-orphan",
        passive_deletes=True,
    )
    ai_messages = db.relationship(
        "AIMessage",
        back_populates="user",
        lazy="dynamic",
        cascade="all, delete-orphan",
        passive_deletes=True,
    )
    ai_preference = db.relationship(
        "AIUserPreference",
        back_populates="user",
        uselist=False,
        cascade="all, delete-orphan",
        passive_deletes=True,
    )
    ai_memories = db.relationship(
        "AIUserMemory",
        back_populates="user",
        lazy="dynamic",
        cascade="all, delete-orphan",
        passive_deletes=True,
    )
    ai_alerts = db.relationship(
        "AIAlert",
        back_populates="user",
        lazy="dynamic",
        cascade="all, delete-orphan",
        passive_deletes=True,
    )
    ai_insights = db.relationship(
        "AIInsight",
        back_populates="user",
        lazy="dynamic",
        cascade="all, delete-orphan",
        passive_deletes=True,
    )
    financial_health_snapshots = db.relationship(
        "FinancialHealthSnapshot",
        back_populates="user",
        lazy="dynamic",
        cascade="all, delete-orphan",
        passive_deletes=True,
    )
    forecast_snapshots = db.relationship(
        "ForecastSnapshot",
        back_populates="user",
        lazy="dynamic",
        cascade="all, delete-orphan",
        passive_deletes=True,
    )
    monthly_summaries = db.relationship(
        "MonthlyFinancialSummary",
        back_populates="user",
        lazy="dynamic",
        cascade="all, delete-orphan",
        passive_deletes=True,
    )
    receipt_scans = db.relationship(
        "ReceiptScan",
        back_populates="user",
        lazy="dynamic",
        cascade="all, delete-orphan",
        passive_deletes=True,
    )

    def get_id(self):
        """Include session_version so remember cookies die on password changes."""
        return f"{self.id}:{self.session_version or 1}"

    def set_password(self, password):
        # Werkzeug's scrypt implementation stores a per-password random salt.
        self.password_hash = generate_password_hash(password, method="scrypt")

    def check_password(self, password):
        if not self.password_hash:
            return False
        return check_password_hash(self.password_hash, password)

    @property
    def is_demo_expired(self):
        if not self.is_guest:
            return False
        if self.demo_expires_at is None:
            return True
        return self.demo_expires_at <= utcnow()

    @property
    def demo_remaining_seconds(self):
        if not self.is_guest or self.demo_expires_at is None:
            return 0
        return max(0, int((self.demo_expires_at - utcnow()).total_seconds()))

    @property
    def display_currency_symbol(self):
        return CURRENCIES.get(self.currency, "₹")

    @property
    def initials(self):
        parts = [part for part in (self.full_name or "").split() if part]
        if not parts:
            return "U"
        if len(parts) == 1:
            return parts[0][:2].upper()
        return (parts[0][0] + parts[-1][0]).upper()

    def __repr__(self):
        return f"<User id={self.id} email={self.email!r}>"



class PasswordResetToken(db.Model):
    """Single-use password reset token; only a SHA-256 hash is persisted."""

    __tablename__ = "password_reset_tokens"

    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(
        db.Integer,
        db.ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    token_hash = db.Column(db.String(64), nullable=False, unique=True, index=True)
    expires_at = db.Column(db.DateTime, nullable=False)
    used_at = db.Column(db.DateTime, nullable=True)
    created_at = db.Column(db.DateTime, nullable=False, default=utcnow)
    request_ip = db.Column(db.String(45), nullable=True)

    user = db.relationship("User")


class RateLimit(db.Model):
    """Database-backed auth rate-limit buckets (works across Gunicorn workers)."""

    __tablename__ = "rate_limits"
    __table_args__ = (
        db.UniqueConstraint("scope", "key", name="uq_rate_limits_scope_key"),
    )

    id = db.Column(db.Integer, primary_key=True)
    scope = db.Column(db.String(40), nullable=False)
    key = db.Column(db.String(255), nullable=False)
    attempts = db.Column(db.Integer, nullable=False, default=0)
    window_started_at = db.Column(db.DateTime, nullable=False, default=utcnow)
    locked_until = db.Column(db.DateTime, nullable=True)
    updated_at = db.Column(
        db.DateTime, nullable=False, default=utcnow, onupdate=utcnow
    )


