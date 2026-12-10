from __future__ import annotations

from dataclasses import dataclass, field

from ....game_configs import PASSIVE_STATS_CONFIG
from ....types import KaguneType
from ....utils.regen_calculate import get_hunger_tier
from .errors import InvalidBattleStatsError

KAGUNE_TYPE_MULTIPLIERS: dict[KaguneType, dict[str, float]] = {
    KaguneType.UKAKU: {"speed": 1.8},
    KaguneType.KOUKAKU: {"strength": 1.6, "speed": 1.3},
    KaguneType.RINKAKU: {
        "dexterity": 1.3,
        "regeneration": 1.8,
        "speed": 1.5,
        "health": 1.5,
    },
    KaguneType.BIKAKU: {
        "strength": 1.5,
        "dexterity": 1.4,
        "regeneration": 1.4,
        "speed": 1.4,
        "health": 1.4,
    },
}

KAGUNE_TYPE_PRIORITY_STAT: dict[KaguneType, str] = {
    KaguneType.UKAKU: "speed",
    KaguneType.KOUKAKU: "strength",
    KaguneType.RINKAKU: "regeneration",
    KaguneType.BIKAKU: "health",
}


def resolve_kagune_multiplier(stat: str, owned_types: frozenset[KaguneType]) -> float:
    touching = [
        kagune_type
        for kagune_type in owned_types
        if stat in KAGUNE_TYPE_MULTIPLIERS.get(kagune_type, {})
    ]
    if not touching:
        return 1.0
    owner = next(
        (
            kagune_type
            for kagune_type in touching
            if KAGUNE_TYPE_PRIORITY_STAT[kagune_type] == stat
        ),
        None,
    )
    if owner is not None:
        return KAGUNE_TYPE_MULTIPLIERS[owner][stat]
    return min(KAGUNE_TYPE_MULTIPLIERS[kagune_type][stat] for kagune_type in touching)


@dataclass(frozen=True)
class FighterSnapshot:
    id: int
    name: str
    strength: int
    dexterity: int
    regeneration: int
    speed: int
    health: int
    hunger: int
    is_kakuja: bool
    kagune_strength: dict[KaguneType, int] = field(default_factory=dict)
    max_health: int | None = None

    def __post_init__(self) -> None:
        if self.max_health is None:
            object.__setattr__(self, "max_health", self.health)

    @property
    def owned_kagune_types(self) -> frozenset[KaguneType]:
        return frozenset(self.kagune_strength)

    @property
    def total_kagune_strength(self) -> int:
        return sum(self.kagune_strength.values())


@dataclass(frozen=True)
class StatBreakdown:
    base: float
    after_hunger: float
    after_kagune: float


@dataclass(frozen=True)
class EffectiveStats:
    strength: float
    dexterity: float
    regeneration: float
    speed: float
    health: float
    kagune_strength: float


def compute_stat_breakdown(
    fighter: FighterSnapshot,
) -> dict[str, StatBreakdown]:
    tier = get_hunger_tier(fighter.hunger)
    kagune_types = fighter.owned_kagune_types
    kakuja_multiplier = (
        PASSIVE_STATS_CONFIG.kakuja_multiplier if fighter.is_kakuja else 1.0
    )

    def breakdown(base: float, stat: str, rising: bool) -> StatBreakdown:
        hunger_multiplier = (
            tier.rising_multiplier if rising else tier.falling_multiplier
        )
        after_hunger = base * hunger_multiplier
        after_kagune = (
            after_hunger
            * resolve_kagune_multiplier(stat, kagune_types)
            * kakuja_multiplier
        )
        return StatBreakdown(base, after_hunger, after_kagune)

    return {
        "strength": breakdown(fighter.strength, "strength", rising=True),
        "dexterity": breakdown(fighter.dexterity, "dexterity", rising=False),
        "speed": breakdown(fighter.speed, "speed", rising=False),
        "health": breakdown(fighter.health, "health", rising=False),
        "regeneration": breakdown(fighter.regeneration, "regeneration", rising=False),
    }


