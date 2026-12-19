from datetime import timedelta

from sqlalchemy import and_, delete, func, or_, select, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from src.database.models import ChatAward, ChatAwardCounter, ChatParticipant, User

from .chat_participant import in_chat


class AwardRepository:
    def __init__(self, session: AsyncSession) -> None:
        self.session = session

    async def participant(self, chat_id: int, user_id: int) -> bool:
        return bool(await self.session.scalar(select(in_chat(chat_id, user_id))))

    async def ensure_recipient(self, user_id: int, name: str) -> None:
        # Реплай может быть на сообщение до установки бота. Старым именем актуальное не затираем.
        await self.session.execute(
            insert(User).values(telegram_id=user_id, first_name=name).on_conflict_do_nothing()
        )

    async def claim(self, chat_id: int, author_id: int, interval: timedelta) -> bool:
        last = ChatParticipant.last_award_at
        claimed = await self.session.scalar(
            update(ChatParticipant)
            .where(
                ChatParticipant.chat_id == chat_id,
                ChatParticipant.telegram_id == author_id,
                or_(last.is_(None), last <= func.now() - interval),
            )
            .values(last_award_at=func.now(), last_seen_at=ChatParticipant.last_seen_at)
            .returning(ChatParticipant.telegram_id)
        )
        return claimed is not None

    async def add(self, award: ChatAward) -> None:
        # MAX + 1 повторил бы номер удалённой медали. UPSERT сериализует одновременные выдачи.
        counter = ChatAwardCounter
        number = await self.session.scalar(
            insert(counter)
            .values(chat_id=award.chat_id, recipient_id=award.recipient_id, last_number=1)
            .on_conflict_do_update(
                index_elements=[counter.chat_id, counter.recipient_id],
                set_={"last_number": counter.last_number + 1},
            )
            .returning(counter.last_number)
        )
        assert number is not None
        award.number = number
        self.session.add(award)
        await self.session.flush()

    def recipient(self, chat_id: int, recipient_id: int):
        return and_(ChatAward.chat_id == chat_id, ChatAward.recipient_id == recipient_id)

    async def count(self, chat_id: int, recipient_id: int) -> int:
        return (
            await self.session.scalar(
                select(func.count())
                .select_from(ChatAward)
                .where(self.recipient(chat_id, recipient_id))
            )
            or 0
        )

    async def page(
        self, chat_id: int, recipient_id: int, offset: int, limit: int
    ) -> list[ChatAward]:
        return list(
            await self.session.scalars(
                select(ChatAward)
                .where(self.recipient(chat_id, recipient_id))
                .order_by(ChatAward.number.desc())
                .offset(offset)
                .limit(limit)
            )
        )

    async def remove(self, chat_id: int, recipient_id: int, number: int) -> str | None:
        return await self.session.scalar(
            delete(ChatAward)
            .where(self.recipient(chat_id, recipient_id), ChatAward.number == number)
            .returning(ChatAward.title)
        )

    async def latest(self, chat_id: int, recipient_id: int) -> int | None:
        return await self.session.scalar(
            select(func.max(ChatAward.number)).where(self.recipient(chat_id, recipient_id))
        )

    async def clear(self, chat_id: int, recipient_id: int, through: int) -> int:
        removed = (
            delete(ChatAward)
            .where(self.recipient(chat_id, recipient_id), ChatAward.number <= through)
            .returning(ChatAward.number)
            .cte()
        )
        return await self.session.scalar(select(func.count()).select_from(removed)) or 0
