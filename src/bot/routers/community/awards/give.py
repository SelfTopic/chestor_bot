from typing import Any, Self

from selfrot import CommandArgs, Rest
from selfrot.exceptions import TelegramAPIError
from selfrot.filter import HasReplyUser, HasUser
from selfrot.types import ChatMemberRestricted

from src.bot.dialogs import Line
from src.bot.services.award import COOLDOWN, AwardProblem
from src.database.models.award import DESCRIPTION_LIMIT, TITLE_LIMIT

from ....context import AppContext
from ...targeting import ExplicitTargetHandler, RepliedTargetHandler, TargetArgs, is_bot_target
from ...types import TextUserMessage, TextUserReplyMessage
from .commands import AWARDS, commands


def rejected(problem: AwardProblem) -> Line:
    match problem:
        case AwardProblem.SELF:
            return AWARDS.same_user()
        case AwardProblem.TITLE:
            return AWARDS.title_limit(limit=TITLE_LIMIT)
        case AwardProblem.DESCRIPTION:
            return AWARDS.description_limit(limit=DESCRIPTION_LIMIT)
        case AwardProblem.COOLDOWN:
            return AWARDS.cooldown(seconds=int(COOLDOWN.total_seconds()))


class Give:
    ctx: AppContext[Any]
    usage = AWARDS.give_usage()
    reply_errors = True

    async def give(self, recipient: int, text: str, name: str | None = None) -> None:
        ctx = self.ctx
        chat = ctx.nickname_chat
        if chat is None:
            await ctx.say(AWARDS.group(), reply=True)
            return
        if ctx.message.sender_chat or is_bot_target(ctx, recipient):
            await ctx.say(AWARDS.person(), reply=True)
            return
        if name is None and not await ctx.award_service.participant(chat, recipient):
            try:
                member = await ctx.bot.get_chat_member(chat, recipient)
            except TelegramAPIError:
                await ctx.say(AWARDS.person(), reply=True)
                return
            if (
                member.user.is_bot
                or member.status in ("left", "kicked")
                or isinstance(member, ChatMemberRestricted)
                and not member.is_member
            ):
                await ctx.say(AWARDS.person(), reply=True)
                return
            name = member.user.first_name
        author = ctx.message.user.id
        result = await ctx.award_service.give(chat, author, recipient, text, name)
        if isinstance(result, AwardProblem):
            await ctx.say(rejected(result), reply=True)
            return
        names = await ctx.names((author, recipient))
        await ctx.say(
            AWARDS.given(
                icon=result.icon,
                title=result.title,
                number=result.number,
                author=names[author],
                name=names[recipient],
            ),
            reply=True,
        )


class GiveRepliedArgs(CommandArgs):
    text: Rest


class GiveRepliedHandler(
    Give, RepliedTargetHandler[GiveRepliedArgs, AppContext[TextUserReplyMessage]]
):
    cmd = commands("наградить", "award", GiveRepliedArgs)
    query = cmd & HasUser() & HasReplyUser()

    async def perform(self, telegram_id: int, args: GiveRepliedArgs) -> None:
        await self.give(telegram_id, args.text, self.ctx.message.reply_to_message.user.first_name)


class GiveArgs(TargetArgs):
    text: Rest

    def for_mention(self, name: str) -> Self | None:
        # Кликабельное имя внутри описания не должно подменить адресата.
        if name.split(maxsplit=1)[:1] != [self.target]:
            return None
        # В target попало только первое слово имени, остальное оказалось в Rest.
        tail = name.removeprefix(self.target).lstrip()
        return self.model_copy(update={"text": self.text.removeprefix(tail).lstrip()})


class GiveHandler(Give, ExplicitTargetHandler[GiveArgs, AppContext[TextUserMessage]]):
    cmd = commands("наградить", "award", GiveArgs)
    query = cmd & HasUser() & ~HasReplyUser()

    async def perform(self, telegram_id: int, args: GiveArgs) -> None:
        await self.give(telegram_id, args.text)
