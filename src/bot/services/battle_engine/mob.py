from __future__ import annotations

import random
from dataclasses import dataclass
from random import Random

from ...game_configs import MOB_CONFIG
from .core import FighterSnapshot
from .core.ai import MobArchetype


@dataclass(frozen=True)
class MobProfile:
    fighter: FighterSnapshot
    archetype: MobArchetype
    posture: int


class MobService:
    def generate_mob(
        self,
        player: FighterSnapshot,
        name: str,
        rng: Random | None = None,
    ) -> MobProfile:
        rng = rng or random.Random()
        archetypes = tuple(MobArchetype)
        archetype = rng.choices(
            archetypes,
            weights=[
                MOB_CONFIG.archetype_weights[archetype.value]
                for archetype in archetypes
            ],
            k=1,
        )[0]
        superiority = rng.uniform(
            MOB_CONFIG.superiority_min, MOB_CONFIG.superiority_max
        )
        health_factor, strength_factor, dexterity_factor, speed_factor = (
            MOB_CONFIG.archetype_stat_factors[archetype.value]
        )
        max_health = player.max_health or player.health

        fighter = FighterSnapshot(
            id=-1,
            name=name,
            strength=max(
                0,
                round(
                    player.strength
                    * strength_factor
                    * superiority
                    * MOB_CONFIG.attack_power_multiplier
                ),
            ),
            dexterity=max(
                1, round(player.dexterity * dexterity_factor * superiority)
            ),
            regeneration=max(0, round(player.regeneration * superiority)),
            speed=max(1, round(player.speed * speed_factor * superiority)),
            health=max(1, round(max_health * health_factor * superiority)),
            max_health=max(1, round(max_health * health_factor * superiority)),
            hunger=100,
            is_kakuja=False,
            kagune_strength={},
        )
        return MobProfile(
            fighter=fighter,
            archetype=archetype,
            posture=(
                MOB_CONFIG.ccg_posture
                if archetype is MobArchetype.CCG_PUNISHER
                else 100
            ),
        )


__all__ = [
    "MobService",
    "MobProfile",
    "MobArchetype",
]
