from __future__ import annotations

from dataclasses import dataclass
from random import Random
from typing import TYPE_CHECKING, Awaitable, Callable, Protocol

from ...exceptions import (
    FighterHasPendingBattleError,
    FighterIsDeadError,
    FighterNotCombatReadyError,
)
from ...game_configs import BATTLE_CONFIG
from ...types import KaguneType
from .core import (
    Battle,
    CombatAction,
    CombatState,
    EffectiveStats,
    FighterSnapshot,
    compute_effective_stats,
    validate_snapshot,
)
from .core.ai import MobArchetype, choose_mob_action
from .mob import MobProfile, MobService

if TYPE_CHECKING:
    from src.database.models import Ghoul


class _KaguneLookup(Protocol):
    def owned_kagune_types(self, ghoul: Ghoul) -> list[KaguneType]: ...

    def get_kagune_strength(
        self, ghoul: Ghoul, kagune_type: KaguneType
    ) -> int | None: ...


@dataclass(frozen=True)
class MobIntent:
    action: CombatAction
    posture_multiplier: float


class BattleEngine:
    def __init__(self, mob_service: MobService) -> None:
        self._mob_service = mob_service

    async def validate_ghoul(
        self,
        ghoul: Ghoul,
        has_pending_confirmation: Callable[[Ghoul], Awaitable[bool]] | None = None,
    ) -> None:
        if ghoul.is_dead:
            raise FighterIsDeadError(ghoul.id)
        if ghoul.health < BATTLE_CONFIG.min_health_to_fight:
            raise FighterNotCombatReadyError(
                ghoul.id, ghoul.health, BATTLE_CONFIG.min_health_to_fight
            )
        if has_pending_confirmation is not None and await has_pending_confirmation(
            ghoul
        ):
            raise FighterHasPendingBattleError(ghoul.id)

    async def validate_duel(
        self,
        ghoul_a: Ghoul,
        ghoul_b: Ghoul,
        has_pending_confirmation: Callable[[Ghoul], Awaitable[bool]] | None = None,
    ) -> None:
        await self.validate_ghoul(ghoul_a, has_pending_confirmation)
        await self.validate_ghoul(ghoul_b, has_pending_confirmation)

    def snapshot_from_ghoul(
        self, ghoul: Ghoul, name: str, ghoul_service: _KaguneLookup
    ) -> FighterSnapshot:
        kagune_strength = {}
        for kagune_type in ghoul_service.owned_kagune_types(ghoul):
            strength = ghoul_service.get_kagune_strength(ghoul, kagune_type)
            assert strength is not None
            kagune_strength[kagune_type] = strength

        snapshot = FighterSnapshot(
            id=ghoul.id,
            name=name,
            strength=ghoul.strength,
            dexterity=ghoul.dexterity,
            regeneration=ghoul.regeneration,
            speed=ghoul.speed,
            health=ghoul.health,
            max_health=ghoul.max_health,
            hunger=ghoul.hunger,
            is_kakuja=ghoul.is_kakuja,
            kagune_strength=kagune_strength,
        )
        validate_snapshot(snapshot)
        return snapshot

    def create_battle(
        self,
        fighter_a: FighterSnapshot,
        fighter_b: FighterSnapshot,
        *,
        posture_a: float = 100,
        posture_b: float = 100,
        enemy_archetype: MobArchetype | None = None,
    ) -> Battle:
        validate_snapshot(fighter_a)
        validate_snapshot(fighter_b)
        battle = Battle(
            fighter_a=CombatState.from_snapshot(fighter_a, posture=posture_a),
            fighter_b=CombatState.from_snapshot(fighter_b, posture=posture_b),
            enemy_archetype=enemy_archetype,
        )
        return battle

    def create_mob_battle(
        self,
        player: FighterSnapshot,
        mob_name: str,
        rng: Random,
    ) -> tuple[Battle, MobProfile, MobIntent]:
        mob = self._mob_service.generate_mob(player, mob_name, rng)
        battle = self.create_battle(
            player,
            mob.fighter,
            posture_b=mob.posture,
            enemy_archetype=mob.archetype,
        )
        intent = self.mob_intent(battle, mob.archetype, rng)
        battle.enemy_intent = intent.action
        return battle, mob, intent

    @staticmethod
    def mob_intent(
        battle: Battle, archetype: MobArchetype, rng: Random
    ) -> MobIntent:
        action, stance = choose_mob_action(
            archetype,
            battle.round_number + 1,
            battle.history_a,
            rng,
        )
        return MobIntent(action=action, posture_multiplier=stance)

    @staticmethod
    def power_of(snapshot: FighterSnapshot) -> int:
        return (
            snapshot.strength
            + snapshot.dexterity
            + snapshot.speed
            + (snapshot.max_health or snapshot.health)
            + snapshot.regeneration
            + snapshot.total_kagune_strength
        )

    @staticmethod
    def display_stats(snapshot: FighterSnapshot) -> EffectiveStats:
        return compute_effective_stats(snapshot)

    @staticmethod
    def effective_power_of(stats: EffectiveStats) -> float:
        return (
            stats.strength
            + stats.dexterity
            + stats.speed
            + stats.health
            + stats.regeneration
            + stats.kagune_strength
        )

    @staticmethod
    def resolve_post_battle_health(max_health: int, final_hp: float) -> int:
        return max(1, min(max_health, round(final_hp)))


__all__ = ["BattleEngine", "MobIntent"]
