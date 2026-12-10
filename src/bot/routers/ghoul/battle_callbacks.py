from selfrot import BaseRouter
from selfrot.handlers import CallbackQueryHandler
from selfrot.types import DataCallbackQuery

from src.bot.dialogs import Dialogs
from src.bot.services.battle_engine.core import CombatAction

from ...context import AppContext
from .battle_callback_data import BattleMove
from .battle_completion import complete_battle_continuation
from .battle_messaging import update_battle_messages


class BattleMoveHandler(CallbackQueryHandler[AppContext[DataCallbackQuery]]):
    move = BattleMove.filter().pressed_by("expected_id")
    query = move

    async def handle(self) -> None:
        payload = self.move.parse(self.ctx)
        update = await self.ctx.battle_service.submit_action(
            payload.session_id,
            self.ctx.callback_query.user.id,
            CombatAction(payload.action),
        )
        callback = self.ctx.callback_query
        text = self.ctx.text

        if update.status in ("waiting", "round", "finished", "timed_out"):
            await callback.answer()
            await update_battle_messages(self.ctx.bot, self.ctx, update)
            if update.finished is not None:
                await complete_battle_continuation(self.ctx.bot, self.ctx, update)
            return
        if update.status in ("stale", "unavailable", "already_chosen"):
            line = {
                "stale": Dialogs.fight.stale(),
                "unavailable": Dialogs.fight.unavailable(),
                "already_chosen": Dialogs.fight.already_chosen(),
            }[update.status]
            await callback.answer(text(line), show_alert=update.status == "stale")
            return
        await callback.answer(text(Dialogs.fight.not_your_button()), show_alert=True)


class NotYourBattleButtonHandler(
    CallbackQueryHandler[AppContext[DataCallbackQuery]]
):
    query = BattleMove.filter()

    async def handle(self) -> None:
        await self.ctx.callback_query.answer(
            self.ctx.text(Dialogs.fight.not_your_button()), show_alert=True
        )


class BattleRouter(BaseRouter[AppContext]):
    handlers = (BattleMoveHandler, NotYourBattleButtonHandler)


__all__ = ["BattleRouter"]