def compute_effective_stats(fighter: FighterSnapshot) -> EffectiveStats:
    breakdown = compute_stat_breakdown(fighter)
    tier = get_hunger_tier(fighter.hunger)
    kakuja_multiplier = (
        PASSIVE_STATS_CONFIG.kakuja_multiplier if fighter.is_kakuja else 1.0
    )
    kagune_strength = (
        fighter.total_kagune_strength * tier.rising_multiplier * kakuja_multiplier
    )
    return EffectiveStats(
        strength=breakdown["strength"].after_kagune,
        dexterity=breakdown["dexterity"].after_kagune,
        regeneration=breakdown["regeneration"].after_kagune,
        speed=breakdown["speed"].after_kagune,
        health=breakdown["health"].after_kagune,
        kagune_strength=kagune_strength,
    )


@dataclass
class CombatState:
    fighter: FighterSnapshot
    hp: float
    hunger: int
    posture: float = 100
    posture_limit: float = 100
    broken: bool = False
    wounded: bool = False

    @classmethod
    def from_snapshot(
        cls, fighter: FighterSnapshot, *, posture: float = 100
    ) -> CombatState:
        state = cls(
            fighter=fighter,
            hp=float(fighter.health),
            hunger=fighter.hunger,
            posture=posture,
            posture_limit=posture,
        )
        state.update_wounded_status()
        return state

    @property
    def max_health(self) -> int:
        return self.fighter.max_health or self.fighter.health

    @property
    def is_defeated(self) -> bool:
        return self.hp <= 0

    @property
    def kagune_types(self) -> frozenset[KaguneType]:
        return self.fighter.owned_kagune_types

    @property
    def attack_power(self) -> float:
        kagune_power = self.fighter.total_kagune_strength
        if self.fighter.is_kakuja:
            kagune_power *= 1.35
        return self.fighter.strength + kagune_power

    @property
    def effective_dexterity(self) -> float:
        multiplier = 0.7 if self.wounded else 1.0
        return self.fighter.dexterity * multiplier

    @property
    def effective_speed(self) -> float:
        multiplier = 0.7 if self.wounded else 1.0
        if KaguneType.KOUKAKU in self.kagune_types:
            multiplier *= 0.85
        return self.fighter.speed * multiplier

    def update_wounded_status(self) -> None:
        if self.hp < self.max_health * 0.15:
            self.wounded = True


def validate_snapshot(fighter: FighterSnapshot) -> None:
    if fighter.strength < 0 or fighter.dexterity <= 0 or fighter.speed <= 0:
        raise InvalidBattleStatsError(
            f"Fighter {fighter.id} ({fighter.name}): strength must be >= 0 and "
            f"dexterity/speed must be > 0"
        )
    if fighter.regeneration < 0 or fighter.health <= 0:
        raise InvalidBattleStatsError(
            f"Fighter {fighter.id} ({fighter.name}): regeneration must be >= 0 "
            f"and health must be > 0"
        )
    if fighter.max_health is None or fighter.max_health <= 0:
        raise InvalidBattleStatsError(
            f"Fighter {fighter.id} ({fighter.name}): max_health must be > 0"
        )
    if not 0 <= fighter.hunger <= 100:
        raise InvalidBattleStatsError(
            f"Fighter {fighter.id} ({fighter.name}): hunger must be in [0, 100]"
        )
    if any(value < 0 for value in fighter.kagune_strength.values()):
        raise InvalidBattleStatsError(
            f"Fighter {fighter.id} ({fighter.name}): kagune_strength must be >= 0"
        )


__all__ = [
    "KAGUNE_TYPE_MULTIPLIERS",
    "KAGUNE_TYPE_PRIORITY_STAT",
    "resolve_kagune_multiplier",
    "FighterSnapshot",
    "EffectiveStats",
    "StatBreakdown",
    "compute_effective_stats",
    "compute_stat_breakdown",
    "CombatState",
    "validate_snapshot",
]
