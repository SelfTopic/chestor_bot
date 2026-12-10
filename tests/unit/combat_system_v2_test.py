import random
from collections import Counter
from datetime import datetime, timedelta
from statistics import median

import pytest

from src.bot.game_configs import BATTLE_CONFIG, COMBAT_CONFIG, MOB_CONFIG
from src.bot.services.battle_engine.core import (
    Battle,
    CombatAction,
    CombatState,
    FighterSnapshot,
    MobArchetype,
    action_hunger_cost,
    can_choose_action,
    choose_mob_action,
)
from src.bot.services.battle_engine.core.formulas import advantage, hp_damage
from src.bot.services.battle_engine.mob import MobService
from src.bot.services.battle_sessions import BattleSessionStore
from src.bot.types import KaguneType


def make_state(
    fighter_id: int = 1,
    *,
    strength: int = 100,
    dexterity: int = 100,
    speed: int = 100,
    regeneration: int = 100,
    health: int = 100,
    max_health: int = 100,
    hunger: int = 100,
    kagune_strength: dict[KaguneType, int] | None = None,
) -> CombatState:
    return CombatState.from_snapshot(
        FighterSnapshot(
            id=fighter_id,
            name=f"fighter-{fighter_id}",
            strength=strength,
            dexterity=dexterity,
            speed=speed,
            regeneration=regeneration,
            health=health,
            max_health=max_health,
            hunger=hunger,
            is_kakuja=False,
            kagune_strength=kagune_strength or {},
        )
    )


def test_advantage_is_clamped_to_half_and_double() -> None:
    assert advantage(1, 100) == 0.5
    assert advantage(100, 1) == 2.0


def test_damage_uses_posture_guard_and_hunger_frenzy() -> None:
    attacker = make_state()
    guarded = make_state(fighter_id=2)
    guarded.hunger = 15

    damage = hp_damage(
        attacker,
        guarded,
        action=CombatAction.QUICK_STRIKE,
    )

    assert damage == pytest.approx(
        COMBAT_CONFIG.hp_damage_share
        * guarded.max_health
        * 1.0
        * COMBAT_CONFIG.guarded_hp_multiplier
        * COMBAT_CONFIG.hunger_frenzy_damage_multiplier
    )


def test_action_costs_apply_kagune_modifiers_and_block_parry_in_frenzy() -> None:
    ukaku_bikaku = make_state(
        kagune_strength={
            KaguneType.UKAKU: 0,
            KaguneType.BIKAKU: 0,
        }
    )
    hungry = make_state(hunger=15)

    assert action_hunger_cost(ukaku_bikaku, CombatAction.QUICK_STRIKE) == 13
    assert action_hunger_cost(ukaku_bikaku, CombatAction.CRUSHING_BLOW) == 39
    assert can_choose_action(hungry, CombatAction.CONCENTRATE)
    assert not can_choose_action(hungry, CombatAction.PARRY)


def test_quick_strike_is_parried_and_reflects_posture_damage() -> None:
    battle = Battle(make_state(), make_state(fighter_id=2))

    result = battle.play_round(CombatAction.QUICK_STRIKE, CombatAction.PARRY)

    assert result.hp_damage_a == 0
    assert result.hp_damage_b == 0
    assert result.posture_damage_a == pytest.approx(45)


def test_quick_strike_interrupts_crushing_blow_and_adds_posture_damage() -> None:
    battle = Battle(make_state(), make_state(fighter_id=2))

    result = battle.play_round(
        CombatAction.QUICK_STRIKE, CombatAction.CRUSHING_BLOW
    )

    assert result.hp_damage_a == 0
    assert result.hp_damage_b > 0
    assert result.posture_damage_b == pytest.approx(
        COMBAT_CONFIG.posture_damage + COMBAT_CONFIG.quick_strike_bonus_posture
    )


