import logging

from selfrot import Bot
from selfrot.exceptions import TelegramAPIError

from src.bot.dialogs import Dialogs, LineText
from src.bot.session_services import SessionServices
from src.database.models import DuelSession

from ....repositories.fight import Score
from ....services.battle import DuelOutcome
from ..battle_messaging import send_duel_prompts
from .services import DuelServices

logger = logging.getLogger(__name__)


async def start_duel_fight(
    bot: Bot, duel: DuelSession, services: SessionServices
) -> None:
    session = await services.battle_service.start_duel(duel)
    if session is None:
        return
    if not await send_duel_prompts(bot, services, session):
        await services.battle_service.cancel_duel_start(session)


async def finalize_outcome(
    bot: Bot, duel: DuelSession, action: str, services: DuelServices
) -> None:
    outcome = await services.battle.resolve_duel_outcome(duel, action)
    outcome_chat_id = duel.winner_telegram_id
    if duel.outcome_message_id is not None and outcome_chat_id is not None:
        try:
            await bot.edit_message_reply_markup(
                chat_id=outcome_chat_id,
                message_id=duel.outcome_message_id,
                reply_markup=None,
            )
        except TelegramAPIError:
            logger.warning("duel %s: failed to remove the outcome buttons", duel.id)

    chat_ids = {duel.initiator_telegram_id, duel.target_telegram_id}
    if not duel.is_private_origin:
        chat_ids.add(duel.chat_id)

    for chat_id in chat_ids:
        text = await services.languages.text_for(chat_id)
        try:
            await bot.send_message(
                chat_id=chat_id, text=outcome_text(text, outcome)
            )
        except TelegramAPIError:
            logger.warning("duel %s: failed to send outcome to %s", duel.id, chat_id)


def outcome_text(text: LineText, outcome: DuelOutcome) -> str:
    phrases = Dialogs.duel.outcome
    winner, loser = outcome.winner_name, outcome.loser_name

    if outcome.action == "outcome_rob":
        line = (
            phrases.robbed(winner=winner, loser=loser, amount=outcome.reward_balance)
            if outcome.reward_balance
            else phrases.robbed_nothing(winner=winner, loser=loser)
        )
    elif outcome.action == "outcome_eat":
        line = (
            phrases.eaten(winner=winner, loser=loser, rc=outcome.reward_rc)
            if outcome.reward_rc
            else phrases.eaten_nothing(winner=winner, loser=loser)
        )
    else:
        line = phrases.released(winner=winner, loser=loser)
    result = text(line)

    if outcome.action == "outcome_eat" and outcome.hunger_restored is not None:
        restored = phrases.hunger(winner=winner, restored=outcome.hunger_restored)
        result += "\n" + text(restored)

    if outcome.reward_level_progress is not None:
        progress = f"{outcome.reward_level_progress:.2f}"
        experience = phrases.experience(winner=winner, progress=progress)
        result += "\n\n" + text(experience)

    result += "\n\n" + _score_line(text, winner, outcome.winner_score)
    result += "\n" + _score_line(text, loser, outcome.loser_score)
    return result


def _score_line(text: LineText, name: str, score: Score) -> str:
    return text(
        Dialogs.duel.outcome.score(
            name=name, total=score.total, wins=score.wins, losses=score.losses
        )
    )
