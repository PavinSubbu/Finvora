"""Phase 10B: ASTRA conversations, messages and user preferences.

Revision ID: 0004_phase10_astra
Revises: 0003_phase9_planning
Create Date: 2026-12-28
"""

from alembic import op
import sqlalchemy as sa

revision = "0004_phase10_astra"
down_revision = "0003_phase9_planning"
branch_labels = None
depends_on = None


def _table_exists(inspector, name):
    return name in inspector.get_table_names()


def upgrade():
    bind = op.get_bind()
    inspector = sa.inspect(bind)

    if not _table_exists(inspector, "ai_conversations"):
        op.create_table(
            "ai_conversations",
            sa.Column("id", sa.Integer(), primary_key=True),
            sa.Column(
                "user_id",
                sa.Integer(),
                sa.ForeignKey("users.id", ondelete="CASCADE"),
                nullable=False,
            ),
            sa.Column("title", sa.String(length=120), nullable=False),
            sa.Column("created_at", sa.DateTime(), nullable=False),
            sa.Column("updated_at", sa.DateTime(), nullable=False),
        )
        op.create_index(
            "ix_ai_conversations_user_id",
            "ai_conversations",
            ["user_id"],
        )
        op.create_index(
            "ix_ai_conversations_user_updated",
            "ai_conversations",
            ["user_id", "updated_at"],
        )

    if not _table_exists(inspector, "ai_messages"):
        op.create_table(
            "ai_messages",
            sa.Column("id", sa.Integer(), primary_key=True),
            sa.Column(
                "conversation_id",
                sa.Integer(),
                sa.ForeignKey("ai_conversations.id", ondelete="CASCADE"),
                nullable=False,
            ),
            sa.Column(
                "user_id",
                sa.Integer(),
                sa.ForeignKey("users.id", ondelete="CASCADE"),
                nullable=False,
            ),
            sa.Column("role", sa.String(length=16), nullable=False),
            sa.Column("content", sa.Text(), nullable=False),
            sa.Column("language", sa.String(length=16), nullable=True),
            sa.Column("was_cancelled", sa.Boolean(), nullable=False),
            sa.Column("created_at", sa.DateTime(), nullable=False),
            sa.CheckConstraint(
                "role IN ('user','assistant')", name="ck_ai_messages_role"
            ),
        )
        op.create_index(
            "ix_ai_messages_conversation_id",
            "ai_messages",
            ["conversation_id"],
        )
        op.create_index(
            "ix_ai_messages_user_id",
            "ai_messages",
            ["user_id"],
        )
        op.create_index(
            "ix_ai_messages_conversation_created",
            "ai_messages",
            ["conversation_id", "created_at"],
        )
        op.create_index(
            "ix_ai_messages_user_created",
            "ai_messages",
            ["user_id", "created_at"],
        )

    if not _table_exists(inspector, "ai_user_preferences"):
        op.create_table(
            "ai_user_preferences",
            sa.Column("id", sa.Integer(), primary_key=True),
            sa.Column(
                "user_id",
                sa.Integer(),
                sa.ForeignKey("users.id", ondelete="CASCADE"),
                nullable=False,
            ),
            sa.Column(
                "language",
                sa.String(length=16),
                nullable=False,
                server_default="auto",
            ),
            sa.Column("display_name", sa.String(length=80), nullable=True),
            sa.Column(
                "history_retention_days",
                sa.Integer(),
                nullable=False,
                server_default="90",
            ),
            sa.Column("created_at", sa.DateTime(), nullable=False),
            sa.Column("updated_at", sa.DateTime(), nullable=False),
            sa.CheckConstraint(
                "language IN ('auto','en','ta','tanglish')",
                name="ck_ai_user_preferences_language",
            ),
            sa.CheckConstraint(
                "history_retention_days >= 0 AND history_retention_days <= 3650",
                name="ck_ai_user_preferences_retention",
            ),
        )
        op.create_index(
            "ix_ai_user_preferences_user_id",
            "ai_user_preferences",
            ["user_id"],
            unique=True,
        )


def downgrade():
    bind = op.get_bind()
    inspector = sa.inspect(bind)

    for table_name in (
        "ai_user_preferences",
        "ai_messages",
        "ai_conversations",
    ):
        if _table_exists(inspector, table_name):
            op.drop_table(table_name)
