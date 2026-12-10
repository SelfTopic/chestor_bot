from ....types import KaguneType
from ....game_configs import COMBAT_CONFIG
from .actions import CombatAction
from .fighter import CombatState


def action_hunger_cost(state: CombatState, action: CombatAction) -> int:
    cost = COMBAT_CONFIG.action_costs[action.value]
    if cost == 0:
        return 0
    if KaguneType.UKAKU in state.kagune_types:
        cost += COMBAT_CONFIG.ukaku_action_cost
    if KaguneType.BIKAKU in state.kagune_types:
        cost -= COMBAT_CONFIG.bikaku_action_discount
    return max(1, cost)


def can_choose_action(state: CombatState, action: CombatAction) -> bool:
    if (
        action is CombatAction.PARRY
        and state.hunger <= COMBAT_CONFIG.hunger_frenzy_threshold
    ):
        return False
    return state.hunger >= action_hunger_cost(state, action)


def spend_hunger(state: CombatState, action: CombatAction) -> None:
    state.hunger -= action_hunger_cost(state, action)


def add_posture_damage(state: CombatState, damage: float) -> None:
    state.posture = max(0.0, state.posture - damage)
    if state.posture == 0:
        state.broken = True


def take_hp_damage(state: CombatState, damage: float) -> float:
    before = state.hp
    state.hp = max(0.0, state.hp - damage)
    state.update_wounded_status()
    return before - state.hp


__all__ = [
    "action_hunger_cost",
    "can_choose_action",
    "spend_hunger",
    "add_posture_damage",
    "take_hp_damage",
]
