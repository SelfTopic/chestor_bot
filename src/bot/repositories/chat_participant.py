from dataclasses import dataclass
from datetime import datetime
from typing import Optional

from typing import Any

from sqlalchemy import ColumnElement, case, delete, exists, func, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from ...database.models import ChatMessageHour, ChatParticipant, User
from ...database.models.chat_participant import ChatAddition


def in_chat(chat_id: int, telegram_id: Any) -> ColumnElement[bool]:
    return exists().where(
        ChatParticipant.chat_id == chat_id, ChatParticipant.telegram_id == telegram_id
    )


@dataclass(frozen=True)
class MessageTopRow:
    telegram_id: int
    first_name: str
    messages: int


class ChatParticipantRepository:
    def __init__(self, session: AsyncSession) -> None:
        self.session = session

    async def record_message(self, chat_id: int, telegram_id: int) -> None:
        # Календарные окна сбрасываются лениво в том же UPDATE: если граница
        # (полночь, понедельник, 1-е число) после last_seen_at пройдена, счётчик снова 1.
        def same(period: str):
            return func.date_trunc(period, ChatParticipant.last_seen_at) == func.date_trunc(
                period, func.now()
            )

        stmt = (
            insert(ChatParticipant)
            .values(
                chat_id=chat_id,
                telegram_id=telegram_id,
                messages_total=1,
                messages_today=1,
                messages_week=1,
                messages_month=1,
            )
            .on_conflict_do_update(
                index_elements=["chat_id", "telegram_id"],
                set_={
                    "last_seen_at": func.now(),
                    "messages_total": ChatParticipant.messages_total + 1,
                    "messages_today": case(
                        (same("day"), ChatParticipant.messages_today + 1), else_=1
                    ),
                    "messages_week": case(
                        (same("week"), ChatParticipant.messages_week + 1), else_=1
                    ),
                    "messages_month": case(
                        (same("month"), ChatParticipant.messages_month + 1), else_=1
                    ),
                },
            )
        )
        await self.session.execute(stmt)

    async def record_join(
        self, chat_id: int, telegram_id: int, joined_at: datetime, join_method: str
    ) -> None:
        stmt = (
            insert(ChatParticipant)
            .values(
                chat_id=chat_id,
                telegram_id=telegram_id,
                joined_at=joined_at,
                join_method=join_method,
            )
            .on_conflict_do_update(
                index_elements=["chat_id", "telegram_id"],
                set_={"joined_at": joined_at, "join_method": join_method},
            )
        )
        await self.session.execute(stmt)

    async def record_addition(self, chat_id: int, added_by: int, telegram_id: int) -> None:
        await self.session.execute(
            insert(ChatAddition)
            .values(chat_id=chat_id, added_by=added_by, telegram_id=telegram_id)
            .on_conflict_do_nothing()
        )

    async def profile(self, chat_id: int, telegram_id: int) -> tuple[ChatParticipant | None, int]:
        participant = await self.session.get(ChatParticipant, (chat_id, telegram_id))
        count = await self.session.scalar(
            select(func.count()).select_from(ChatAddition).where(
                ChatAddition.chat_id == chat_id, ChatAddition.added_by == telegram_id
            )
        )
        return participant, count or 0

    async def remove(self, chat_id: int, telegram_id: int) -> None:
        await self.session.execute(
            delete(ChatParticipant).where(
                ChatParticipant.chat_id == chat_id,
                ChatParticipant.telegram_id == telegram_id,
            )
        )

    async def random_participant(self, chat_id: int) -> Optional[User]:
        stmt = (
            select(User)
            .join(ChatParticipant, ChatParticipant.telegram_id == User.telegram_id)
            .where(ChatParticipant.chat_id == chat_id)
            .order_by(func.random())
            .limit(1)
        )
        return await self.session.scalar(stmt)

    async def top_messages(
        self, chat_id: int, since: Optional[datetime], limit: int
    ) -> list[MessageTopRow]:
        stmt, order = self._message_ranking(chat_id, since)
        rows = await self.session.execute(stmt.order_by(*order).limit(limit))
        return [MessageTopRow(*row) for row in rows]

    async def message_place(
        self, chat_id: int, since: Optional[datetime], telegram_id: int
    ) -> Optional[tuple[int, int]]:
        stmt, order = self._message_ranking(chat_id, since)
        ranked = stmt.add_columns(func.row_number().over(order_by=order).label("place")).subquery()
        row = (
            await self.session.execute(
                select(ranked.c.place, ranked.c.messages).where(
                    ranked.c.telegram_id == telegram_id
                )
            )
        ).first()
        return None if row is None else (row.place, row.messages)

    async def total_messages(self, chat_id: int, since: Optional[datetime]) -> int:
        stmt, _ = self._message_ranking(chat_id, since)
        ranked = stmt.subquery()
        return await self.session.scalar(select(func.coalesce(func.sum(ranked.c.messages), 0))) or 0

    # В топ попадают только те, кто сейчас в чате: строку вышедшего участника удаляет remove().
    # Место считается тем же порядком, что и список.
    def _message_ranking(self, chat_id: int, since: Optional[datetime]) -> tuple[Any, list[Any]]:
        if since is None:
            messages = ChatParticipant.messages_total
            stmt = select(
                ChatParticipant.telegram_id, User.first_name, messages.label("messages")
            ).where(messages > 0)
        else:
            messages = func.sum(ChatMessageHour.messages)
            stmt = (
                select(ChatParticipant.telegram_id, User.first_name, messages.label("messages"))
                .join(
                    ChatMessageHour,
                    (ChatMessageHour.chat_id == ChatParticipant.chat_id)
                    & (ChatMessageHour.user_id == ChatParticipant.telegram_id),
                )
                .where(ChatMessageHour.hour >= since)
                .group_by(ChatParticipant.telegram_id, User.first_name)
            )
        stmt = stmt.join(User, User.telegram_id == ChatParticipant.telegram_id).where(
            ChatParticipant.chat_id == chat_id
        )
        return stmt, [messages.desc(), ChatParticipant.telegram_id]
