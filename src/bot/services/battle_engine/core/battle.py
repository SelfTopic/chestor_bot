from __future__ import annotations

from dataclasses import dataclass, field

from ....game_configs import BATTLE_CONFIG, COMBAT_CONFIG
from ....types import KaguneType
from .actions import CombatAction
from .ai import MobArchetype
from .fighter import CombatState
from .formulas import advantage, hp_damage, posture_damage, round_healing
from .round import RoundResult
from .state import add_posture_damage, can_choose_action, spend_hunger, take_hp_damage


@dataclass
class Battle:
    fighter_a: CombatState
    fighter_b: CombatState
    enemy_archetype: MobArchetype | None = None
    enemy_intent: CombatAction | None = None
    history_a: list[CombatAction] = field(default_factory=list)
    history_b: list[CombatAction] = field(default_factory=list)
    rounds: list[RoundResult] = field(default_factory=list)
    winner: str | None = None
    finished: bool = False

    @property
    def round_number(self) -> int:
        return len(self.rounds)

    @property
    def is_finished(self) -> bool:
        return self.finished

    def play_round(
        self,
        action_a: CombatAction,
        action_b: CombatAction,
        *,
        stance_multiplier_a: float = 1.0,
        stance_multiplier_b: float = 1.0,
    ) -> RoundResult:
        if self.finished:
            raise RuntimeError("Battle is already finished")
        if not can_choose_action(self.fighter_a, action_a):
            raise ValueError(f"{action_a.value} is unavailable for fighter A")
        if not can_choose_action(self.fighter_b, action_b):
            raise ValueError(f"{action_b.value} is unavailable for fighter B")

        self.rounds.append(
            self._resolve_round(
                action_a,
                action_b,
                stance_multiplier_a=stance_multiplier_a,
                stance_multiplier_b=stance_multiplier_b,
            )
        )
        self.history_a.append(action_a)
        self.history_b.append(action_b)
        self._finish_if_needed()
        return self.rounds[-1]

    def _resolve_round(
        self,
        action_a: CombatAction,
        action_b: CombatAction,
        *,
        stance_multiplier_a: float,
        stance_multiplier_b: float,
    ) -> RoundResult:
        a, b = self.fighter_a, self.fighter_b
        was_broken_a, was_broken_b = a.broken, b.broken
        spend_hunger(a, action_a)
        spend_hunger(b, action_b)

        if action_a is CombatAction.CONCENTRATE:
            a.hunger = min(
                COMBAT_CONFIG.max_hunger,
                a.hunger + COMBAT_CONFIG.concentration_hunger,
            )
            a.posture = min(
                a.posture_limit, a.posture + COMBAT_CONFIG.concentration_posture
            )
        if action_b is CombatAction.CONCENTRATE:
            b.hunger = min(
                COMBAT_CONFIG.max_hunger,
                b.hunger + COMBAT_CONFIG.concentration_hunger,
            )
            b.posture = min(
                b.posture_limit, b.posture + COMBAT_CONFIG.concentration_posture
            )

        hp_a = hp_b = posture_a = posture_b = healed_a = healed_b = 0.0
        if action_a is CombatAction.QUICK_STRIKE and action_b is CombatAction.PARRY:
            posture_a += self._reflect_parry(b, a)
        elif action_b is CombatAction.QUICK_STRIKE and action_a is CombatAction.PARRY:
            posture_b += self._reflect_parry(a, b)

        if action_a is CombatAction.CRUSHING_BLOW and action_b is CombatAction.PARRY:
            posture_b += self._crushing_counter_posture(a, b)
            hp_b += hp_damage(
                a,
                b,
                action=action_a,
                guard_multiplier=(
                    COMBAT_CONFIG.broken_hp_multiplier if b.broken else 1.0
                ),
            )
        elif action_b is CombatAction.CRUSHING_BLOW and action_a is CombatAction.PARRY:
            posture_a += self._crushing_counter_posture(b, a)
            hp_a += hp_damage(
                b,
                a,
                action=action_b,
                guard_multiplier=(
                    COMBAT_CONFIG.broken_hp_multiplier if a.broken else 1.0
                ),
            )
        elif action_a is CombatAction.QUICK_STRIKE and action_b is CombatAction.CRUSHING_BLOW:
            posture_b += self._attack_posture(
                a,
                b,
                action_a,
                action_b,
                stance=stance_multiplier_a,
                bonus=COMBAT_CONFIG.quick_strike_bonus_posture,
            )
            hp_b += hp_damage(a, b, action=action_a)
        elif action_b is CombatAction.QUICK_STRIKE and action_a is CombatAction.CRUSHING_BLOW:
            posture_a += self._attack_posture(
                b,
                a,
                action_b,
                action_a,
                stance=stance_multiplier_b,
                bonus=COMBAT_CONFIG.quick_strike_bonus_posture,
            )
            hp_a += hp_damage(b, a, action=action_b)
        else:
            hp_b += self._attack(a, b, action_a, action_b)
            hp_a += self._attack(b, a, action_b, action_a)
            posture_b += self._attack_posture(
                a, b, action_a, action_b, stance=stance_multiplier_a
            )
            posture_a += self._attack_posture(
                b, a, action_b, action_a, stance=stance_multiplier_b
            )

        received_a = take_hp_damage(a, hp_a)
        received_b = take_hp_damage(b, hp_b)
        add_posture_damage(a, posture_a)
        add_posture_damage(b, posture_b)
        self._recover_from_break(a, was_broken_a, received_a)
        self._recover_from_break(b, was_broken_b, received_b)
        healed_a += self._regenerate(a, b)
        healed_b += self._regenerate(b, a)
        return RoundResult(
            number=self.round_number + 1,
            action_a=action_a,
            action_b=action_b,
            hp_damage_a=hp_a,
            hp_damage_b=hp_b,
            posture_damage_a=posture_a,
            posture_damage_b=posture_b,
            healed_a=healed_a,
            healed_b=healed_b,
            broken_a=a.broken,
            broken_b=b.broken,
        )

    @staticmethod
    def _recover_from_break(
        state: CombatState, was_broken: bool, received_damage: float
    ) -> None:
        if was_broken and received_damage > 0:
            state.broken = False
            state.posture = COMBAT_CONFIG.broken_posture

    def _attack(
        self,
        attacker: CombatState,
        target: CombatState,
        action: CombatAction,
        opposing_action: CombatAction,
    ) -> float:
        if action not in (CombatAction.QUICK_STRIKE, CombatAction.CRUSHING_BLOW):
            return 0.0
        if action is CombatAction.QUICK_STRIKE and opposing_action is CombatAction.PARRY:
            return 0.0
        if action is CombatAction.CRUSHING_BLOW and opposing_action is CombatAction.QUICK_STRIKE:
            return 0.0
        multiplier = (
            COMBAT_CONFIG.attack_multiplier_vs_concentrate
            if opposing_action is CombatAction.CONCENTRATE
            else 1.0
        )
        return hp_damage(
            attacker,
            target,
            action=action,
            action_multiplier=multiplier,
        )

    def _attack_posture(
        self,
        attacker: CombatState,
        target: CombatState,
        action: CombatAction,
        opposing_action: CombatAction,
        *,
        stance: float,
        bonus: float = 0,
    ) -> float:
        if action not in (CombatAction.QUICK_STRIKE, CombatAction.CRUSHING_BLOW):
            return 0.0
        if action is CombatAction.QUICK_STRIKE and opposing_action is CombatAction.PARRY:
            return 0.0
        if action is CombatAction.CRUSHING_BLOW and opposing_action is CombatAction.QUICK_STRIKE:
            return 0.0
        damage = posture_damage(
            attacker, target, action=action, stance_multiplier=stance
        ) + bonus
        return damage

    def _reflect_parry(self, defender: CombatState, attacker: CombatState) -> float:
        reflection = 45 * advantage(
            defender.effective_dexterity, attacker.effective_speed
        )
        if KaguneType.KOUKAKU in defender.kagune_types:
            reflection *= COMBAT_CONFIG.koukaku_parry_multiplier
        return reflection

    @staticmethod
    def _crushing_counter_posture(
        attacker: CombatState, target: CombatState
    ) -> float:
        damage = min(target.posture, COMBAT_CONFIG.crushing_parry_posture_damage)
        if KaguneType.RINKAKU in attacker.kagune_types:
            damage *= COMBAT_CONFIG.rinkaku_crushing_blow_multiplier
        if KaguneType.RINKAKU in target.kagune_types:
            damage *= COMBAT_CONFIG.rinkaku_posture_damage_multiplier
        return damage

    def _regenerate(self, healer: CombatState, enemy: CombatState) -> float:
        if (
            healer.hunger <= COMBAT_CONFIG.regeneration_threshold
            or healer.broken
            or healer.is_defeated
        ):
            return 0.0
        heal = round_healing(healer, enemy)
        healed = min(heal, healer.max_health - healer.hp)
        healer.hp += healed
        healer.hunger -= COMBAT_CONFIG.regeneration_hunger_cost
        return healed

    def _finish_if_needed(self) -> None:
        a, b = self.fighter_a, self.fighter_b
        if a.is_defeated or b.is_defeated:
            if a.is_defeated and b.is_defeated:
                self.winner = None
            else:
                self.winner = "b" if a.is_defeated else "a"
            self.finished = True
        elif self.round_number >= BATTLE_CONFIG.max_rounds:
            self.winner = None
            self.finished = True

__all__ = ["Battle"]
