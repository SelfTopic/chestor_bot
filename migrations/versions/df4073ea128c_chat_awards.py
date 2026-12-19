"""Permanent, per-recipient awards in group chats."""

from alembic import op
import sqlalchemy as sa

revision = "df4073ea128c"
down_revision = "ab41d6309c72"
branch_labels = None
depends_on = None


def recipient_columns():
    return (
        sa.Column(
            "chat_id",
            sa.BigInteger(),
            sa.ForeignKey("chats.telegram_id", ondelete="CASCADE"),
            primary_key=True,
        ),
        sa.Column(
            "recipient_id",
            sa.BigInteger(),
            sa.ForeignKey("users.telegram_id", ondelete="CASCADE"),
            primary_key=True,
        ),
    )


def upgrade() -> None:
    op.add_column("chat_participants", sa.Column("last_award_at", sa.DateTime(timezone=True)))
    op.create_table(
        "chat_award_counters",
        *recipient_columns(),
        sa.Column("last_number", sa.Integer(), nullable=False),
    )
    op.create_table(
        "chat_awards",
        *recipient_columns(),
        sa.Column("number", sa.Integer(), primary_key=True),
        sa.Column("author_id", sa.BigInteger(), nullable=False),
        sa.Column("icon", sa.String(), nullable=False),
        sa.Column("title", sa.String(32), nullable=False),
        sa.Column("description", sa.String(256), nullable=False),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
    )


def downgrade() -> None:
    op.drop_table("chat_awards")
    op.drop_table("chat_award_counters")
    op.drop_column("chat_participants", "last_award_at")
