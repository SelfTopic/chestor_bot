import logging
from datetime import timedelta

from selfrot import BaseMiddleware
from selfrot.exceptions import TelegramAPIError
from selfrot.types import CallbackQuery, ChatMemberOwner, Message

from src.bot.repositories import (
    ChatParticipantRepository,
    ChatRepository,
    UserRepository,
)
from src.bot.services.language import LanguageService
from src.bot.types.insert import ChatInsert

from ..context import AppContext

logger = logging.getLogger(__name__)

# getChatAdministrators на каждое сообщение ловит флуд-контроль Telegram в активном чате.
CREATOR_CHECK_INTERVAL = timedelta(days=1)


# Своя сразу коммитящаяся сессия, а не сессия хендлера: иначе INSERT ... ON CONFLICT держал
# бы строку User залоченной до конца хендлера.
class SyncEntitiesMiddleware(BaseMiddleware[AppContext]):
    async def pre_handle(self) -> bool:
        if self.ctx.is_background:
            return True
        event = self.ctx.event
        check_creator = False

        async with self.ctx.session_factory() as session:
            if isinstance(event, (Message, CallbackQuery)) and event.user is not None:
                await UserRepository(session).upsert(
                    telegram_id=event.user.id,
                    first_name=event.user.first_name,
                    last_name=event.user.last_name,
                    username=event.user.username,
                    has_private_chat=True
                    if isinstance(event, Message) and event.chat.type == "private"
                    else None,
                    telegram_language=event.user.language_code,
                )

            if isinstance(event, Message) and event.chat.type not in (
                "private",
                "channel",
            ):
                chats = ChatRepository(session)
                await chats.upsert(
                    ChatInsert(
                        telegram_id=event.chat.id,
                        title=event.chat.title,
                        username=event.chat.username,
                        creator_id=None,
                    )
                )
                check_creator = await chats.claim_creator_check(
                    event.chat.id, CREATOR_CHECK_INTERVAL
                )
                if event.user is not None:
                    await ChatParticipantRepository(session).record_message(
                        event.chat.id, event.user.id
                    )

            if self.ctx.chat is not None:
                self.ctx.language, self.ctx.polite = await LanguageService(
                    UserRepository(session),
                    ChatRepository(session),
                    self.ctx.dialog_service,
                ).settings(self.ctx.chat.id)
            await session.commit()

        # Уже без сессии: флуд-контроль держит запрос десятки секунд, соединение пулу нужнее.
        if check_creator and isinstance(event, Message):
            await self.refresh_creator(event.chat.id)
        return True

    async def refresh_creator(self, chat_id: int) -> None:
        try:
            administrators = await self.ctx.bot.get_chat_administrators(chat_id)
        except TelegramAPIError:
            logger.warning("Владелец чата %s не обновился", chat_id, exc_info=True)
            return
        creator = next(
            (a for a in administrators if isinstance(a, ChatMemberOwner)), None
        )
        if creator is None:
            logger.warning("В списке администраторов чата %s нет владельца", chat_id)
            return
        async with self.ctx.session_factory() as session:
            await ChatRepository(session).set_creator(chat_id, creator.user.id)
            await session.commit()

    async def post_handle(self, exc: BaseException | None = None) -> None:
        pass
