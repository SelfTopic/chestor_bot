from __future__ import annotations

from enum import StrEnum
from random import Random

from ....game_configs import COMBAT_CONFIG
from .actions import CombatAction


class MobArchetype(StrEnum):
    CCG_PUNISHER = "ccg_punisher"
    UKAKU_HUNTER = "ukaku_hunter"
    RINKAKU_BERSERKER = "rinkaku_berserker"
    TACTICIAN = "tactician"


def choose_mob_action(
    archetype: MobArchetype,
    round_number: int,
    player_history: list[CombatAction],
    rng: Random,
) -> tuple[CombatAction, float]:
    if archetype is MobArchetype.CCG_PUNISHER:
        action = (
            CombatAction.PARRY
            if rng.random() < COMBAT_CONFIG.mob_parry_chance
            else CombatAction.QUICK_STRIKE
        )
        return action, 1.0

    if archetype is MobArchetype.UKAKU_HUNTER:
        if round_number <= COMBAT_CONFIG.hunter_opening_rounds:
            return CombatAction.QUICK_STRIKE, COMBAT_CONFIG.hunter_posture_multiplier
        if round_number == COMBAT_CONFIG.hunter_loses_tempo_round:
            return CombatAction.CONCENTRATE, 1.0
        action = rng.choice(
            (CombatAction.QUICK_STRIKE, CombatAction.CONCENTRATE)
        )
        return action, 1.0

    if archetype is MobArchetype.RINKAKU_BERSERKER:
        return CombatAction.CRUSHING_BLOW, 1.0

    if len(player_history) >= 2 and player_history[-1] is player_history[-2]:
        return counter_action(player_history[-1]), 1.0

    return rng.choice(tuple(CombatAction)), 1.0


def counter_action(action: CombatAction) -> CombatAction:
    if action is CombatAction.QUICK_STRIKE:
        return CombatAction.PARRY
    if action is CombatAction.PARRY:
        return CombatAction.CRUSHING_BLOW
    if action is CombatAction.CRUSHING_BLOW:
        return CombatAction.QUICK_STRIKE
    return CombatAction.QUICK_STRIKE


__all__ = ["MobArchetype", "choose_mob_action", "counter_action"]
