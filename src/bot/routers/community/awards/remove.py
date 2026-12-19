from typing import Any

from pydantic import Field
from selfrot import CommandArgs, MessageHandler
from selfrot.filter import HasReplyUser, HasUser

from ....context import AppContext
from ...targeting import ExplicitTargetHandler, RepliedTargetHandler, TargetArgs
from ...types import TextUserMessage, TextUserReplyMessage
from .commands import AWARDS, commands


async def allowed(ctx: AppContext[Any], actor: int, recipient: int) -> bool:
    return actor == recipient or any(
        admin.user.id == actor for admin in await ctx.chat_administrators()
    )


async def remove(ctx: AppContext[Any], recipient: int, number: int) -> None:
    chat = ctx.nickname_chat
    if chat is None:
        await ctx.say(AWARDS.group(), reply=True)
        return
    sender = ctx.message.sender_chat
    if sender is not None:
        authorized = sender.id == chat
    else:
        authorized = await allowed(ctx, ctx.message.user.id, recipient)
    if not authorized:
        await ctx.say(AWARDS.forbidden(), reply=True)
        return
    title = await ctx.award_service.remove(chat, recipient, number)
    await ctx.say(AWARDS.removed(title=title) if title else AWARDS.missing(), reply=True)


class NumberArgs(CommandArgs):
    number: int = Field(ge=1, le=2**31 - 1)


class RemoveOwnHandler(MessageHandler[AppContext[TextUserMessage]]):
    cmd = commands("снять награду", "remove award", NumberArgs, strict=True)
    query = cmd & HasUser() & ~HasReplyUser()

    async def handle(self) -> None:
        await remove(self.ctx, self.ctx.message.user.id, self.cmd.parse(self.ctx).number)


class RemoveRepliedHandler(RepliedTargetHandler[NumberArgs, AppContext[TextUserReplyMessage]]):
    cmd = commands("снять награду", "remove award", NumberArgs)
    query = cmd & HasUser() & HasReplyUser()
    usage = AWARDS.remove_usage()

    async def perform(self, telegram_id: int, args: NumberArgs) -> None:
        await remove(self.ctx, telegram_id, args.number)


class RemoveArgs(TargetArgs, NumberArgs):
    pass


class RemoveHandler(ExplicitTargetHandler[RemoveArgs, AppContext[TextUserMessage]]):
    cmd = commands("снять награду", "remove award", RemoveArgs)
    query = cmd & HasUser() & ~HasReplyUser()
    usage = AWARDS.remove_usage()

    async def perform(self, telegram_id: int, args: RemoveArgs) -> None:
        await remove(self.ctx, telegram_id, args.number)