def test_crushing_blow_breaks_parry_and_next_hit_recovers_posture() -> None:
    battle = Battle(make_state(strength=20), make_state(fighter_id=2))
    battle.play_round(CombatAction.CRUSHING_BLOW, CombatAction.PARRY)
    battle.play_round(CombatAction.CRUSHING_BLOW, CombatAction.PARRY)
    assert battle.fighter_b.broken

    result = battle.play_round(
        CombatAction.QUICK_STRIKE, CombatAction.CONCENTRATE
    )

    assert result.hp_damage_b == pytest.approx(
        COMBAT_CONFIG.hp_damage_share
        * 100
        * 0.5
        * COMBAT_CONFIG.broken_hp_multiplier
        * COMBAT_CONFIG.attack_multiplier_vs_concentrate
    )
    assert not battle.fighter_b.broken
    assert battle.fighter_b.posture == COMBAT_CONFIG.broken_posture


@pytest.mark.parametrize(
    ("action_a", "action_b", "target_is_a"),
    [
        (CombatAction.CRUSHING_BLOW, CombatAction.PARRY, False),
        (CombatAction.PARRY, CombatAction.CRUSHING_BLOW, True),
    ],
)
def test_crushing_counter_uses_broken_damage_multiplier(
    action_a: CombatAction,
    action_b: CombatAction,
    target_is_a: bool,
) -> None:
    battle = Battle(
        make_state(strength=20),
        make_state(fighter_id=2, strength=20),
    )
    target = battle.fighter_a if target_is_a else battle.fighter_b
    target.broken = True
    target.posture = 0

    result = battle.play_round(action_a, action_b)

    damage = result.hp_damage_a if target_is_a else result.hp_damage_b
    assert damage == pytest.approx(
        COMBAT_CONFIG.hp_damage_share
        * 100
        * 0.5
        * COMBAT_CONFIG.broken_hp_multiplier
    )
    assert not target.broken
    assert target.posture == COMBAT_CONFIG.broken_posture


def test_concentration_takes_extra_damage_from_an_attack(monkeypatch) -> None:
    monkeypatch.setattr(COMBAT_CONFIG, "regeneration_threshold", 100)
    battle = Battle(make_state(), make_state(fighter_id=2))

    result = battle.play_round(
        CombatAction.CONCENTRATE, CombatAction.QUICK_STRIKE
    )

    assert result.hp_damage_a == pytest.approx(
        COMBAT_CONFIG.hp_damage_share
        * 100
        * 1.0
        * COMBAT_CONFIG.guarded_hp_multiplier
        * COMBAT_CONFIG.attack_multiplier_vs_concentrate
    )
    assert battle.fighter_a.hunger == 100
    assert battle.fighter_a.posture == 65


def test_wounded_status_reduces_speed_and_dexterity_for_the_battle() -> None:
    wounded = make_state(health=14, max_health=100)

    assert wounded.wounded
    assert wounded.effective_speed == pytest.approx(70)
    assert wounded.effective_dexterity == pytest.approx(70)


def test_battle_draws_at_the_configured_round_limit() -> None:
    battle = Battle(
        make_state(strength=0, regeneration=0),
        make_state(fighter_id=2, strength=0, regeneration=0),
    )
    for _ in range(12):
        if battle.is_finished:
            break
        battle.play_round(
            CombatAction.CONCENTRATE, CombatAction.CONCENTRATE
        )

    assert battle.is_finished
    assert battle.winner is None
    assert battle.round_number == 12


def test_tactician_counters_a_repeated_player_action() -> None:
    action, stance = choose_mob_action(
        MobArchetype.TACTICIAN,
        3,
        [CombatAction.QUICK_STRIKE, CombatAction.QUICK_STRIKE],
        random.Random(1),
    )

    assert action is CombatAction.PARRY
    assert stance == 1.0


def test_hunter_telegraphs_opening_attack_and_loses_tempo() -> None:
    opening, stance = choose_mob_action(
        MobArchetype.UKAKU_HUNTER, 1, [], random.Random(1)
    )
    tempo_loss, _ = choose_mob_action(
        MobArchetype.UKAKU_HUNTER, 3, [], random.Random(1)
    )

    assert opening is CombatAction.QUICK_STRIKE
    assert stance == COMBAT_CONFIG.hunter_posture_multiplier
    assert tempo_loss is CombatAction.CONCENTRATE


