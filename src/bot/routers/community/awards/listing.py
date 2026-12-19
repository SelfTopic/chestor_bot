from typing import Any

from selfrot import MessageHandler
from selfrot.filter import HasMessageCallbackQuery, HasReplyUser, HasUser, Text
from selfrot.handlers import CallbackQueryHandler
from selfrot.types import Message

from ....context import AppContext
from ...targeting import ExplicitTargetHandler, RepliedTargetHandler, TargetArgs
from ...types import DataMessageCallbackQuery, TextUserMessage, TextUserReplyMessage, UserMessage
from .commands import AWARDS, EmptyArgs, commands
from .render import PagePress, listing, navigation


async def show(
    ctx: AppContext[Any], recipient: int, index: int = 0, edit: Message | None = None
) -> None:
    chat = ctx.nickname_chat
    if chat is None:
        await ctx.say(AWARDS.group(), reply=True)
        return
    page = await ctx.award_service.page(chat, recipient, index)
    names = await ctx.names([recipient, *(award.author_id for award in page.awards)])
    name = names.get(recipient, str(recipient))
    if not page.awards and edit is None:
        reply = ctx.message.reply_to_message
        if reply and reply.user and reply.user.id == recipient:
            name = await ctx.name(recipient, reply.user.first_name)
        await ctx.say(AWARDS.empty(name=name), reply=True)
        return
    rich = listing(ctx.text, name, page, names)
    markup = navigation(ctx.text, recipient, page)
    if edit is None:
        await ctx.message.reply_rich_message(rich_message=rich, reply_markup=markup)
    else:
        await edit.edit_text(rich_message=rich, reply_markup=markup)


class MyAwardsHandler(MessageHandler[AppContext[UserMessage]]):
    query = (
        Text("мои награды", ignore_case=True)
        | Text("my awards", ignore_case=True)
        | ((Text("награды", ignore_case=True) | Text("awards", ignore_case=True)) & ~HasReplyUser())
    ) & HasUser()

    async def handle(self) -> None:
        await show(self.ctx, self.ctx.message.user.id)


class AwardsRepliedHandler(RepliedTargetHandler[EmptyArgs, AppContext[TextUserReplyMessage]]):
    cmd = commands("награды", "awards", EmptyArgs)
    query = cmd & HasUser() & HasReplyUser()
    usage = AWARDS.list_usage()

    async def perform(self, telegram_id: int, args: EmptyArgs) -> None:
        await show(self.ctx, telegram_id)


class AwardsHandler(ExplicitTargetHandler[TargetArgs, AppContext[TextUserMessage]]):
    cmd = commands("награды", "awards", TargetArgs)
    query = cmd & HasUser() & ~HasReplyUser()
    usage = AWARDS.list_usage()

    async def perform(self, telegram_id: int, args: TargetArgs) -> None:
        await show(self.ctx, telegram_id)


class PageHandler(CallbackQueryHandler[AppContext[DataMessageCallbackQuery]]):
    press = PagePress.filter()
    query = press & HasMessageCallbackQuery()

    async def handle(self) -> None:
        data = self.press.parse(self.ctx)
        callback = self.ctx.callback_query
        await callback.answer()
        if (
            data.page >= 0
            and self.ctx.nickname_chat is not None
            and isinstance(callback.message, Message)
        ):
            await show(self.ctx, data.recipient, data.page, callback.message)
