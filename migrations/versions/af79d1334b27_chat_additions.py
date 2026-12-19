"""Unique direct additions per chat and inviter."""

from alembic import op
import sqlalchemy as sa

revision = "af79d1334b27"
down_revision = "df4073ea128c"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "chat_additions",
        sa.Column(
            "chat_id",
            sa.BigInteger(),
            sa.ForeignKey("chats.telegram_id", ondelete="CASCADE"),
            primary_key=True,
        ),
        sa.Column("added_by", sa.BigInteger(), primary_key=True),
        sa.Column(
            "telegram_id",
            sa.BigInteger(),
            sa.ForeignKey("users.telegram_id", ondelete="CASCADE"),
            primary_key=True,
        ),
    )


def downgrade() -> None:
    op.drop_table("chat_additions")
