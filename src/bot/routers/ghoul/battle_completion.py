import logging

from selfrot import Bot
from selfrot.exceptions import TelegramAPIError

from src.bot.dialogs import Dialogs
from src.bot.services.battle import BattleUpdate
from src.bot.session_services import SessionServices

logger = logging.getLogger(__name__)


async def complete_battle_continuation(
    bot: Bot, services: SessionServices, update: BattleUpdate
) -> None:
    session = update.session
    finished = update.finished
    if (
        session is None
        or finished is None
        or session.continuation != "eat_human"
        or finished.mode != "mob"
        or finished.mob_outcome is None
        or finished.mob_outcome.winner != "a"
    ):
        return

    telegram_id = session.participant_ids[0]
    ghoul, restored = await services.ghoul_service.eat_human(telegram_id)
    language = await services.language_service.of_chat(
        session.chat_id or telegram_id
    )
    text = services.dialog_service.text_in(language)
    line = Dialogs.eat_human.done(
        restored=restored,
        hunger=ghoul.hunger,
        count=ghoul.eat_humans,
    )
    try:
        await bot.send_message(
            chat_id=session.chat_id or telegram_id,
            text=text(line),
        )
    except TelegramAPIError:
        logger.warning(
            "battle %s: failed to deliver the human-eating result", session.id
        )


__all__ = ["complete_battle_continuation"]
