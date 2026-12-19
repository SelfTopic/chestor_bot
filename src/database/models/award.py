from datetime import datetime

from sqlalchemy import BigInteger, DateTime, ForeignKey, String, func
from sqlalchemy.orm import Mapped, mapped_column

from .base import Base

TITLE_LIMIT = 32
DESCRIPTION_LIMIT = 256


class ChatAwardCounter(Base):
    __tablename__ = "chat_award_counters"

    chat_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("chats.telegram_id", ondelete="CASCADE"), primary_key=True
    )
    recipient_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("users.telegram_id", ondelete="CASCADE"), primary_key=True
    )
    last_number: Mapped[int]


class ChatAward(Base):
    __tablename__ = "chat_awards"

    chat_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("chats.telegram_id", ondelete="CASCADE"), primary_key=True
    )
    recipient_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("users.telegram_id", ondelete="CASCADE"), primary_key=True
    )
    number: Mapped[int] = mapped_column(primary_key=True)
    author_id: Mapped[int] = mapped_column(BigInteger)
    icon: Mapped[str]
    title: Mapped[str] = mapped_column(String(TITLE_LIMIT))
    description: Mapped[str] = mapped_column(String(DESCRIPTION_LIMIT))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
