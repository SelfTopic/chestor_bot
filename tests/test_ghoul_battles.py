import json
from random import Random

from src.bot.dialogs import Dialogs
from src.bot.game_configs import EAT_HUMAN_CONFIG, MOB_CONFIG
from src.bot.repositories import ActiveBattleRepository, BattleRepository
from src.bot.services.battle_engine.core import (
    CombatAction,
    FighterSnapshot,
    MobArchetype,
)
from src.bot.services.battle_engine.mob import MobProfile
from src.bot.services.battle_record import BattleRecordService
from src.bot.tasks import DuelExpiry
from src.bot.utils import utcnow_naive

from .conftest import (
    callback_update,
    matches_phrase,
    message_update,
    only_text,
)
from .test_common_routers import seed
from .test_ghoul_routers import (
    UID,
    balance_of,
    get_ghoul,
    seed_cooldown_type,
    seed_ghoul,
)


class FixedMobService:
    def generate_mob(
        self, player: FighterSnapshot, name: str, rng: Random | None = None
    ) -> MobProfile:
        return MobProfile(
            fighter=FighterSnapshot(
                id=-1,
                name=name,
                strength=0,
                dexterity=100,
                speed=100,
                regeneration=0,
                health=1,
                max_health=1,
                hunger=100,
                is_kakuja=False,
            ),
            archetype=MobArchetype.CCG_PUNISHER,
            posture=120,
        )


def action_data(body: dict, action: str) -> str:
    markup = body["reply_markup"]
    if isinstance(markup, str):
        markup = json.loads(markup)
    for row in markup["inline_keyboard"]:
        for button in row:
            data = button["callback_data"]
            if data.split(":")[2] == action:
                return data
    raise AssertionError(f"no {action} action in {markup}")


async def seed_player(session_factory, **ghoul) -> None:
    await seed(session_factory, UID, "Вася")
    await seed_ghoul(
        session_factory,
        UID,
        strength=500,
        dexterity=100,
        speed=100,
        regeneration=1,
        health=500,
        max_health=500,
        hunger=100,
        **ghoul,
    )
    await seed_cooldown_type(session_factory, "MOB_FIGHT", duration=600)
    await seed_cooldown_type(session_factory, "EAT_HUMAN", duration=54000)


async def battle_counts(session_factory, telegram_id: int) -> tuple[int, int, int]:
    async with session_factory() as session:
        service = BattleRecordService(
            ActiveBattleRepository(session),
            BattleRepository(session),
        )
        return (
            await service.count_total_battles_vs_mobs(telegram_id),
            await service.count_wins_vs_mobs(telegram_id),
            await service.count_losses_vs_mobs(telegram_id),
        )

async def is_busy(session_factory, telegram_id: int) -> bool:
    async with session_factory() as session:
        return await ActiveBattleRepository(session).get(telegram_id) is not None


async def run_mob_win(feed, prompt: dict, telegram_id: int = UID):
    data = action_data(prompt, "crushing_blow")
    return await feed(callback_update(data, uid=telegram_id))


async def test_mob_fight_starts_with_four_actions_and_locks_player(
    feed, dispatcher, session_factory, monkeypatch
):
    await seed_player(session_factory)
    dispatcher.mob_service = FixedMobService()
    monkeypatch.setattr(
        MOB_CONFIG,
        "archetype_weights",
        {
            archetype.value: int(archetype is MobArchetype.CCG_PUNISHER)
            for archetype in MobArchetype
        },
    )

    telegram = await feed(message_update("бить моба", uid=UID))

    (prompt,) = telegram.bodies("sendMessage")
    assert only_text(Dialogs.fight.choose_action()) in prompt["text"]
    for action in ("quick_strike", "parry", "crushing_blow", "concentrate"):
        assert action_data(prompt, action).startswith("fight:")
    markup = prompt["reply_markup"]
    if isinstance(markup, str):
        markup = json.loads(markup)
    rows = markup["inline_keyboard"]
    labels = [row[0]["text"] for row in rows]
    assert len(rows) == 4
    assert all(len(row) == 1 for row in rows)
    assert all("🍖" in label for label in labels)
    assert all(
        icon not in label
        for label in labels
        for icon in ("⚡", "🛡", "💥", "🧘")
    )
    assert await is_busy(session_factory, UID)
    assert await battle_counts(session_factory, UID) == (0, 0, 0)


async def test_mob_fight_resolves_rounds_and_pays_only_after_win(
    feed, dispatcher, session_factory, monkeypatch
):
    await seed_player(session_factory)
    dispatcher.mob_service = FixedMobService()
    monkeypatch.setattr(
        MOB_CONFIG,
        "archetype_weights",
        {
            archetype.value: int(archetype is MobArchetype.CCG_PUNISHER)
            for archetype in MobArchetype
        },
    )
    monkeypatch.setattr("src.bot.game_configs.COMBAT_CONFIG.mob_parry_chance", 1.0)
    monkeypatch.setattr(MOB_CONFIG, "rc_drop_chance", 0.0)

    started = await feed(message_update("бить моба", uid=UID))
    (prompt,) = started.bodies("sendMessage")
    (edited,) = (await run_mob_win(feed, prompt)).bodies("editMessageText")

    assert matches_phrase(edited["text"], "mob.summary")
    assert await battle_counts(session_factory, UID) == (1, 1, 0)
    assert not await is_busy(session_factory, UID)
    assert await balance_of(session_factory, UID) > 0
    ghoul = await get_ghoul(session_factory, UID)
    assert ghoul is not None and ghoul.level_progress > 0


async def test_turn_timeout_uses_concentration(feed, dispatcher, session_factory):
    await seed_player(session_factory)
    dispatcher.mob_service = FixedMobService()
    telegram = await feed(message_update("бить моба", uid=UID))
    (prompt,) = telegram.bodies("sendMessage")
    session_id = action_data(prompt, "concentrate").split(":")[1]
    session = dispatcher.battle_sessions.get(session_id)
    assert session is not None
    session.turn_deadline = utcnow_naive()

    await dispatcher.run_task(DuelExpiry)

    assert session.battle.round_number == 1
    assert session.battle.history_a == [CombatAction.CONCENTRATE]


async def test_ambush_continues_to_eating_after_winning(
    feed, dispatcher, session_factory, monkeypatch
):
    await seed_player(session_factory)
    dispatcher.mob_service = FixedMobService()
    monkeypatch.setattr(EAT_HUMAN_CONFIG, "ambush_chance_percent", 100)
    monkeypatch.setattr(
        MOB_CONFIG,
        "archetype_weights",
        {
            archetype.value: int(archetype is MobArchetype.CCG_PUNISHER)
            for archetype in MobArchetype
        },
    )
    monkeypatch.setattr("src.bot.game_configs.COMBAT_CONFIG.mob_parry_chance", 1.0)
    monkeypatch.setattr(MOB_CONFIG, "rc_drop_chance", 0.0)

    started = await feed(message_update("сожрать человека", uid=UID))
    messages = started.bodies("sendMessage")
    assert any(
        matches_phrase(body["text"], "eat_human.ambush.started")
        for body in messages
    )
    prompt = next(
        body
        for body in messages
        if "reply_markup" in body
    )
    result = await run_mob_win(feed, prompt)

    assert any(
        matches_phrase(body["text"], "eat_human.done")
        for body in result.bodies("sendMessage")
    )
    ghoul = await get_ghoul(session_factory, UID)
    assert ghoul is not None and ghoul.eat_humans == 1
    assert await battle_counts(session_factory, UID) == (1, 1, 0)
    assert not await is_busy(session_factory, UID)
