from selfrot import InlineKeyboard
from selfrot.types import InlineKeyboardMarkup

from src.bot.dialogs import Dialogs, LineText

from ..duel_callback_data import DuelPress

BUTTONS = Dialogs.duel.buttons


def consent_keyboard(
    text: LineText, duel_id: int, initiator_id: int, target_id: int
) -> InlineKeyboardMarkup:
    return (
        InlineKeyboard()
        .button(
            text(BUTTONS.consent_initiator()),
            DuelPress(
                duel_id=duel_id, action="consent_initiator", expected_id=initiator_id
            ),
        )
        .button(
            text(BUTTONS.consent_target()),
            DuelPress(duel_id=duel_id, action="consent_target", expected_id=target_id),
        )
        .markup()
    )