def test_mob_archetype_stats_use_its_configured_factors(monkeypatch) -> None:
    monkeypatch.setattr(
        MOB_CONFIG,
        "archetype_weights",
        {archetype.value: int(archetype is MobArchetype.CCG_PUNISHER) for archetype in MobArchetype},
    )
    player = make_state().fighter

    mob = MobService().generate_mob(player, "CCG", random.Random(2))

    assert mob.archetype is MobArchetype.CCG_PUNISHER
    assert mob.posture == MOB_CONFIG.ccg_posture
    assert mob.fighter.name == "CCG"
    assert player.max_health is not None
    assert mob.fighter.health > player.max_health
    assert mob.fighter.hunger == 100


def test_mob_balance_targets_win_rate_and_round_count() -> None:
    counter_actions = {
        CombatAction.QUICK_STRIKE: CombatAction.PARRY,
        CombatAction.PARRY: CombatAction.CRUSHING_BLOW,
        CombatAction.CRUSHING_BLOW: CombatAction.QUICK_STRIKE,
        CombatAction.CONCENTRATE: CombatAction.QUICK_STRIKE,
    }
    player = make_state(regeneration=10).fighter
    outcomes: dict[str, Counter[str]] = {
        "random": Counter(),
        "counter": Counter(),
    }
    finished_rounds: dict[str, list[int]] = {
        "random": [],
        "counter": [],
    }
    trials = 1_000

    for policy in outcomes:
        for seed in range(trials):
            rng = random.Random(seed)
            mob = MobService().generate_mob(player, "mob", rng)
            battle = Battle(
                CombatState.from_snapshot(player),
                CombatState.from_snapshot(mob.fighter, posture=mob.posture),
                enemy_archetype=mob.archetype,
            )

            while not battle.is_finished and battle.round_number < BATTLE_CONFIG.max_rounds:
                mob_action, stance = choose_mob_action(
                    mob.archetype,
                    battle.round_number + 1,
                    battle.history_a,
                    rng,
                )
                if not can_choose_action(battle.fighter_b, mob_action):
                    mob_action = CombatAction.CONCENTRATE

                if policy == "counter":
                    player_action = counter_actions[mob_action]
                    if not can_choose_action(battle.fighter_a, player_action):
                        player_action = CombatAction.CONCENTRATE
                else:
                    available_actions = [
                        action
                        for action in CombatAction
                        if can_choose_action(battle.fighter_a, action)
                    ]
                    player_action = rng.choice(available_actions)

                battle.play_round(
                    player_action,
                    mob_action,
                    stance_multiplier_b=stance,
                )

            result = battle.winner or "draw"
            outcomes[policy][result] += 1
            if battle.winner is not None:
                finished_rounds[policy].append(battle.round_number)

    random_win_rate = outcomes["random"]["a"] / trials
    counter_win_rate = outcomes["counter"]["a"] / trials
    assert 0.25 <= random_win_rate <= 0.35
    assert 0.65 <= 1 - random_win_rate <= 0.75
    assert 0.85 <= counter_win_rate <= 0.90
    assert 4 <= median(finished_rounds["random"]) <= 6
    assert 4 <= median(finished_rounds["counter"]) <= 6


def test_battle_session_store_expires_only_overdue_sessions() -> None:
    now = datetime(2025, 1, 1)
    store = BattleSessionStore(turn_timeout=30)
    battle = Battle(make_state(), make_state(fighter_id=2))
    active = store.create(
        mode="mob",
        participant_ids=(1,),
        battle=battle,
        rng=random.Random(1),
        now=now,
    )

    assert store.expired_sessions(now + timedelta(seconds=29)) == ()
    assert store.expired_sessions(now + timedelta(seconds=30)) == (active,)
