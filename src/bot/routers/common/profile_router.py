from selfrot import BaseRouter, MessageHandler
from selfrot.filter import Command, HasUser, Text

from src.bot.dialogs import Dialogs
from src.bot.dialogs.vocab import RACE_NAMES
from src.bot.utils import format_amount

from ...context import AppContext
from ..profile_awards import award_line, with_awards
from ..types import UserMessage
from .chat_profile import chat_profile


class ProfileHandler(MessageHandler[AppContext[UserMessage]]):
    query = (
        Text("профиль", ignore_case=True)
        | Text("profile", ignore_case=True)
        | Command("profile")
    ) & HasUser()

    async def handle(self) -> None:
        user = await self.ctx.db_user()

        race = self.ctx.user_service.race(user.race_bit)

        race_name = Dialogs.profile.unknown_race() if not race else RACE_NAMES[race]

        balance = await self.ctx.user_service.balance(user.telegram_id)
        name = await self.ctx.name(user.telegram_id, user.full_name)
        if self.ctx.nickname_chat is not None:
            await chat_profile(
                self.ctx,
                self.ctx.nickname_chat,
                user.telegram_id,
                name,
                self.ctx.text(race_name),
                balance,
            )
            return
        card = Dialogs.profile.card(
            name=name, race=race_name, balance=format_amount(balance)
        )
        await self.ctx.say(
            with_awards(card, await award_line(self.ctx, user.telegram_id))
        )


class ProfileRouter(BaseRouter[AppContext]):
    handlers = (ProfileHandler,)
