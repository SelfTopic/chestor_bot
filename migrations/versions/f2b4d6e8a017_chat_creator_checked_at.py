"""chats.creator_checked_at — the chat owner is re-checked once a day, not on every message

Revision ID: f2b4d6e8a017
Revises: c7e9a1b3d505
Create Date: 2026-11-06 00:00:00.000000

"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "f2b4d6e8a017"
down_revision: Union[str, Sequence[str], None] = "c7e9a1b3d505"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column("chats", sa.Column("creator_checked_at", sa.DateTime(), nullable=True))


def downgrade() -> None:
    op.drop_column("chats", "creator_checked_at")
