"""Phase 10E: ASTRA memory, conversation organization and display preferences.

Revision ID: 0007_phase10e_astra
Revises: 0006_phase10d_intelligence
Create Date: 2026-12-30
"""

from alembic import op
import sqlalchemy as sa

revision = "0007_phase10e_astra"
down_revision = "0006_phase10d_intelligence"
branch_labels = None
depends_on = None


def _table_exists(inspector, name):
    return name in inspector.get_table_names()


def _columns(inspector, table):
    if not _table_exists(inspector, table):
        return set()
    return {column["name"] for column in inspector.get_columns(table)}


def _indexes(inspector, table):
    if not _table_exists(inspector, table):
        return set()
    return {index["name"] for index in inspector.get_indexes(table)}


def upgrade():
    bind = op.get_bind()
    inspector = sa.inspect(bind)

    conversation_columns = _columns(inspector, "ai_conversations")
    if conversation_columns:
        if "pinned" not in conversation_columns:
            op.add_column(
                "ai_conversations",
                sa.Column(
                    "pinned",
                    sa.Boolean(),
                    nullable=False,
                    server_default=sa.false(),
                ),
            )
        if "archived" not in conversation_columns:
            op.add_column(
                "ai_conversations",
                sa.Column(
                    "archived",
                    sa.Boolean(),
                    nullable=False,
                    server_default=sa.false(),
                ),
            )
        indexes = _indexes(inspector, "ai_conversations")
        if "ix_ai_conversations_user_archived_pinned" not in indexes:
            op.create_index(
                "ix_ai_conversations_user_archived_pinned",
                "ai_conversations",
                ["user_id", "archived", "pinned"],
            )

    preference_columns = _columns(inspector, "ai_user_preferences")
    if preference_columns:
        if "concise_responses" not in preference_columns:
            op.add_column(
                "ai_user_preferences",
                sa.Column(
                    "concise_responses",
                    sa.Boolean(),
                    nullable=False,
                    server_default=sa.false(),
                ),
            )
        if "memory_enabled" not in preference_columns:
            op.add_column(
                "ai_user_preferences",
                sa.Column(
                    "memory_enabled",
                    sa.Boolean(),
                    nullable=False,
                    server_default=sa.true(),
                ),
            )
        if "display_currency" not in preference_columns:
            op.add_column(
                "ai_user_preferences",
                sa.Column(
                    "display_currency",
                    sa.String(length=3),
                    nullable=False,
                    server_default="INR",
                ),
            )

    if not _table_exists(inspector, "ai_user_memories"):
        op.create_table(
            "ai_user_memories",
            sa.Column("id", sa.Integer(), primary_key=True),
            sa.Column(
                "user_id",
                sa.Integer(),
                sa.ForeignKey("users.id", ondelete="CASCADE"),
                nullable=False,
            ),
            sa.Column("memory_key", sa.String(length=80), nullable=False),
            sa.Column(
                "kind",
                sa.String(length=20),
                nullable=False,
                server_default="preference",
            ),
            sa.Column("value", sa.String(length=500), nullable=False),
            sa.Column("created_at", sa.DateTime(), nullable=False),
            sa.Column("updated_at", sa.DateTime(), nullable=False),
            sa.UniqueConstraint(
                "user_id", "memory_key", name="uq_ai_user_memories_user_key"
            ),
            sa.CheckConstraint(
                "kind IN ('preference','fact','note')",
                name="ck_ai_user_memories_kind",
            ),
        )
        op.create_index(
            "ix_ai_user_memories_user_id", "ai_user_memories", ["user_id"]
        )
        op.create_index(
            "ix_ai_user_memories_user_updated",
            "ai_user_memories",
            ["user_id", "updated_at"],
        )


def downgrade():
    bind = op.get_bind()
    inspector = sa.inspect(bind)

    if _table_exists(inspector, "ai_user_memories"):
        op.drop_index(
            "ix_ai_user_memories_user_updated", table_name="ai_user_memories"
        )
        op.drop_index(
            "ix_ai_user_memories_user_id", table_name="ai_user_memories"
        )
        op.drop_table("ai_user_memories")

    preference_columns = _columns(inspector, "ai_user_preferences")
    if "display_currency" in preference_columns:
        with op.batch_alter_table("ai_user_preferences") as batch:
            batch.drop_column("display_currency")
    if "memory_enabled" in preference_columns:
        with op.batch_alter_table("ai_user_preferences") as batch:
            batch.drop_column("memory_enabled")
    if "concise_responses" in preference_columns:
        with op.batch_alter_table("ai_user_preferences") as batch:
            batch.drop_column("concise_responses")

    conversation_indexes = _indexes(inspector, "ai_conversations")
    if "ix_ai_conversations_user_archived_pinned" in conversation_indexes:
        op.drop_index(
            "ix_ai_conversations_user_archived_pinned",
            table_name="ai_conversations",
        )
    conversation_columns = _columns(inspector, "ai_conversations")
    if "archived" in conversation_columns:
        with op.batch_alter_table("ai_conversations") as batch:
            batch.drop_column("archived")
    if "pinned" in conversation_columns:
        with op.batch_alter_table("ai_conversations") as batch:
            batch.drop_column("pinned")
