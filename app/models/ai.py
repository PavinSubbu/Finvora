"""ASTRA AI conversation, memory, preview, and financial intelligence ORM models."""

from decimal import Decimal

from app.extensions import db
from app.models.constants import AI_LANGUAGES, AI_MESSAGE_ROLES, utcnow

class AIConversation(db.Model):
    """User-owned ASTRA chat conversation."""

    __tablename__ = "ai_conversations"
    __table_args__ = (
        db.Index(
            "ix_ai_conversations_user_updated", "user_id", "updated_at"
        ),
        db.Index(
            "ix_ai_conversations_user_archived_pinned",
            "user_id",
            "archived",
            "pinned",
        ),
    )

    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(
        db.Integer,
        db.ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    title = db.Column(
        db.String(120), nullable=False, default="New conversation"
    )
    pinned = db.Column(
        db.Boolean, nullable=False, default=False, server_default="0"
    )
    archived = db.Column(
        db.Boolean, nullable=False, default=False, server_default="0"
    )
    created_at = db.Column(db.DateTime, nullable=False, default=utcnow)
    updated_at = db.Column(
        db.DateTime, nullable=False, default=utcnow, onupdate=utcnow
    )

    user = db.relationship("User", back_populates="ai_conversations")
    messages = db.relationship(
        "AIMessage",
        back_populates="conversation",
        order_by="AIMessage.created_at, AIMessage.id",
        cascade="all, delete-orphan",
        passive_deletes=True,
        lazy="selectin",
    )


class AIMessage(db.Model):
    """User or assistant message in an ASTRA conversation (no hidden prompts)."""

    __tablename__ = "ai_messages"
    __table_args__ = (
        db.Index(
            "ix_ai_messages_conversation_created",
            "conversation_id",
            "created_at",
        ),
        db.Index("ix_ai_messages_user_created", "user_id", "created_at"),
        db.CheckConstraint(
            "role IN ('user','assistant')", name="ck_ai_messages_role"
        ),
    )

    id = db.Column(db.Integer, primary_key=True)
    conversation_id = db.Column(
        db.Integer,
        db.ForeignKey("ai_conversations.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    user_id = db.Column(
        db.Integer,
        db.ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    role = db.Column(db.String(16), nullable=False)
    content = db.Column(db.Text, nullable=False)
    language = db.Column(db.String(16), nullable=True)
    was_cancelled = db.Column(db.Boolean, nullable=False, default=False)
    # Optional safe structured card payload (preview reference or summary data).
    card_json = db.Column(db.Text, nullable=True)
    created_at = db.Column(db.DateTime, nullable=False, default=utcnow)

    conversation = db.relationship("AIConversation", back_populates="messages")
    user = db.relationship("User", back_populates="ai_messages")


class AIUserPreference(db.Model):
    """Per-user ASTRA language, greeting name, and retention preferences."""

    __tablename__ = "ai_user_preferences"
    __table_args__ = (
        db.CheckConstraint(
            "language IN ('auto','en','ta','tanglish')",
            name="ck_ai_user_preferences_language",
        ),
        db.CheckConstraint(
            "history_retention_days >= 0 AND history_retention_days <= 3650",
            name="ck_ai_user_preferences_retention",
        ),
    )

    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(
        db.Integer,
        db.ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False,
        unique=True,
        index=True,
    )
    language = db.Column(
        db.String(16), nullable=False, default="auto", server_default="auto"
    )
    display_name = db.Column(db.String(80), nullable=True)
    history_retention_days = db.Column(
        db.Integer, nullable=False, default=90, server_default="90"
    )
    concise_responses = db.Column(
        db.Boolean, nullable=False, default=False, server_default="0"
    )
    memory_enabled = db.Column(
        db.Boolean, nullable=False, default=True, server_default="1"
    )
    display_currency = db.Column(
        db.String(3), nullable=False, default="INR", server_default="INR"
    )
    created_at = db.Column(db.DateTime, nullable=False, default=utcnow)
    updated_at = db.Column(
        db.DateTime, nullable=False, default=utcnow, onupdate=utcnow
    )

    user = db.relationship("User", back_populates="ai_preference")


class AIUserMemory(db.Model):
    """Explicit, user-managed long-term ASTRA preference/fact memory.

    Only user-entered or explicitly confirmed safe facts are stored here.
    Sensitive values are never captured automatically.
    """

    __tablename__ = "ai_user_memories"
    __table_args__ = (
        db.UniqueConstraint(
            "user_id", "memory_key", name="uq_ai_user_memories_user_key"
        ),
        db.Index("ix_ai_user_memories_user_updated", "user_id", "updated_at"),
        db.CheckConstraint(
            "kind IN ('preference','fact','note')",
            name="ck_ai_user_memories_kind",
        ),
    )

    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(
        db.Integer,
        db.ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    memory_key = db.Column(db.String(80), nullable=False)
    kind = db.Column(
        db.String(20), nullable=False, default="preference",
        server_default="preference",
    )
    value = db.Column(db.String(500), nullable=False)
    created_at = db.Column(db.DateTime, nullable=False, default=utcnow)
    updated_at = db.Column(
        db.DateTime, nullable=False, default=utcnow, onupdate=utcnow
    )

    user = db.relationship("User", back_populates="ai_memories")


class AITransactionPreview(db.Model):
    """Server-side, user-owned, short-lived transaction preview awaiting confirm."""

    __tablename__ = "ai_transaction_previews"
    __table_args__ = (
        db.Index("ix_ai_previews_user_status", "user_id", "status"),
        db.Index("ix_ai_previews_user_created", "user_id", "created_at"),
        db.CheckConstraint(
            "action_type IN ('expense','income','savings_contribution','debt_payment','reminder')",
            name="ck_ai_previews_action_type",
        ),
        db.CheckConstraint(
            "status IN ('pending','confirmed','cancelled','expired')",
            name="ck_ai_previews_status",
        ),
    )

    id = db.Column(db.Integer, primary_key=True)
    token = db.Column(db.String(64), nullable=False, unique=True, index=True)
    user_id = db.Column(
        db.Integer,
        db.ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    conversation_id = db.Column(
        db.Integer,
        db.ForeignKey("ai_conversations.id", ondelete="CASCADE"),
        nullable=True,
        index=True,
    )
    action_type = db.Column(db.String(30), nullable=False)
    items_json = db.Column(db.Text, nullable=False, default="[]")
    result_json = db.Column(db.Text, nullable=True)
    status = db.Column(db.String(16), nullable=False, default="pending")
    expires_at = db.Column(db.DateTime, nullable=False)
    confirmed_at = db.Column(db.DateTime, nullable=True)
    created_at = db.Column(db.DateTime, nullable=False, default=utcnow)
    updated_at = db.Column(
        db.DateTime, nullable=False, default=utcnow, onupdate=utcnow
    )


class AIConversationContext(db.Model):
    """Short-lived structured follow-up context scoped to one conversation."""

    __tablename__ = "ai_conversation_contexts"
    __table_args__ = (
        db.UniqueConstraint(
            "conversation_id", name="uq_ai_contexts_conversation"
        ),
        db.Index("ix_ai_contexts_user_updated", "user_id", "updated_at"),
    )

    id = db.Column(db.Integer, primary_key=True)
    conversation_id = db.Column(
        db.Integer,
        db.ForeignKey("ai_conversations.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    user_id = db.Column(
        db.Integer,
        db.ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    intent = db.Column(db.String(40), nullable=True)
    category = db.Column(db.String(50), nullable=True)
    date_preset = db.Column(db.String(30), nullable=True)
    start_date = db.Column(db.Date, nullable=True)
    end_date = db.Column(db.Date, nullable=True)
    compare_preset = db.Column(db.String(30), nullable=True)
    compare_start_date = db.Column(db.Date, nullable=True)
    compare_end_date = db.Column(db.Date, nullable=True)
    selected_entity_type = db.Column(db.String(30), nullable=True)
    selected_entity_id = db.Column(db.Integer, nullable=True)
    created_at = db.Column(db.DateTime, nullable=False, default=utcnow)
    updated_at = db.Column(
        db.DateTime, nullable=False, default=utcnow, onupdate=utcnow
    )


class AICategoryPreference(db.Model):
    """Per-user learned category mapping from explicit user corrections."""

    __tablename__ = "ai_category_preferences"
    __table_args__ = (
        db.UniqueConstraint(
            "user_id", "keyword", name="uq_ai_category_pref_user_keyword"
        ),
        db.Index("ix_ai_category_pref_user", "user_id"),
    )

    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(
        db.Integer,
        db.ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    keyword = db.Column(db.String(120), nullable=False)
    category = db.Column(db.String(50), nullable=False)
    created_at = db.Column(db.DateTime, nullable=False, default=utcnow)
    updated_at = db.Column(
        db.DateTime, nullable=False, default=utcnow, onupdate=utcnow
    )


class AIActionAudit(db.Model):
    """Minimal metadata-only audit trail for confirmed ASTRA write actions."""

    __tablename__ = "ai_action_audits"
    __table_args__ = (
        db.Index("ix_ai_action_audits_user_created", "user_id", "created_at"),
        db.Index("ix_ai_action_audits_type_outcome", "action_type", "outcome"),
    )

    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(
        db.Integer,
        db.ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    action_type = db.Column(db.String(30), nullable=False)
    outcome = db.Column(db.String(20), nullable=False)
    item_count = db.Column(db.Integer, nullable=False, default=0)
    created_at = db.Column(db.DateTime, nullable=False, default=utcnow)


class AIAlertPreference(db.Model):
    """Per-user alert preferences, timezone, cooldown and discretionary categories."""

    __tablename__ = "ai_alert_preferences"
    __table_args__ = (
        db.UniqueConstraint("user_id", name="uq_ai_alert_preferences_user"),
        db.CheckConstraint(
            "budget_alert_threshold >= 1 AND budget_alert_threshold <= 200",
            name="ck_ai_alert_pref_budget_threshold",
        ),
        db.CheckConstraint(
            "cooldown_minutes >= 0 AND cooldown_minutes <= 10080",
            name="ck_ai_alert_pref_cooldown",
        ),
        db.CheckConstraint(
            "snooze_hours >= 1 AND snooze_hours <= 720",
            name="ck_ai_alert_pref_snooze",
        ),
        db.CheckConstraint(
            "budget_overrun_buffer_days >= 1 AND budget_overrun_buffer_days <= 31",
            name="ck_ai_alert_pref_buffer_days",
        ),
    )

    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(
        db.Integer,
        db.ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    budget_alert_threshold = db.Column(db.Integer, nullable=False, default=80)
    cooldown_minutes = db.Column(db.Integer, nullable=False, default=360)
    snooze_hours = db.Column(db.Integer, nullable=False, default=24)
    budget_overrun_buffer_days = db.Column(db.Integer, nullable=False, default=3)
    timezone = db.Column(db.String(64), nullable=False, default="Asia/Kolkata")
    enabled_json = db.Column(db.Text, nullable=False, default="{}")
    discretionary_categories_json = db.Column(
        db.Text, nullable=False, default='["Shopping", "Others"]'
    )
    created_at = db.Column(db.DateTime, nullable=False, default=utcnow)
    updated_at = db.Column(
        db.DateTime, nullable=False, default=utcnow, onupdate=utcnow
    )

    user = db.relationship("User", backref=db.backref("alert_preference", uselist=False))


class AIAlert(db.Model):
    """Deterministic in-app financial alert with lifecycle state."""

    __tablename__ = "ai_alerts"
    __table_args__ = (
        db.UniqueConstraint("user_id", "fingerprint", name="uq_ai_alerts_user_fingerprint"),
        db.Index("ix_ai_alerts_user_status", "user_id", "status"),
        db.Index("ix_ai_alerts_user_created", "user_id", "created_at"),
        db.CheckConstraint(
            "priority IN ('Information','Low','Medium','High')",
            name="ck_ai_alerts_priority",
        ),
        db.CheckConstraint(
            "status IN ('unread','read','dismissed')",
            name="ck_ai_alerts_status",
        ),
    )

    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(
        db.Integer,
        db.ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    fingerprint = db.Column(db.String(64), nullable=False)
    category = db.Column(db.String(40), nullable=False, default="other")
    priority = db.Column(db.String(12), nullable=False, default="Information")
    title = db.Column(db.String(160), nullable=False)
    message = db.Column(db.Text, nullable=False, default="")
    data_json = db.Column(db.Text, nullable=False, default="{}")
    status = db.Column(db.String(12), nullable=False, default="unread")
    snoozed_until = db.Column(db.DateTime, nullable=True)
    first_triggered_at = db.Column(db.DateTime, nullable=False, default=utcnow)
    last_triggered_at = db.Column(db.DateTime, nullable=False, default=utcnow)
    created_at = db.Column(db.DateTime, nullable=False, default=utcnow)
    updated_at = db.Column(
        db.DateTime, nullable=False, default=utcnow, onupdate=utcnow
    )

    user = db.relationship("User", back_populates="ai_alerts")


class AIAnomalyDecision(db.Model):
    """Persisted expected/dismissed decision for a deterministic anomaly fingerprint."""

    __tablename__ = "ai_anomaly_decisions"
    __table_args__ = (
        db.UniqueConstraint(
            "user_id", "alert_fingerprint", name="uq_ai_anomaly_decision_user_fp"
        ),
        db.Index("ix_ai_anomaly_decisions_user", "user_id"),
        db.CheckConstraint(
            "decision IN ('expected','dismissed')",
            name="ck_ai_anomaly_decisions_decision",
        ),
    )

    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(
        db.Integer,
        db.ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    alert_fingerprint = db.Column(db.String(64), nullable=False)
    decision = db.Column(db.String(16), nullable=False)
    note = db.Column(db.String(500), nullable=False, default="")
    created_at = db.Column(db.DateTime, nullable=False, default=utcnow)
    updated_at = db.Column(
        db.DateTime, nullable=False, default=utcnow, onupdate=utcnow
    )


class AIInsight(db.Model):
    """User-owned cached insight/snapshot payload with calculation version."""

    __tablename__ = "ai_insights"
    __table_args__ = (
        db.UniqueConstraint(
            "user_id", "fingerprint", name="uq_ai_insights_user_fingerprint"
        ),
        db.Index("ix_ai_insights_user_type", "user_id", "insight_type"),
        db.Index("ix_ai_insights_user_period", "user_id", "period_start", "period_end"),
    )

    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(
        db.Integer,
        db.ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    fingerprint = db.Column(db.String(64), nullable=False)
    insight_type = db.Column(db.String(40), nullable=False)
    title = db.Column(db.String(160), nullable=False)
    summary = db.Column(db.Text, nullable=False, default="")
    data_json = db.Column(db.Text, nullable=False, default="{}")
    period_start = db.Column(db.Date, nullable=True)
    period_end = db.Column(db.Date, nullable=True)
    calculation_version = db.Column(db.String(24), nullable=False)
    created_at = db.Column(db.DateTime, nullable=False, default=utcnow)
    updated_at = db.Column(
        db.DateTime, nullable=False, default=utcnow, onupdate=utcnow
    )

    user = db.relationship("User", back_populates="ai_insights")


class FinancialHealthSnapshot(db.Model):
    """Monthly financial health score snapshot (deduplicated per version)."""

    __tablename__ = "financial_health_snapshots"
    __table_args__ = (
        db.UniqueConstraint(
            "user_id",
            "year",
            "month",
            "calculation_version",
            name="uq_fin_health_snapshot_user_month_version",
        ),
        db.Index("ix_fin_health_snapshots_user_date", "user_id", "as_of_date"),
    )

    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(
        db.Integer,
        db.ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    as_of_date = db.Column(db.Date, nullable=False)
    year = db.Column(db.Integer, nullable=False)
    month = db.Column(db.Integer, nullable=False)
    score = db.Column(db.Numeric(5, 2), nullable=True)
    band = db.Column(db.String(30), nullable=False)
    components_json = db.Column(db.Text, nullable=False, default="[]")
    factors_json = db.Column(db.Text, nullable=False, default="[]")
    calculation_version = db.Column(db.String(24), nullable=False)
    created_at = db.Column(db.DateTime, nullable=False, default=utcnow)
    updated_at = db.Column(
        db.DateTime, nullable=False, default=utcnow, onupdate=utcnow
    )

    user = db.relationship("User", back_populates="financial_health_snapshots")


class ForecastSnapshot(db.Model):
    """Forecast result snapshot with method, reliability and interval metadata."""

    __tablename__ = "forecast_snapshots"
    __table_args__ = (
        db.UniqueConstraint(
            "user_id",
            "as_of_date",
            "horizon",
            "method",
            "calculation_version",
            name="uq_forecast_snapshot_user_date_horizon_method_version",
        ),
        db.Index("ix_forecast_snapshots_user_created", "user_id", "created_at"),
    )

    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(
        db.Integer,
        db.ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    as_of_date = db.Column(db.Date, nullable=False)
    horizon = db.Column(db.String(30), nullable=False)
    method = db.Column(db.String(40), nullable=False)
    predicted_total = db.Column(
        db.Numeric(14, 2), nullable=False, default=Decimal("0.00")
    )
    interval_low = db.Column(db.Numeric(14, 2), nullable=True)
    interval_high = db.Column(db.Numeric(14, 2), nullable=True)
    reliability = db.Column(db.String(30), nullable=False)
    details_json = db.Column(db.Text, nullable=False, default="{}")
    calculation_version = db.Column(db.String(24), nullable=False)
    created_at = db.Column(db.DateTime, nullable=False, default=utcnow)
    updated_at = db.Column(
        db.DateTime, nullable=False, default=utcnow, onupdate=utcnow
    )

    user = db.relationship("User", back_populates="forecast_snapshots")


class MonthlyFinancialSummary(db.Model):
    """Explainable monthly summary with deterministic/optional local narrative."""

    __tablename__ = "monthly_financial_summaries"
    __table_args__ = (
        db.UniqueConstraint(
            "user_id",
            "year",
            "month",
            "calculation_version",
            name="uq_monthly_summary_user_month_version",
        ),
        db.Index("ix_monthly_summaries_user_period", "user_id", "year", "month"),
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
    summary_json = db.Column(db.Text, nullable=False, default="{}")
    narrative_text = db.Column(db.Text, nullable=False, default="")
    source = db.Column(db.String(16), nullable=False, default="deterministic")
    calculation_version = db.Column(db.String(24), nullable=False)
    generated_at = db.Column(db.DateTime, nullable=False, default=utcnow)
    updated_at = db.Column(
        db.DateTime, nullable=False, default=utcnow, onupdate=utcnow
    )

    user = db.relationship("User", back_populates="monthly_summaries")


