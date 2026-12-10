from dataclasses import dataclass

from .actions import CombatAction


@dataclass(frozen=True)
class RoundResult:
    number: int
    action_a: CombatAction
    action_b: CombatAction
    hp_damage_a: float
    hp_damage_b: float
    posture_damage_a: float
    posture_damage_b: float
    healed_a: float
    healed_b: float
    broken_a: bool
    broken_b: bool


__all__ = ["RoundResult"]
