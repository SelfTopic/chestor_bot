from __future__ import annotations

from ....types import KaguneType
from ....game_configs import COMBAT_CONFIG
from .actions import CombatAction
from .fighter import CombatState


def advantage(own: float, other: float) -> float:
    if other <= 0:
        return 2.0 if own > 0 else 1.0
    return max(
        COMBAT_CONFIG.minimum_advantage,
        min(COMBAT_CONFIG.maximum_advantage, own / other),
    )


def hp_damage(
    attacker: CombatState,
    target: CombatState,
    *,
    action: CombatAction,
    guard_multiplier: float | None = None,
    action_multiplier: float = 1.0,
) -> float:
    if guard_multiplier is None:
        if target.broken:
            guard_multiplier = COMBAT_CONFIG.broken_hp_multiplier
        elif target.posture > 0:
            guard_multiplier = COMBAT_CONFIG.guarded_hp_multiplier
        else:
            guard_multiplier = 1.0

    hunger_multiplier = (
        COMBAT_CONFIG.hunger_frenzy_damage_multiplier
        if target.hunger <= COMBAT_CONFIG.hunger_frenzy_threshold
        else 1.0
    )
    damage = (
        COMBAT_CONFIG.hp_damage_share
        * target.max_health
        * advantage(attacker.attack_power, target.effective_dexterity)
        * guard_multiplier
        * action_multiplier
        * hunger_multiplier
    )
    if action is CombatAction.QUICK_STRIKE and KaguneType.UKAKU in attacker.kagune_types:
        damage *= COMBAT_CONFIG.ukaku_quick_strike_multiplier
    return damage


def posture_damage(
    attacker: CombatState,
    target: CombatState,
    *,
    action: CombatAction,
    stance_multiplier: float = 1.0,
) -> float:
    damage = COMBAT_CONFIG.posture_damage * advantage(
        attacker.attack_power, target.fighter.strength
    )
    damage *= stance_multiplier
    if (
        action is CombatAction.CRUSHING_BLOW
        and KaguneType.RINKAKU in attacker.kagune_types
    ):
        damage *= COMBAT_CONFIG.rinkaku_crushing_blow_multiplier
    if KaguneType.RINKAKU in target.kagune_types:
        damage *= COMBAT_CONFIG.rinkaku_posture_damage_multiplier
    return damage


def round_healing(healer: CombatState, enemy: CombatState) -> float:
    heal = COMBAT_CONFIG.regeneration_health_share * healer.max_health * advantage(
        healer.fighter.regeneration, enemy.attack_power
    )
    if KaguneType.RINKAKU in healer.kagune_types:
        heal *= COMBAT_CONFIG.rinkaku_healing_multiplier
    return heal


__all__ = ["advantage", "hp_damage", "posture_damage", "round_healing"]
