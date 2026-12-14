import logging
from datetime import datetime
from typing import Any, Optional, Union

from sqlalchemy import bindparam, exists, func, or_, select, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from ...database.models import User
from .base import Base

logger = logging.getLogger(__name__)


class UserRepository(Base):
    session: AsyncSession

    def __init__(self, session: AsyncSession) -> None:
        logger.debug("UserRepository initialized with database session")
        self.session = session

    async def upsert(
        self,
        telegram_id: int,
        first_name: str,
        last_name: Optional[str] = None,
        username: Optional[str] = None,
        has_private_chat: Optional[bool] = None,
        telegram_language: Optional[str] = None,
    ) -> User:
        logger.debug(
            f"Called method upsert. Params: telegram_id={telegram_id}, first_name={first_name}, last_name={last_name}, username={username}"
        )

        upsert_stmt = (
            insert(User)
            .values(
                telegram_id=telegram_id,
                first_name=first_name,
                last_name=last_name,
                username=username,
                has_private_chat=has_private_chat
                if has_private_chat is not None
                else False,
                telegram_language=telegram_language,
            )
            .on_conflict_do_update(
                index_elements=["telegram_id"],
                set_={
                    "first_name": first_name,
                    "last_name": last_name,
                    "username": username,
                    "has_private_chat": has_private_chat
                    if has_private_chat is not None
                    else User.has_private_chat,
                    # Telegram присылает язык не в каждом апдейте: пустой не затирает прежний.
                    "telegram_language": telegram_language
                    if telegram_language is not None
                    else User.telegram_language,
                },
            )
            .returning(User)
        )

        user = await self.session.scalar(upsert_stmt)

        if user is None:
            logger.error(f"User ({telegram_id}) not found after UPSERT operation")
            raise Exception(f"User ({telegram_id}) not found after UPSERT operation")

        await self.session.refresh(user)
        logger.debug(f"User record upserted successfully: ID {user.id}")
        return user

    # Отметка выплаты ставится тем же UPDATE, что и выбор: два тика не заплатят дважды.
    async def claim_cult_rewards(
        self, hashtags: tuple[str, ...], active_since: datetime, due_before: datetime, now: datetime
    ) -> list[tuple[int, bool]]:
        name = func.replace(
            func.lower(
                func.coalesce(User.first_name, "") + " " + func.coalesce(User.last_name, "")
            ),
            "ё",
            "е",
        )
        stmt = (
            update(User)
            .where(
                or_(*(name.contains(tag.replace("ё", "е")) for tag in hashtags)),
                User.last_active_at >= active_since,
                or_(User.cult_rewarded_at.is_(None), User.cult_rewarded_at <= due_before),
                User.is_banned.is_(False),
                User.is_service.is_(False),
            )
            .values(cult_rewarded_at=now)
            .returning(
                User.telegram_id, User.cult_notifications & User.has_private_chat
            )
        )
        return [(row[0], bool(row[1])) for row in (await self.session.execute(stmt)).all()]

    async def reply_settings(
        self, telegram_id: int
    ) -> Optional[tuple[Optional[str], Optional[str], bool]]:
        row = (
            await self.session.execute(
                select(User.language, User.telegram_language, User.polite).where(
                    User.telegram_id == telegram_id
                )
            )
        ).one_or_none()
        return None if row is None else (row.language, row.telegram_language, row.polite)

    async def get(self, search_parameter: Union[str, int]) -> Optional[User]:
        logger.debug(f"Called method get. Search parameter: {search_parameter}")

        if isinstance(search_parameter, int):
            search_column = User.telegram_id
            search_type = "Telegram ID"
        else:
            search_column = User.username
            search_type = "username"

        user = await self.session.scalar(
            select(User).where(search_column == search_parameter)
        )

        if not user:
            logger.debug(f"User not found by {search_type}: {search_parameter}")
            return None

        logger.debug(f"User found: ID {user.id}")
        return user


    async def exists(self, telegram_id: int) -> bool:
        logger.debug(f"Called method exists. Params: telegram_id={telegram_id}")

        exists_query = await self.session.scalar(
            select(exists().where(User.telegram_id == telegram_id))
        )

        if not exists_query:
            logger.error("Exists query returned None (anomaly)")
            raise ValueError("Exists query is not found (anomaly)")

        logger.debug(f"User existence check result: {bool(exists_query)}")
        return bool(exists_query)

    async def change_data(self, telegram_id: int, **kw: Any) -> User:
        logger.debug(
            f"Called method change_data. Params: telegram_id={telegram_id}. Kwargs={kw}"
        )

        exists = await self.exists(telegram_id=telegram_id)

        if not exists:
            logger.error("Cannot change data to nouser")
            raise ValueError("Cannot change data to nouser")

        stmt = (
            insert(User)
            .values(telegram_id=telegram_id, first_name="Mock data")
            .on_conflict_do_update(index_elements=["telegram_id"], set_=kw)
            .returning(User)
        )

        user = await self.session.scalar(stmt)
        await self.session.refresh(user)

        if not user:
            logger.error("Cannot change data to nouser")
            raise ValueError("Cannot change data to nouser")

        return user



    async def ban(
        self,
        telegram_id: int,
        reason: Optional[str] = None,
        banned_until: Optional[datetime] = None,
    ) -> User:
        logger.debug(
            f"Banning user {telegram_id}. Reason: {reason}, Until: {banned_until}"
        )
        return await self.change_data(
            telegram_id,
            is_banned=True,
            ban_reason=reason,
            banned_until=banned_until,
        )

    async def unban(self, telegram_id: int) -> User:
        logger.debug(f"Unbanning user {telegram_id}")
        return await self.change_data(
            telegram_id,
            is_banned=False,
            ban_reason=None,
            banned_until=None,
        )

    async def get_ban_info(self, telegram_id: int) -> Optional[User]:
        user = await self.get(telegram_id)
        if user and user.is_banned:
            return user
        return None

    async def set_service(self, telegram_id: int, value: bool) -> None:
        await self.session.execute(
            update(User).where(User.telegram_id == telegram_id).values(is_service=value)
        )

    async def mark_services(self, telegram_ids: list[int]) -> None:
        if not telegram_ids:
            return
        await self.session.execute(
            update(User).where(User.telegram_id.in_(telegram_ids)).values(is_service=True)
        )

    async def bump_last_active(self, at_by_telegram_id: dict[int, datetime]) -> None:
        if not at_by_telegram_id:
            return
        stmt = (
            update(User)
            .where(User.telegram_id == bindparam("_telegram_id"))
            .values(last_active_at=bindparam("_last_active_at"))
            # executemany по telegram_id, не по PK: без dml_strategy="core_only" ORM
            # принимает это за bulk UPDATE по первичному ключу и требует User.id в параметрах.
            .execution_options(synchronize_session=False, dml_strategy="core_only")
        )
        await self.session.execute(
            stmt,
            [
                {"_telegram_id": telegram_id, "_last_active_at": at}
                for telegram_id, at in at_by_telegram_id.items()
            ],
        )

    async def get_all(self) -> list[User]:
        result = await self.session.scalars(select(User))
        return list(result)

    async def delete(self, telegram_id: int) -> bool:
        user = await self.get(telegram_id)
        if not user:
            return False
        await self.session.delete(user)
        return True

    async def get_all_with_private_chat(self) -> list[User]:
        result = await self.session.scalars(
            select(User).where(User.has_private_chat.is_(True))
        )
        return list(result)


__all__ = ["UserRepository"]
