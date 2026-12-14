"""Store the reply tone separately for private chats and groups."""

from alembic import op
import sqlalchemy as sa

revision = "ab41d6309c72"
down_revision = "f2b4d6e8a017"
branch_labels = None
depends_on = None


def upgrade() -> None:
    for table in ("users", "chats"):
        op.add_column(table, sa.Column("polite", sa.Boolean(), nullable=False, server_default=sa.false()))


def downgrade() -> None:
    for table in ("chats", "users"):
        op.drop_column(table, "polite")
