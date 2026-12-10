import logging

from selfrot import Bot
from selfrot.exceptions import TelegramAPIError

from src.bot.dialogs import Dialogs
from src.bot.game_configs import COMBAT_CONFIG, DUEL_CONFIG
from src.bot.services.battle_sessions import BattleSessionStore
from src.bot.session_services import SessionServices

from .fight import finalize_outcome
from .services import DuelServices

logger = logging.getLogger(__name__)


def stage_timeouts() -> dict[str, float]:
    return {
        "awaiting_consent": DUEL_CONFIG.invite_timeout_seconds,
        "awaiting_serious_or_handicap": DUEL_CONFIG.invite_timeout_seconds,
        "running": COMBAT_CONFIG.action_timeout_seconds,
        "awaiting_winner_choice": DUEL_CONFIG.winner_choice_timeout_seconds,
    }


# Гонку «нажатие против таймаута» закрывает atomic_update: стадию уводит тот, кто первый.
async def expire_overdue_duels(
    services: SessionServices, sessions: BattleSessionStore, bot: Bot
) -> None:
    duels = DuelServices.from_services(services)
    active_duel_ids = {
        session.duel_id
        for session in sessions.active_sessions()
        if session.duel_id is not None
    }
    for duel_id, stage in await duels.duel_service.overdue(stage_timeouts()):
        if stage == "running" and duel_id in active_duel_ids:
            continue
        try:
            if stage == "awaiting_consent":
                await _expire_consent(services, duels, bot, duel_id)
            elif stage == "awaiting_winner_choice":
                await _expire_outcome(duels, bot, duel_id)
            else:
                await _expire_abandoned(duels, duel_id, stage)
            await services.session.commit()
        except Exception:
            logger.exception("duel %s: %s expiry failed", duel_id, stage)
            await services.session.rollback()
            await duels.duel_service.restart_countdown(duel_id, stage)
            await services.session.commit()


async def _expire_consent(
    services: SessionServices, duels: DuelServices, bot: Bot, duel_id: int
) -> None:
    updated = await duels.duel_service.atomic_update(
        duel_id, "awaiting_consent", stage="done"
    )
    if not updated:
        return
    await duels.battle_record_service.release(
        updated.initiator_telegram_id, updated.target_telegram_id
    )
    await services.session.commit()

    if updated.consent_message_id:
        try:
            await bot.delete_message(
                chat_id=updated.chat_id, message_id=updated.consent_message_id
            )
        except TelegramAPIError:
            logger.warning("duel %s: failed to remove expired invitation", duel_id)

    target_chat_ids = {updated.initiator_telegram_id, updated.target_telegram_id}
    if not updated.is_private_origin:
        target_chat_ids.add(updated.chat_id)
    for chat_id in target_chat_ids:
        text = await duels.languages.text_for(chat_id)
        try:
            await bot.send_message(
                chat_id=chat_id, text=text(Dialogs.duel.consent.timeout())
            )
        except TelegramAPIError:
            logger.warning("duel %s: failed to notify %s about expiry", duel_id, chat_id)


async def _expire_abandoned(
    duels: DuelServices, duel_id: int, stage: str
) -> None:
    updated = await duels.duel_service.atomic_update(
        duel_id, stage, stage="done"
    )
    if updated:
        await duels.battle_record_service.release(
            updated.initiator_telegram_id, updated.target_telegram_id
        )


async def _expire_outcome(duels: DuelServices, bot: Bot, duel_id: int) -> None:
    updated = await duels.duel_service.atomic_update(
        duel_id,
        "awaiting_winner_choice",
        stage="done",
        winner_choice="outcome_release",
    )
    if updated:
        await finalize_outcome(bot, updated, "outcome_release", duels)


__all__ = ["expire_overdue_duels", "stage_timeouts"]
