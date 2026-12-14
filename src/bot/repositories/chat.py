import logging
from datetime import timedelta
from typing import Optional

from sqlalchemy import func, or_, select, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from ...database.models import Chat
from ..exceptions import ChatNotFoundInDatabase
from ..types.insert import ChatInsert
from .base import Base

logger = logging.getLogger(__name__)


class ChatRepository(Base):
    session: AsyncSession

    def __init__(self, session: AsyncSession) -> None:
        self.session = session

    async def upsert(self, chat_insert_data: ChatInsert) -> Chat:
        values = insert(Chat).values(
            telegram_id=chat_insert_data.telegram_id,
            title=chat_insert_data.title,
            username=chat_insert_data.username,
            creator_id=chat_insert_data.creator_id,
        )
        stmt = values.on_conflict_do_update(
            index_elements=["telegram_id"],
            set_={
                "title": chat_insert_data.title,
                "username": chat_insert_data.username,
                "creator_id": func.coalesce(values.excluded.creator_id, Chat.creator_id),
            },
        ).returning(Chat)

        chat = await self.session.scalar(stmt)

        if not chat:
            raise ChatNotFoundInDatabase()

        return chat

    # Одним UPDATE: из пачки одновременных сообщений чата проверку забирает только одно.
    async def claim_creator_check(self, telegram_id: int, interval: timedelta) -> bool:
        stmt = (
            update(Chat)
            .where(
                Chat.telegram_id == telegram_id,
                or_(
                    Chat.creator_checked_at.is_(None),
                    Chat.creator_checked_at < func.now() - interval,
                ),
            )
            .values(creator_checked_at=func.now())
            .returning(Chat.id)
        )
        return await self.session.scalar(stmt) is not None

    async def set_creator(self, telegram_id: int, creator_id: int) -> None:
        await self.session.execute(
            update(Chat).where(Chat.telegram_id == telegram_id).values(creator_id=creator_id)
        )

    async def get_chat_by_telegram_id(self, telegram_id: int) -> Optional[Chat]:
        stmt = select(Chat).where(Chat.telegram_id == telegram_id)

        chat = await self.session.scalar(stmt)

        if not chat:
            raise ChatNotFoundInDatabase()

        return chat

    # keep_chosen: язык, уже выбранный чату, не меняется (повторное добавление бота).
    async def set_language(
        self, telegram_id: int, title: Optional[str], language: str, *, keep_chosen: bool = False
    ) -> str:
        stmt = (
            insert(Chat)
            .values(telegram_id=telegram_id, title=title, language=language)
            .on_conflict_do_update(
                index_elements=["telegram_id"],
                set_={
                    "language": func.coalesce(Chat.language, language)
                    if keep_chosen
                    else language
                },
            )
            .returning(Chat.language)
        )
        stored = await self.session.scalar(stmt)
        assert stored is not None
        return stored

    async def reply_settings(self, telegram_id: int) -> tuple[Optional[str], bool]:
        stmt = select(Chat.language, Chat.polite).where(Chat.telegram_id == telegram_id)
        row = (await self.session.execute(stmt)).one_or_none()
        return (None, False) if row is None else (row.language, row.polite)

    async def set_polite(self, telegram_id: int, polite: bool) -> None:
        await self.session.execute(
            update(Chat).where(Chat.telegram_id == telegram_id).values(polite=polite)
        )

    async def get_chat_by_id(self, chat_id: int) -> Optional[Chat]:
        stmt = select(Chat).where(Chat.id == chat_id)

        chat = await self.session.scalar(stmt)

        if not chat:
            raise ChatNotFoundInDatabase()

        return chat

    async def set_chat_rules(self, telegram_id: int, rules: str) -> Chat:
        stmt = (
            update(Chat)
            .where(Chat.telegram_id == telegram_id)
            .values(rules=rules)
            .returning(Chat)
        )

        chat = await self.session.scalar(stmt)

        if not chat:
            raise ChatNotFoundInDatabase()

        return chat

    async def delete_chat_rules(self, telegram_id: int) -> Chat:
        stmt = (
            update(Chat)
            .where(Chat.telegram_id == telegram_id)
            .values(rules=None)
            .returning(Chat)
        )

        chat = await self.session.scalar(stmt)

        if not chat:
            raise ChatNotFoundInDatabase()

        return chat

    async def set_chat_welcome_message(
        self, telegram_id: int, welcome_message: str
    ) -> Chat:
        stmt = (
            update(Chat)
            .where(Chat.telegram_id == telegram_id)
            .values(welcome_message=welcome_message)
            .returning(Chat)
        )

        chat = await self.session.scalar(stmt)

        if not chat:
            raise ChatNotFoundInDatabase()

        return chat

    async def delete_chat_welcome_message(self, telegram_id: int) -> Chat:
        stmt = (
            update(Chat)
            .where(Chat.telegram_id == telegram_id)
            .values(welcome_message=None)
            .returning(Chat)
        )

        chat = await self.session.scalar(stmt)

        if not chat:
            raise ChatNotFoundInDatabase()

        return chat

    async def set_chat_goodbye_message(
        self, telegram_id: int, goodbye_message: str
    ) -> Chat:
        stmt = (
            update(Chat)
            .where(Chat.telegram_id == telegram_id)
            .values(goodbye_message=goodbye_message)
            .returning(Chat)
        )

        chat = await self.session.scalar(stmt)

        if not chat:
            raise ChatNotFoundInDatabase()

        return chat

    async def delete_chat_goodbye_message(self, telegram_id: int) -> Chat:
        stmt = (
            update(Chat)
            .where(Chat.telegram_id == telegram_id)
            .values(goodbye_message=None)
            .returning(Chat)
        )

        chat = await self.session.scalar(stmt)

        if not chat:
            raise ChatNotFoundInDatabase()

        return chat

    async def get_all(self) -> list[Chat]:
        result = await self.session.scalars(select(Chat))
        return list(result)
