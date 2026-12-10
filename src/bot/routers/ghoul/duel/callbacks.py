import logging

from selfrot.exceptions import TelegramAPIError
from selfrot.handlers import CallbackQueryHandler
from selfrot.types import DataCallbackQuery

from src.bot.dialogs import Dialogs

from ....context import AppContext
from ...utils import quiet_edit
from ..duel_callback_data import DuelPress
from .fight import finalize_outcome, start_duel_fight
from .keyboards import consent_keyboard
from .services import DuelServices

logger = logging.getLogger(__name__)


class DuelPressHandler(CallbackQueryHandler[AppContext[DataCallbackQuery]]):
    press = DuelPress.filter().pressed_by("expected_id")
    query = press

    async def handle(self) -> None:
        payload = self.press.parse(self.ctx)
        services = DuelServices.from_services(self.ctx)
        if payload.action in ("consent_initiator", "consent_target"):
            await self.consent(payload, services)
        else:
            await self.outcome(payload, services)

    async def consent(self, payload: DuelPress, services: DuelServices) -> None:
        callback = self.ctx.callback_query
        bot = self.ctx.bot
        field = (
            "initiator_consented"
            if payload.action == "consent_initiator"
            else "target_consented"
        )
        updated = await services.duel_service.atomic_update(
            payload.duel_id, "awaiting_consent", **{field: True}
        )
        if not updated:
            await callback.answer(
                self.ctx.text(Dialogs.duel.consent.stale()), show_alert=True
            )
            return

        if not (updated.initiator_consented and updated.target_consented):
            await callback.answer(self.ctx.text(Dialogs.duel.consent.accepted()))
            if updated.consent_message_id:
                with quiet_edit("duel consent"):
                    await bot.edit_message_text(
                        chat_id=updated.chat_id,
                        message_id=updated.consent_message_id,
                        text=self.ctx.text(Dialogs.duel.consent.one_confirmed()),
                        reply_markup=consent_keyboard(
                            self.ctx.text,
                            payload.duel_id,
                            updated.initiator_telegram_id,
                            updated.target_telegram_id,
                        ),
                    )
            return

        await callback.answer(self.ctx.text(Dialogs.duel.consent.both_confirmed()))
        if updated.consent_message_id:
            try:
                await bot.delete_message(
                    chat_id=updated.chat_id,
                    message_id=updated.consent_message_id,
                )
            except TelegramAPIError:
                logger.warning("duel %s: failed to remove the invitation", updated.id)

        duel = await services.duel_service.atomic_update(
            updated.id, "awaiting_consent", stage="running"
        )
        if duel is not None:
            await start_duel_fight(bot, duel, self.ctx)

    async def outcome(self, payload: DuelPress, services: DuelServices) -> None:
        callback = self.ctx.callback_query
        duel = await services.duel_service.atomic_update(
            payload.duel_id,
            "awaiting_winner_choice",
            stage="done",
            winner_choice=payload.action,
        )
        if not duel:
            await callback.answer(self.ctx.text(Dialogs.duel.stale()), show_alert=True)
            return

        await callback.answer(self.ctx.text(Dialogs.duel.accepted()))
        await finalize_outcome(self.ctx.bot, duel, payload.action, services)


class NotYourDuelButtonHandler(
    CallbackQueryHandler[AppContext[DataCallbackQuery]]
):
    query = DuelPress.filter()

    async def handle(self) -> None:
        await self.ctx.callback_query.answer(
            self.ctx.text(Dialogs.duel.not_your_button()), show_alert=True
        )


__all__ = ["DuelPressHandler", "NotYourDuelButtonHandler"]
