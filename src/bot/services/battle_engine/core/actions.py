from enum import StrEnum


class CombatAction(StrEnum):
    QUICK_STRIKE = "quick_strike"
    PARRY = "parry"
    CRUSHING_BLOW = "crushing_blow"
    CONCENTRATE = "concentrate"


__all__ = ["CombatAction"]
