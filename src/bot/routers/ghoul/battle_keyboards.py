from selfrot import InlineKeyboard
from selfrot.types import InlineKeyboardMarkup

from src.bot.dialogs import Dialogs, Line, LineText
from src.bot.services.battle_engine.core import CombatAction, action_hunger_cost
from src.bot.services.battle_sessions import BattleSession

from .battle_callback_data import BattleMove
from .duel_callback_data import DuelAction, DuelPress


def battle_keyboard(
    text: LineText, session: BattleSession, telegram_id: int
) -> InlineKeyboardMarkup:
    state = (
        session.battle.fighter_a
        if telegram_id == session.participant_ids[0]
        else session.battle.fighter_b
    )
    labels = (
        (CombatAction.QUICK_STRIKE, Dialogs.fight.actions.quick_strike),
        (CombatAction.PARRY, Dialogs.fight.actions.parry),
        (CombatAction.CRUSHING_BLOW, Dialogs.fight.actions.crushing_blow),
        (CombatAction.CONCENTRATE, Dialogs.fight.actions.concentrate),
    )
    keyboard = InlineKeyboard(width=1)
    for action, phrase in labels:
        keyboard.button(
            text(phrase(cost=action_hunger_cost(state, action))),
            BattleMove(
                session_id=session.id,
                action=action.value,
                expected_id=telegram_id,
            ),
        )
    return keyboard.markup()


def outcome_keyboard(
    text: LineText, duel_id: int, winner_id: int
) -> InlineKeyboardMarkup:
    buttons = Dialogs.duel.buttons
    keyboard = InlineKeyboard(width=3)
    choices: tuple[tuple[Line, DuelAction], ...] = (
        (buttons.rob(), "outcome_rob"),
        (buttons.release(), "outcome_release"),
        (buttons.eat(), "outcome_eat"),
    )
    for label, action in choices:
        keyboard.button(
            text(label),
            DuelPress(
                duel_id=duel_id,
                action=action,
                expected_id=winner_id,
            ),
        )
    return keyboard.markup()
