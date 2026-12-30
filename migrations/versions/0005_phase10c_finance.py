"""Phase 10C: ASTRA financial previews, context, category prefs and audits.

Revision ID: 0005_phase10c_finance
Revises: 0004_phase10_astra
Create Date: 2026-12-29
"""

from alembic import op
import sqlalchemy as sa

revision = "0005_phase10c_finance"
down_revision = "0004_phase10_astra"
branch_labels = None
depends_on = None


def _table_exists(inspector, name):
    return name in inspector.get_table_names()


def _column_exists(inspector, table, column):
    if not _table_exists(inspector, table):
        return False
    return column in {col["name"] for col in inspector.get_columns(table)}


def upgrade():
    bind = op.get_bind()
    inspector = sa.inspect(bind)

    if _table_exists(inspector, "ai_messages") and not _column_exists(
        inspector, "ai_messages", "card_json"
    ):
        with op.batch_alter_table("ai_messages") as batch:
            batch.add_column(sa.Column("card_json", sa.Text(), nullable=True))

    if _table_exists(inspector, "expenses") and not _column_exists(
        inspector, "expenses", "payment_method"
    ):
        with op.batch_alter_table("expenses") as batch:
            batch.add_column(
                sa.Column(
                    "payment_method",
                    sa.String(length=40),
                    nullable=False,
                    server_default="Cash",
                )
            )

    if not _table_exists(inspector, "ai_transaction_previews"):
        op.create_table(
            "ai_transaction_previews",
            sa.Column("id", sa.Integer(), primary_key=True),
            sa.Column("token", sa.String(length=64), nullable=False),
            sa.Column(
                "user_id",
                sa.Integer(),
                sa.ForeignKey("users.id", ondelete="CASCADE"),
                nullable=False,
            ),
            sa.Column(
                "conversation_id",
                sa.Integer(),
                sa.ForeignKey("ai_conversations.id", ondelete="CASCADE"),
                nullable=True,
            ),
            sa.Column("action_type", sa.String(length=30), nullable=False),
            sa.Column("items_json", sa.Text(), nullable=False),
            sa.Column("result_json", sa.Text(), nullable=True),
            sa.Column("status", sa.String(length=16), nullable=False),
            sa.Column("expires_at", sa.DateTime(), nullable=False),
            sa.Column("confirmed_at", sa.DateTime(), nullable=True),
            sa.Column("created_at", sa.DateTime(), nullable=False),
            sa.Column("updated_at", sa.DateTime(), nullable=False),
            sa.CheckConstraint(
                "action_type IN ('expense','income','savings_contribution','debt_payment','reminder')",
                name="ck_ai_previews_action_type",
            ),
            sa.CheckConstraint(
                "status IN ('pending','confirmed','cancelled','expired')",
                name="ck_ai_previews_status",
            ),
        )
        op.create_index(
            "ix_ai_transaction_previews_token",
            "ai_transaction_previews",
            ["token"],
            unique=True,
        )
        op.create_index(
            "ix_ai_transaction_previews_user_id",
            "ai_transaction_previews",
            ["user_id"],
        )
        op.create_index(
            "ix_ai_transaction_previews_conversation_id",
            "ai_transaction_previews",
            ["conversation_id"],
        )
        op.create_index(
            "ix_ai_previews_user_status",
            "ai_transaction_previews",
            ["user_id", "status"],
        )
        op.create_index(
            "ix_ai_previews_user_created",
            "ai_transaction_previews",
            ["user_id", "created_at"],
        )

    if not _table_exists(inspector, "ai_conversation_contexts"):
        op.create_table(
            "ai_conversation_contexts",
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
            sa.Column("intent", sa.String(length=40), nullable=True),
            sa.Column("category", sa.String(length=50), nullable=True),
            sa.Column("date_preset", sa.String(length=30), nullable=True),
            sa.Column("start_date", sa.Date(), nullable=True),
            sa.Column("end_date", sa.Date(), nullable=True),
            sa.Column("compare_preset", sa.String(length=30), nullable=True),
            sa.Column("compare_start_date", sa.Date(), nullable=True),
            sa.Column("compare_end_date", sa.Date(), nullable=True),
            sa.Column("selected_entity_type", sa.String(length=30), nullable=True),
            sa.Column("selected_entity_id", sa.Integer(), nullable=True),
            sa.Column("created_at", sa.DateTime(), nullable=False),
            sa.Column("updated_at", sa.DateTime(), nullable=False),
            sa.UniqueConstraint(
                "conversation_id", name="uq_ai_contexts_conversation"
            ),
        )
        op.create_index(
            "ix_ai_conversation_contexts_conversation_id",
            "ai_conversation_contexts",
            ["conversation_id"],
        )
        op.create_index(
            "ix_ai_conversation_contexts_user_id",
            "ai_conversation_contexts",
            ["user_id"],
        )
        op.create_index(
            "ix_ai_contexts_user_updated",
            "ai_conversation_contexts",
            ["user_id", "updated_at"],
        )

    if not _table_exists(inspector, "ai_category_preferences"):
        op.create_table(
            "ai_category_preferences",
            sa.Column("id", sa.Integer(), primary_key=True),
            sa.Column(
                "user_id",
                sa.Integer(),
                sa.ForeignKey("users.id", ondelete="CASCADE"),
                nullable=False,
            ),
            sa.Column("keyword", sa.String(length=120), nullable=False),
            sa.Column("category", sa.String(length=50), nullable=False),
            sa.Column("created_at", sa.DateTime(), nullable=False),
            sa.Column("updated_at", sa.DateTime(), nullable=False),
            sa.UniqueConstraint(
                "user_id", "keyword", name="uq_ai_category_pref_user_keyword"
            ),
        )
        op.create_index(
            "ix_ai_category_preferences_user_id",
            "ai_category_preferences",
            ["user_id"],
        )
        op.create_index(
            "ix_ai_category_pref_user",
            "ai_category_preferences",
            ["user_id"],
        )

    if not _table_exists(inspector, "ai_action_audits"):
        op.create_table(
            "ai_action_audits",
            sa.Column("id", sa.Integer(), primary_key=True),
            sa.Column(
                "user_id",
                sa.Integer(),
                sa.ForeignKey("users.id", ondelete="CASCADE"),
                nullable=False,
            ),
            sa.Column("action_type", sa.String(length=30), nullable=False),
            sa.Column("outcome", sa.String(length=20), nullable=False),
            sa.Column("item_count", sa.Integer(), nullable=False),
            sa.Column("created_at", sa.DateTime(), nullable=False),
        )
        op.create_index(
            "ix_ai_action_audits_user_id",
            "ai_action_audits",
            ["user_id"],
        )
        op.create_index(
            "ix_ai_action_audits_user_created",
            "ai_action_audits",
            ["user_id", "created_at"],
        )
        op.create_index(
            "ix_ai_action_audits_type_outcome",
            "ai_action_audits",
            ["action_type", "outcome"],
        )


def downgrade():
    bind = op.get_bind()
    inspector = sa.inspect(bind)

    for table_name in (
        "ai_action_audits",
        "ai_category_preferences",
        "ai_conversation_contexts",
        "ai_transaction_previews",
    ):
        if _table_exists(inspector, table_name):
            op.drop_table(table_name)

    if _column_exists(inspector, "ai_messages", "card_json"):
        with op.batch_alter_table("ai_messages") as batch:
            batch.drop_column("card_json")

    if _column_exists(inspector, "expenses", "payment_method"):
        with op.batch_alter_table("expenses") as batch:
            batch.drop_column("payment_method")
