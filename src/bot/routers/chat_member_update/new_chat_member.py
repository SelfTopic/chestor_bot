from datetime import datetime, timezone

from selfrot import BaseRouter
from selfrot.filter import MemberJoined
from selfrot.handlers import ChatMemberHandler, MyChatMemberHandler
from selfrot.types import ChatMemberUpdated

from src.bot.dialogs import Dialogs
from src.bot.exceptions import ChatNotFoundInDatabase

from ...context import AppContext


class BotAddedHandler(MyChatMemberHandler[AppContext[ChatMemberUpdated]]):
    query = MemberJoined()

    async def handle(self) -> None:
        event = self.ctx.my_chat_member
        language = await self.ctx.language_service.greet_chat(
            event.chat.id, event.chat.title, event.user.language_code
        )
        text = self.ctx.dialog_service.text_in(language, self.ctx.polite)
        # Подсказка всегда по-английски: её поймут, даже если язык выбран неверно.
        await event.answer(
            f"{text(Dialogs.moderation.bot_added())}\n\n{text(Dialogs.language.hint())}"
        )


class NewChatMemberHandler(ChatMemberHandler[AppContext[ChatMemberUpdated]]):
    query = MemberJoined()

    async def handle(self) -> None:
        event = self.ctx.chat_member
        chat = await self.ctx.chat_service.get_by_telegram_id(event.chat.id)
        if chat is None:
            raise ChatNotFoundInDatabase()

        member = event.new_chat_member.user
        if not member.is_bot:
            await self.ctx.chat_service.record_participant_join(
                chat_id=event.chat.id,
                telegram_id=member.id,
                first_name=member.first_name,
                last_name=member.last_name,
                username=member.username,
                joined_at=datetime.fromtimestamp(event.date, timezone.utc).replace(tzinfo=None),
                join_method=self.join_method(),
                added_by=(
                    event.user.id
                    if not event.user.is_bot and not event.via_join_request
                    and not event.via_chat_folder_invite_link and event.invite_link is None
                    else None
                ),
            )

        if not chat.welcome_message:
            return

        await event.answer(chat.welcome_message)

    def join_method(self) -> str:
        event = self.ctx.chat_member
        # Действие совершил не сам вступающий: его добавили, остальные поля не важны.
        if event.new_chat_member.user.id != event.user.id:
            return "added_by_admin"
        if event.via_chat_folder_invite_link:
            return "chat_folder_invite_link"
        if event.invite_link is not None:
            return "invite_link"
        if event.via_join_request:
            return "join_request"
        return "self"


class NewChatMemberRouter(BaseRouter[AppContext]):
    handlers = (BotAddedHandler, NewChatMemberHandler)
