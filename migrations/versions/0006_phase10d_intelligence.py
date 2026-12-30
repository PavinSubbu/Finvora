"""Phase 10D: ASTRA forecast, insights, alerts, health and summary tables.

Revision ID: 0006_phase10d_intelligence
Revises: 0005_phase10c_finance
Create Date: 2026-12-29
"""

from alembic import op
import sqlalchemy as sa

revision = "0006_phase10d_intelligence"
down_revision = "0005_phase10c_finance"
branch_labels = None
depends_on = None


def _table_exists(inspector, name):
    return name in inspector.get_table_names()


def upgrade():
    bind = op.get_bind()
    inspector = sa.inspect(bind)

    if not _table_exists(inspector, "ai_alert_preferences"):
        op.create_table(
            "ai_alert_preferences",
            sa.Column("id", sa.Integer(), primary_key=True),
            sa.Column(
                "user_id",
                sa.Integer(),
                sa.ForeignKey("users.id", ondelete="CASCADE"),
                nullable=False,
            ),
            sa.Column("budget_alert_threshold", sa.Integer(), nullable=False, server_default="80"),
            sa.Column("cooldown_minutes", sa.Integer(), nullable=False, server_default="360"),
            sa.Column("snooze_hours", sa.Integer(), nullable=False, server_default="24"),
            sa.Column("budget_overrun_buffer_days", sa.Integer(), nullable=False, server_default="3"),
            sa.Column("timezone", sa.String(length=64), nullable=False, server_default="Asia/Kolkata"),
            sa.Column("enabled_json", sa.Text(), nullable=False, server_default="{}"),
            sa.Column(
                "discretionary_categories_json",
                sa.Text(),
                nullable=False,
                server_default='["Shopping", "Others"]',
            ),
            sa.Column("created_at", sa.DateTime(), nullable=False),
            sa.Column("updated_at", sa.DateTime(), nullable=False),
            sa.UniqueConstraint("user_id", name="uq_ai_alert_preferences_user"),
            sa.CheckConstraint(
                "budget_alert_threshold >= 1 AND budget_alert_threshold <= 200",
                name="ck_ai_alert_pref_budget_threshold",
            ),
            sa.CheckConstraint(
                "cooldown_minutes >= 0 AND cooldown_minutes <= 10080",
                name="ck_ai_alert_pref_cooldown",
            ),
            sa.CheckConstraint(
                "snooze_hours >= 1 AND snooze_hours <= 720",
                name="ck_ai_alert_pref_snooze",
            ),
            sa.CheckConstraint(
                "budget_overrun_buffer_days >= 1 AND budget_overrun_buffer_days <= 31",
                name="ck_ai_alert_pref_buffer_days",
            ),
        )
        op.create_index("ix_ai_alert_preferences_user_id", "ai_alert_preferences", ["user_id"])

    if not _table_exists(inspector, "ai_alerts"):
        op.create_table(
            "ai_alerts",
            sa.Column("id", sa.Integer(), primary_key=True),
            sa.Column("user_id", sa.Integer(), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
            sa.Column("fingerprint", sa.String(length=64), nullable=False),
            sa.Column("category", sa.String(length=40), nullable=False, server_default="other"),
            sa.Column("priority", sa.String(length=12), nullable=False, server_default="Information"),
            sa.Column("title", sa.String(length=160), nullable=False),
            sa.Column("message", sa.Text(), nullable=False, server_default=""),
            sa.Column("data_json", sa.Text(), nullable=False, server_default="{}"),
            sa.Column("status", sa.String(length=12), nullable=False, server_default="unread"),
            sa.Column("snoozed_until", sa.DateTime(), nullable=True),
            sa.Column("first_triggered_at", sa.DateTime(), nullable=False),
            sa.Column("last_triggered_at", sa.DateTime(), nullable=False),
            sa.Column("created_at", sa.DateTime(), nullable=False),
            sa.Column("updated_at", sa.DateTime(), nullable=False),
            sa.UniqueConstraint("user_id", "fingerprint", name="uq_ai_alerts_user_fingerprint"),
            sa.CheckConstraint(
                "priority IN ('Information','Low','Medium','High')",
                name="ck_ai_alerts_priority",
            ),
            sa.CheckConstraint(
                "status IN ('unread','read','dismissed')", name="ck_ai_alerts_status"
            ),
        )
        op.create_index("ix_ai_alerts_user_id", "ai_alerts", ["user_id"])
        op.create_index("ix_ai_alerts_user_status", "ai_alerts", ["user_id", "status"])
        op.create_index("ix_ai_alerts_user_created", "ai_alerts", ["user_id", "created_at"])

    if not _table_exists(inspector, "ai_anomaly_decisions"):
        op.create_table(
            "ai_anomaly_decisions",
            sa.Column("id", sa.Integer(), primary_key=True),
            sa.Column("user_id", sa.Integer(), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
            sa.Column("alert_fingerprint", sa.String(length=64), nullable=False),
            sa.Column("decision", sa.String(length=16), nullable=False),
            sa.Column("note", sa.String(length=500), nullable=False, server_default=""),
            sa.Column("created_at", sa.DateTime(), nullable=False),
            sa.Column("updated_at", sa.DateTime(), nullable=False),
            sa.UniqueConstraint(
                "user_id", "alert_fingerprint", name="uq_ai_anomaly_decision_user_fp"
            ),
            sa.CheckConstraint(
                "decision IN ('expected','dismissed')",
                name="ck_ai_anomaly_decisions_decision",
            ),
        )
        op.create_index("ix_ai_anomaly_decisions_user_id", "ai_anomaly_decisions", ["user_id"])
        op.create_index("ix_ai_anomaly_decisions_user", "ai_anomaly_decisions", ["user_id"])

    if not _table_exists(inspector, "ai_insights"):
        op.create_table(
            "ai_insights",
            sa.Column("id", sa.Integer(), primary_key=True),
            sa.Column("user_id", sa.Integer(), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
            sa.Column("fingerprint", sa.String(length=64), nullable=False),
            sa.Column("insight_type", sa.String(length=40), nullable=False),
            sa.Column("title", sa.String(length=160), nullable=False),
            sa.Column("summary", sa.Text(), nullable=False, server_default=""),
            sa.Column("data_json", sa.Text(), nullable=False, server_default="{}"),
            sa.Column("period_start", sa.Date(), nullable=True),
            sa.Column("period_end", sa.Date(), nullable=True),
            sa.Column("calculation_version", sa.String(length=24), nullable=False),
            sa.Column("created_at", sa.DateTime(), nullable=False),
            sa.Column("updated_at", sa.DateTime(), nullable=False),
            sa.UniqueConstraint("user_id", "fingerprint", name="uq_ai_insights_user_fingerprint"),
        )
        op.create_index("ix_ai_insights_user_id", "ai_insights", ["user_id"])
        op.create_index("ix_ai_insights_user_type", "ai_insights", ["user_id", "insight_type"])
        op.create_index(
            "ix_ai_insights_user_period", "ai_insights", ["user_id", "period_start", "period_end"]
        )

    if not _table_exists(inspector, "financial_health_snapshots"):
        op.create_table(
            "financial_health_snapshots",
            sa.Column("id", sa.Integer(), primary_key=True),
            sa.Column("user_id", sa.Integer(), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
            sa.Column("as_of_date", sa.Date(), nullable=False),
            sa.Column("year", sa.Integer(), nullable=False),
            sa.Column("month", sa.Integer(), nullable=False),
            sa.Column("score", sa.Numeric(5, 2), nullable=True),
            sa.Column("band", sa.String(length=30), nullable=False),
            sa.Column("components_json", sa.Text(), nullable=False, server_default="[]"),
            sa.Column("factors_json", sa.Text(), nullable=False, server_default="[]"),
            sa.Column("calculation_version", sa.String(length=24), nullable=False),
            sa.Column("created_at", sa.DateTime(), nullable=False),
            sa.Column("updated_at", sa.DateTime(), nullable=False),
            sa.UniqueConstraint(
                "user_id",
                "year",
                "month",
                "calculation_version",
                name="uq_fin_health_snapshot_user_month_version",
            ),
        )
        op.create_index("ix_financial_health_snapshots_user_id", "financial_health_snapshots", ["user_id"])
        op.create_index(
            "ix_fin_health_snapshots_user_date", "financial_health_snapshots", ["user_id", "as_of_date"]
        )

    if not _table_exists(inspector, "forecast_snapshots"):
        op.create_table(
            "forecast_snapshots",
            sa.Column("id", sa.Integer(), primary_key=True),
            sa.Column("user_id", sa.Integer(), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
            sa.Column("as_of_date", sa.Date(), nullable=False),
            sa.Column("horizon", sa.String(length=30), nullable=False),
            sa.Column("method", sa.String(length=40), nullable=False),
            sa.Column("predicted_total", sa.Numeric(14, 2), nullable=False, server_default="0"),
            sa.Column("interval_low", sa.Numeric(14, 2), nullable=True),
            sa.Column("interval_high", sa.Numeric(14, 2), nullable=True),
            sa.Column("reliability", sa.String(length=30), nullable=False),
            sa.Column("details_json", sa.Text(), nullable=False, server_default="{}"),
            sa.Column("calculation_version", sa.String(length=24), nullable=False),
            sa.Column("created_at", sa.DateTime(), nullable=False),
            sa.Column("updated_at", sa.DateTime(), nullable=False),
            sa.UniqueConstraint(
                "user_id",
                "as_of_date",
                "horizon",
                "method",
                "calculation_version",
                name="uq_forecast_snapshot_user_date_horizon_method_version",
            ),
        )
        op.create_index("ix_forecast_snapshots_user_id", "forecast_snapshots", ["user_id"])
        op.create_index(
            "ix_forecast_snapshots_user_created", "forecast_snapshots", ["user_id", "created_at"]
        )

    if not _table_exists(inspector, "monthly_financial_summaries"):
        op.create_table(
            "monthly_financial_summaries",
            sa.Column("id", sa.Integer(), primary_key=True),
            sa.Column("user_id", sa.Integer(), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
            sa.Column("year", sa.Integer(), nullable=False),
            sa.Column("month", sa.Integer(), nullable=False),
            sa.Column("summary_json", sa.Text(), nullable=False, server_default="{}"),
            sa.Column("narrative_text", sa.Text(), nullable=False, server_default=""),
            sa.Column("source", sa.String(length=16), nullable=False, server_default="deterministic"),
            sa.Column("calculation_version", sa.String(length=24), nullable=False),
            sa.Column("generated_at", sa.DateTime(), nullable=False),
            sa.Column("updated_at", sa.DateTime(), nullable=False),
            sa.UniqueConstraint(
                "user_id",
                "year",
                "month",
                "calculation_version",
                name="uq_monthly_summary_user_month_version",
            ),
        )
        op.create_index("ix_monthly_financial_summaries_user_id", "monthly_financial_summaries", ["user_id"])
        op.create_index(
            "ix_monthly_summaries_user_period",
            "monthly_financial_summaries",
            ["user_id", "year", "month"],
        )


def downgrade():
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    for table_name in (
        "monthly_financial_summaries",
        "forecast_snapshots",
        "financial_health_snapshots",
        "ai_insights",
        "ai_anomaly_decisions",
        "ai_alerts",
        "ai_alert_preferences",
    ):
        if _table_exists(inspector, table_name):
            op.drop_table(table_name)
