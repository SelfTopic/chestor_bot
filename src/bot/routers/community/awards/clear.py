from typing import Any

from selfrot import CallbackPayload, InlineKeyboard, MessageHandler
from selfrot.filter import HasMessageCallbackQuery, HasReplyUser, HasUser
from selfrot.handlers import CallbackQueryHandler
from selfrot.types import Message

from ....context import AppContext
from ...targeting import ExplicitTargetHandler, RepliedTargetHandler, TargetArgs
from ...types import DataMessageCallbackQuery, TextUserMessage, TextUserReplyMessage
from .commands import AWARDS, EmptyArgs, commands
from .remove import allowed


class ClearPress(CallbackPayload, prefix="awc"):
    actor: int
    recipient: int
    through: int
    confirm: bool


async def ask(ctx: AppContext[Any], recipient: int) -> None:
    chat = ctx.nickname_chat
    if chat is None:
        await ctx.say(AWARDS.group(), reply=True)
        return
    actor = ctx.message.user.id
    if ctx.message.sender_chat or not await allowed(ctx, actor, recipient):
        await ctx.say(AWARDS.forbidden(), reply=True)
        return
    through = await ctx.award_service.latest(chat, recipient)
    name = (await ctx.names([recipient])).get(recipient, str(recipient))
    if through is None:
        await ctx.say(AWARDS.empty(name=name), reply=True)
        return
    keyboard = InlineKeyboard(width=2)
    for confirm, label in ((True, AWARDS.confirm()), (False, AWARDS.cancel())):
        keyboard.button(
            ctx.text(label),
            ClearPress(actor=actor, recipient=recipient, through=through, confirm=confirm),
        )
    await ctx.message.reply(ctx.text(AWARDS.ask(name=name)), reply_markup=keyboard.markup())


class ClearOwnHandler(MessageHandler[AppContext[TextUserMessage]]):
    cmd = commands("снять все награды", "clear awards", EmptyArgs, strict=True)
    query = cmd & HasUser() & ~HasReplyUser()

    async def handle(self) -> None:
        await ask(self.ctx, self.ctx.message.user.id)


class ClearRepliedHandler(RepliedTargetHandler[EmptyArgs, AppContext[TextUserReplyMessage]]):
    cmd = commands("снять все награды", "clear awards", EmptyArgs)
    query = cmd & HasUser() & HasReplyUser()
    usage = AWARDS.clear_usage()

    async def perform(self, telegram_id: int, args: EmptyArgs) -> None:
        await ask(self.ctx, telegram_id)


class ClearHandler(ExplicitTargetHandler[TargetArgs, AppContext[TextUserMessage]]):
    cmd = commands("снять все награды", "clear awards", TargetArgs)
    query = cmd & HasUser() & ~HasReplyUser()
    usage = AWARDS.clear_usage()

    async def perform(self, telegram_id: int, args: TargetArgs) -> None:
        await ask(self.ctx, telegram_id)


class ClearPressHandler(CallbackQueryHandler[AppContext[DataMessageCallbackQuery]]):
    press = ClearPress.filter()
    query = press & HasMessageCallbackQuery()

    async def handle(self) -> None:
        ctx = self.ctx
        data = self.press.parse(ctx)
        chat = ctx.nickname_chat
        callback = ctx.callback_query
        message = callback.message
        if data.actor != callback.user.id:
            await callback.answer(ctx.text(AWARDS.wrong_user()), show_alert=True)
            return
        if chat is None or not isinstance(message, Message):
            await callback.answer()
            return
        if data.confirm:
            if not await allowed(ctx, callback.user.id, data.recipient):
                await callback.answer(ctx.text(AWARDS.forbidden()), show_alert=True)
                return
            # Вручённые после запроса подтверждения награды в очистку не входят.
            count = await ctx.award_service.clear(chat, data.recipient, data.through)
            line = AWARDS.cleared(count=count)
        else:
            line = AWARDS.cancelled()
        await message.edit_text(ctx.text(line))
        await callback.answer()
