import logging

from selfrot import Bot
from selfrot.exceptions import TelegramAPIError
from selfrot.types import InlineKeyboardMarkup

from src.bot.services.battle import BattleUpdate
from src.bot.services.battle_sessions import BattleSession
from src.bot.session_services import SessionServices

from ..utils import quiet_edit
from .battle_display import battle_screen
from .battle_keyboards import battle_keyboard, outcome_keyboard

logger = logging.getLogger(__name__)


async def send_mob_prompt(
    bot: Bot, services: SessionServices, session: BattleSession
) -> bool:
    telegram_id = session.participant_ids[0]
    chat_id = session.chat_id or telegram_id
    language = await services.language_service.of_chat(chat_id)
    text = services.dialog_service.text_in(language)
    try:
        message = await bot.send_message(
            chat_id=chat_id,
            text=battle_screen(services.dialog_service, language, session),
            reply_markup=battle_keyboard(text, session, telegram_id),
        )
    except TelegramAPIError:
        logger.warning(
            "battle %s: failed to send the action prompt to %s",
            session.id,
            chat_id,
        )
        return False
    session.prompt_message_ids[telegram_id] = message.message_id
    session.prompt_chat_ids[telegram_id] = chat_id
    return True


async def send_duel_prompts(
    bot: Bot, services: SessionServices, session: BattleSession
) -> bool:
    for telegram_id in session.participant_ids:
        language = await services.language_service.of_chat(telegram_id)
        text = services.dialog_service.text_in(language)
        try:
            message = await bot.send_message(
                chat_id=telegram_id,
                text=battle_screen(
                    services.dialog_service,
                    language,
                    session,
                ),
                reply_markup=battle_keyboard(text, session, telegram_id),
            )
        except TelegramAPIError:
            logger.warning(
                "battle %s: failed to send the action prompt to %s",
                session.id,
                telegram_id,
            )
            return False
        session.prompt_message_ids[telegram_id] = message.message_id
        session.prompt_chat_ids[telegram_id] = telegram_id

    if not session.is_private_origin and session.chat_id is not None:
        language = await services.language_service.of_chat(session.chat_id)
        try:
            message = await bot.send_message(
                chat_id=session.chat_id,
                text=battle_screen(
                    services.dialog_service,
                    language,
                    session,
                ),
            )
        except TelegramAPIError:
            logger.warning(
                "battle %s: failed to publish the round log to %s",
                session.id,
                session.chat_id,
            )
        else:
            session.public_message_id = message.message_id
    return True


async def update_battle_messages(
    bot: Bot, services: SessionServices, update: BattleUpdate
) -> None:
    session = update.session
    if session is None:
        return

    if session.mode == "mob":
        telegram_id = session.participant_ids[0]
        chat_id = session.prompt_chat_ids.get(telegram_id)
        message_id = session.prompt_message_ids.get(telegram_id)
        if chat_id is not None and message_id is not None:
            language = await services.language_service.of_chat(chat_id)
            text = services.dialog_service.text_in(language)
            keyboard = (
                None
                if update.finished is not None
                else battle_keyboard(text, session, telegram_id)
            )
            await _edit(
                bot,
                chat_id,
                message_id,
                battle_screen(
                    services.dialog_service,
                    language,
                    session,
                    round_result=update.round_result,
                    finished=update.finished,
                ),
                keyboard,
            )
        return

    for telegram_id in session.participant_ids:
        chat_id = session.prompt_chat_ids.get(telegram_id)
        message_id = session.prompt_message_ids.get(telegram_id)
        if chat_id is None or message_id is None:
            continue
        language = await services.language_service.of_chat(chat_id)
        text = services.dialog_service.text_in(language)
        waiting = telegram_id in session.submitted_actions
        keyboard = None
        if update.finished is None and not waiting:
            keyboard = battle_keyboard(text, session, telegram_id)
        if (
            update.finished is not None
            and update.finished.winner_telegram_id == telegram_id
            and session.duel_id is not None
        ):
            keyboard = outcome_keyboard(
                text, session.duel_id, telegram_id
            )
        await _edit(
            bot,
            chat_id,
            message_id,
            battle_screen(
                services.dialog_service,
                language,
                session,
                round_result=update.round_result,
                waiting=waiting,
                finished=update.finished,
            ),
            keyboard,
        )

    if (
        update.round_result is not None
        and session.public_message_id is not None
        and session.chat_id is not None
    ):
        language = await services.language_service.of_chat(session.chat_id)
        await _edit(
            bot,
            session.chat_id,
            session.public_message_id,
            battle_screen(
                services.dialog_service,
                language,
                session,
                round_result=update.round_result,
                finished=update.finished,
            ),
            None,
        )


async def _edit(
    bot: Bot,
    chat_id: int,
    message_id: int,
    text: str,
    keyboard: InlineKeyboardMarkup | None,
) -> None:
    with quiet_edit("battle screen"):
        await bot.edit_message_text(
            chat_id=chat_id,
            message_id=message_id,
            text=text,
            reply_markup=keyboard,
        )


__all__ = ["send_duel_prompts", "send_mob_prompt", "update_battle_messages"]
