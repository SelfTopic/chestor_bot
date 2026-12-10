import random
from dataclasses import dataclass
from datetime import timedelta
from enum import Enum, auto
from typing import Literal

from src.bot.exceptions import (
    FighterHasPendingBattleError,
    FighterIsDeadError,
    FighterNotCombatReadyError,
)
from src.bot.game_configs import DUEL_CONFIG, MOB_CONFIG
from src.bot.services.battle_engine import BattleEngine
from src.bot.services.battle_engine.core import (
    Battle,
    CombatAction,
    CombatState,
    RoundResult,
    can_choose_action,
)
from src.bot.services.battle_engine.engine import MobIntent
from src.bot.services.battle_record import BattleRecordService
from src.bot.services.battle_sessions import BattleSession, BattleSessionStore
from src.bot.services.duel import DuelService
from src.bot.services.ghoul import GhoulService
from src.bot.services.level_up import LevelUpService
from src.bot.services.user import UserService
from src.bot.utils import utcnow_naive
from src.database.models import DuelSession, Ghoul, User

from ..repositories import FamilyRepository
from ..repositories.fight import FightRepository, Score
from ..repositories.user_names import UserNameRepository


@dataclass(frozen=True)
class Combatant:
    user: User
    ghoul: Ghoul
    name: str

    @property
    def telegram_id(self) -> int:
        return self.user.telegram_id


class DuelRefusal(Enum):
    SELF = auto()
    SPOUSES = auto()
    NOT_REGISTERED = auto()
    INITIATOR_NO_PRIVATE_CHAT = auto()
    TARGET_NO_PRIVATE_CHAT = auto()
    INITIATOR_NO_GHOUL = auto()
    TARGET_NO_GHOUL = auto()
    DEAD = auto()
    NOT_COMBAT_READY = auto()
    BUSY = auto()
    PAIR_LIMIT = auto()
    INITIATOR_DAY_LIMIT = auto()
    TARGET_DAY_LIMIT = auto()
    CLAIM_FAILED = auto()


class DuelRefused(Exception):
    def __init__(
        self, reason: DuelRefusal, *, health: int = 0, threshold: int = 0
    ) -> None:
        super().__init__(reason.name)
        self.reason = reason
        self.health = health
        self.threshold = threshold


@dataclass(frozen=True)
class OpenedDuel:
    session: DuelSession
    initiator_name: str
    target_name: str


@dataclass(frozen=True)
class DuelOutcome:
    action: str
    winner_name: str
    loser_name: str
    reward_balance: int | None
    reward_rc: int | None
    hunger_restored: int | None
    reward_level_progress: float | None
    winner_score: Score
    loser_score: Score


@dataclass(frozen=True)
class MobOutcome:
    winner: str | None
    reward_level_progress: float | None
    reward_rc: int | None
    reward_cheston: int | None
    score: Score


@dataclass(frozen=True)
class BattleFinished:
    mode: Literal["mob", "duel"]
    winner_telegram_id: int | None
    loser_telegram_id: int | None
    mob_outcome: MobOutcome | None = None
    duel_session: DuelSession | None = None


@dataclass(frozen=True)
class BattleUpdate:
    status: Literal[
        "waiting",
        "round",
        "finished",
        "stale",
        "not_participant",
        "already_chosen",
        "unavailable",
        "timed_out",
    ]
    session: BattleSession | None = None
    round_result: RoundResult | None = None
    finished: BattleFinished | None = None


class BattleService:
    def __init__(
        self,
        engine: BattleEngine,
        sessions: BattleSessionStore,
        fights: FightRepository,
        ghoul_service: GhoulService,
        user_service: UserService,
        level_up_service: LevelUpService,
        battle_record_service: BattleRecordService,
        duel_service: DuelService,
        families: FamilyRepository,
        names: UserNameRepository,
    ) -> None:
        self.engine = engine
        self.sessions = sessions
        self._fights = fights
        self._ghouls = ghoul_service
        self._users = user_service
        self._level_up = level_up_service
        self._records = battle_record_service
        self._duels = duel_service
        self._families = families
        self._names = names

    async def _combatants(self, duel: DuelSession) -> list[Combatant] | None:
        telegram_ids = (duel.initiator_telegram_id, duel.target_telegram_id)
        found = await self._fights.participants(*telegram_ids)
        nicknames = await self._names.nicknames(telegram_ids, duel.chat_id)
        combatants = []
        for telegram_id in telegram_ids:
            user, ghoul = found.get(telegram_id, (None, None))
            if user is None or ghoul is None:
                return None
            ghoul = await self._ghouls.materialize_passive_stats(ghoul)
            combatants.append(
                Combatant(user, ghoul, nicknames.get(telegram_id, user.full_name))
            )
        return combatants

    async def _save_health_and_hunger(
        self, telegram_id: int, state: CombatState
    ) -> None:
        now = utcnow_naive()
        ghoul = await self._ghouls.set_fields(
            telegram_id,
            health=self.engine.resolve_post_battle_health(state.max_health, state.hp),
            health_updated_at=now,
            hunger=state.hunger,
            hunger_updated_at=now,
        )
        await self._ghouls.sync_notification_schedule(ghoul, now=now)

    async def score(self, telegram_id: int, battle_type: str) -> Score:
        return (await self._fights.scores([telegram_id], battle_type))[telegram_id]

    async def _abort_duel(self, duel: DuelSession, expected_stage: str) -> None:
        await self._records.release(
            duel.initiator_telegram_id, duel.target_telegram_id
        )
        await self._duels.atomic_update(duel.id, expected_stage, stage="done")

    async def open_duel(
        self, initiator_id: int, target_id: int, *, chat_id: int, private: bool
    ) -> OpenedDuel:
        if target_id == initiator_id:
            raise DuelRefused(DuelRefusal.SELF)
        if await self._families.same_family(initiator_id, target_id):
            raise DuelRefused(DuelRefusal.SPOUSES)

        found = await self._fights.participants(initiator_id, target_id)
        if initiator_id not in found or target_id not in found:
            raise DuelRefused(DuelRefusal.NOT_REGISTERED)
        initiator_user, initiator_ghoul = found[initiator_id]
        target_user, target_ghoul = found[target_id]

        if not initiator_user.has_private_chat:
            raise DuelRefused(DuelRefusal.INITIATOR_NO_PRIVATE_CHAT)
        if not target_user.has_private_chat:
            raise DuelRefused(DuelRefusal.TARGET_NO_PRIVATE_CHAT)

        if initiator_ghoul is not None:
            initiator_ghoul = await self._ghouls.materialize_passive_stats(
                initiator_ghoul
            )
        if target_ghoul is not None:
            target_ghoul = await self._ghouls.materialize_passive_stats(target_ghoul)
        if initiator_ghoul is None:
            raise DuelRefused(DuelRefusal.INITIATOR_NO_GHOUL)
        if target_ghoul is None:
            raise DuelRefused(DuelRefusal.TARGET_NO_GHOUL)

        try:
            await self.engine.validate_duel(
                initiator_ghoul,
                target_ghoul,
                has_pending_confirmation=lambda ghoul: self._records.is_busy(
                    ghoul.telegram_id
                ),
            )
        except FighterIsDeadError:
            raise DuelRefused(DuelRefusal.DEAD) from None
        except FighterNotCombatReadyError as exc:
            raise DuelRefused(
                DuelRefusal.NOT_COMBAT_READY,
                health=exc.health,
                threshold=exc.threshold,
            ) from None
        except FighterHasPendingBattleError:
            raise DuelRefused(DuelRefusal.BUSY) from None

        recent = await self._fights.recent_battles(
            initiator_id, target_id, since=utcnow_naive() - timedelta(days=1)
        )
        if recent.pair >= DUEL_CONFIG.max_battles_per_day_pair:
            raise DuelRefused(DuelRefusal.PAIR_LIMIT)
        if recent.initiator >= DUEL_CONFIG.max_battles_per_day_total:
            raise DuelRefused(DuelRefusal.INITIATOR_DAY_LIMIT)
        if recent.target >= DUEL_CONFIG.max_battles_per_day_total:
            raise DuelRefused(DuelRefusal.TARGET_DAY_LIMIT)

        if not await self._records.try_claim_duel(initiator_id, target_id):
            raise DuelRefused(DuelRefusal.CLAIM_FAILED)

        session = await self._duels.create(
            chat_id=chat_id,
            initiator_telegram_id=initiator_id,
            target_telegram_id=target_id,
            is_private_origin=private,
        )
        nicknames = await self._names.nicknames((initiator_id, target_id), chat_id)
        return OpenedDuel(
            session,
            nicknames.get(initiator_id, initiator_user.full_name),
            nicknames.get(target_id, target_user.full_name),
        )

    async def start_duel(self, duel: DuelSession) -> BattleSession | None:
        combatants = await self._combatants(duel)
        if combatants is None:
            await self._abort_duel(duel, "running")
            return None

        first, second = combatants
        snapshot_a = self.engine.snapshot_from_ghoul(
            first.ghoul, first.name, self._ghouls
        )
        snapshot_b = self.engine.snapshot_from_ghoul(
            second.ghoul, second.name, self._ghouls
        )
        battle = self.engine.create_battle(snapshot_a, snapshot_b)
        return self.sessions.create(
            mode="duel",
            participant_ids=(first.telegram_id, second.telegram_id),
            battle=battle,
            rng=random.Random(),
            duel_id=duel.id,
            chat_id=duel.chat_id,
            is_private_origin=duel.is_private_origin,
        )

    async def cancel_duel_start(self, session: BattleSession) -> None:
        self.sessions.remove(session.id)
        if session.duel_id is None:
            return
        await self._records.release(*session.participant_ids)
        await self._duels.atomic_update(
            session.duel_id, "running", stage="done"
        )

    async def cancel_mob_start(self, session: BattleSession) -> None:
        self.sessions.remove(session.id)
        await self._records.release(*session.participant_ids)

    async def start_mob_fight(
        self,
        user: User,
        ghoul: Ghoul,
        *,
        name: str,
        mob_name: str,
        chat_id: int,
        is_forced: bool,
        reward_log: str,
        continuation: str | None = None,
    ) -> BattleSession:
        ghoul = await self._ghouls.materialize_passive_stats(ghoul)
        player = self.engine.snapshot_from_ghoul(ghoul, name, self._ghouls)
        rng = random.Random()
        battle, _, intent = self.engine.create_mob_battle(player, mob_name, rng)
        return self.sessions.create(
            mode="mob",
            participant_ids=(user.telegram_id,),
            battle=battle,
            rng=rng,
            chat_id=chat_id,
            mob_intent=intent,
            continuation=continuation,
            is_forced=is_forced,
            reward_log=reward_log,
        )

    async def submit_action(
        self, session_id: str, telegram_id: int, action: CombatAction
    ) -> BattleUpdate:
        session = self.sessions.get(session_id)
        if session is None:
            return BattleUpdate(status="stale")

        async with session.lock:
            if session.battle.is_finished:
                return BattleUpdate(status="stale", session=session)
            if telegram_id not in session.participant_ids:
                return BattleUpdate(status="not_participant", session=session)
            if session.turn_deadline <= utcnow_naive():
                return await self._resolve_timeout(session, status="timed_out")
            if telegram_id in session.submitted_actions:
                return BattleUpdate(status="already_chosen", session=session)

            state = self._fighter_state(session.battle, session, telegram_id)
            if not can_choose_action(state, action):
                return BattleUpdate(status="unavailable", session=session)
            session.submitted_actions[telegram_id] = action
            if session.mode == "duel" and len(session.submitted_actions) < 2:
                return BattleUpdate(status="waiting", session=session)
            return await self._resolve_round(session)

    async def resolve_expired_turn(self, session: BattleSession) -> BattleUpdate:
        async with session.lock:
            if session.battle.is_finished:
                return BattleUpdate(status="stale", session=session)
            if session.turn_deadline > utcnow_naive():
                return BattleUpdate(status="waiting", session=session)
            return await self._resolve_timeout(session, status="timed_out")

    async def _resolve_timeout(
        self, session: BattleSession, *, status: Literal["timed_out"]
    ) -> BattleUpdate:
        for telegram_id in session.participant_ids:
            session.submitted_actions.setdefault(
                telegram_id, CombatAction.CONCENTRATE
            )
        return await self._resolve_round(session, status=status)

    @staticmethod
    def _fighter_state(
        battle: Battle, session: BattleSession, telegram_id: int
    ) -> CombatState:
        return (
            battle.fighter_a
            if telegram_id == session.participant_ids[0]
            else battle.fighter_b
        )

    async def _resolve_round(
        self,
        session: BattleSession,
        *,
        status: Literal["round", "timed_out"] = "round",
    ) -> BattleUpdate:
        battle = session.battle
        action_a = session.submitted_actions[session.participant_ids[0]]

        if session.mode == "mob":
            intent = session.mob_intent
            if intent is None:
                raise RuntimeError("Mob battle has no announced intent")
            action_b = intent.action
            if not can_choose_action(battle.fighter_b, action_b):
                action_b = CombatAction.CONCENTRATE
                intent = MobIntent(action=action_b, posture_multiplier=1.0)
            result = battle.play_round(
                action_a,
                action_b,
                stance_multiplier_b=intent.posture_multiplier,
            )
        else:
            action_b = session.submitted_actions[session.participant_ids[1]]
            result = battle.play_round(action_a, action_b)

        session.submitted_actions.clear()
        session.turn_deadline = utcnow_naive() + timedelta(
            seconds=self.sessions.turn_timeout_seconds
        )
        finished = await self._finish_if_needed(session) if battle.is_finished else None
        if finished is None and session.mode == "mob":
            archetype = battle.enemy_archetype
            if archetype is None:
                raise RuntimeError("Mob battle has no archetype")
            intent = self.engine.mob_intent(battle, archetype, session.rng)
            if not can_choose_action(battle.fighter_b, intent.action):
                intent = MobIntent(CombatAction.CONCENTRATE, 1.0)
            session.mob_intent = intent
            battle.enemy_intent = intent.action

        return BattleUpdate(
            status="finished" if finished is not None else status,
            session=session,
            round_result=result,
            finished=finished,
        )

    async def _finish_if_needed(
        self, session: BattleSession
    ) -> BattleFinished:
        if session.finalized:
            raise RuntimeError("Battle session was already finalized")
        session.finalized = True
        battle = session.battle
        winner_id = (
            session.participant_ids[0]
            if battle.winner == "a"
            else session.participant_ids[1]
            if battle.winner == "b" and session.mode == "duel"
            else None
        )
        loser_id = (
            session.participant_ids[1]
            if battle.winner == "a" and session.mode == "duel"
            else session.participant_ids[0]
            if battle.winner == "b"
            else None
        )

        await self._save_health_and_hunger(
            session.participant_ids[0], battle.fighter_a
        )
        if session.mode == "duel":
            await self._save_health_and_hunger(
                session.participant_ids[1], battle.fighter_b
            )
            duel_update = await self._finish_duel(session, winner_id, loser_id)
            self.sessions.remove(session.id)
            return BattleFinished(
                mode="duel",
                winner_telegram_id=winner_id,
                loser_telegram_id=loser_id,
                duel_session=duel_update,
            )

        outcome = await self._finish_mob(session)
        self.sessions.remove(session.id)
        return BattleFinished(
            mode="mob",
            winner_telegram_id=winner_id,
            loser_telegram_id=None,
            mob_outcome=outcome,
        )

    async def _finish_duel(
        self,
        session: BattleSession,
        winner_id: int | None,
        loser_id: int | None,
    ) -> DuelSession | None:
        assert session.duel_id is not None
        duel = await self._duels.get(session.duel_id)
        if duel is None:
            await self._records.release(*session.participant_ids)
            return None

        naturally_finished = winner_id is not None
        if winner_id is None or loser_id is None:
            await self._records.record_duel(
                duel.initiator_telegram_id,
                duel.target_telegram_id,
                winner=None,
                ended_naturally=naturally_finished,
                is_forced=False,
            )
            await self._records.release(*session.participant_ids)
            await self._duels.atomic_update(duel.id, "running", stage="done")
            return None

        combatants = await self._combatants(duel)
        if combatants is None:
            await self._abort_duel(duel, "running")
            return None
        winner = next(
            item for item in combatants if item.telegram_id == winner_id
        )
        loser = next(item for item in combatants if item.telegram_id == loser_id)
        winner_power = self._ghouls.calculate_power(winner.ghoul)
        loser_power = self._ghouls.calculate_power(loser.ghoul)
        progress = loser_power / winner_power if winner_power > 0 else 0.0
        await self._level_up.add_progress(winner_id, progress, source="duel")
        return await self._duels.atomic_update(
            duel.id,
            "running",
            stage="awaiting_winner_choice",
            winner_telegram_id=winner_id,
            loser_telegram_id=loser_id,
            outcome_message_id=session.prompt_message_ids.get(winner_id),
            reward_level_progress=progress,
            ended_naturally=True,
        )

    async def _finish_mob(self, session: BattleSession) -> MobOutcome:
        result = session.battle
        player_id = session.participant_ids[0]
        winner = result.winner
        reward_level_progress = reward_rc = reward_cheston = None
        if winner == "a":
            mob_power = self.engine.power_of(result.fighter_b.fighter)
            player_power = self.engine.power_of(result.fighter_a.fighter)
            reward_level_progress = (
                mob_power / player_power / MOB_CONFIG.level_progress_divisor
                if player_power > 0
                else 0.0
            )
            await self._level_up.add_progress(
                player_id, reward_level_progress, source="mob"
            )
            if random.random() < MOB_CONFIG.rc_drop_chance:
                reward_rc = random.randint(
                    MOB_CONFIG.rc_drop_min, MOB_CONFIG.rc_drop_max
                )
                await self._ghouls.increment_fields(player_id, rc_money=reward_rc)
            ghoul = await self._ghouls.get(find_by=player_id)
            if ghoul is None:
                raise RuntimeError(f"Ghoul {player_id} disappeared during battle")
            reward_cheston = MOB_CONFIG.cheston_reward_for_mob_win(ghoul.level)
            await self._users.plus_balance(
                player_id,
                change_balance=reward_cheston,
                log=session.reward_log or "mob fight reward",
            )

        await self._records.record_mob_fight(
            telegram_id=player_id,
            mob_name=result.fighter_b.fighter.name,
            winner=winner,
            ended_naturally=winner is not None,
            is_forced=session.is_forced,
            reward_level_progress=reward_level_progress,
            reward_rc=reward_rc,
            reward_balance=reward_cheston,
        )
        await self._records.release(player_id)
        score = await self.score(player_id, "mob")
        return MobOutcome(
            winner=winner,
            reward_level_progress=reward_level_progress,
            reward_rc=reward_rc,
            reward_cheston=reward_cheston,
            score=score,
        )

    async def resolve_duel_outcome(
        self, duel: DuelSession, action: str
    ) -> DuelOutcome:
        assert duel.winner_telegram_id is not None
        assert duel.loser_telegram_id is not None
        winner_id, loser_id = duel.winner_telegram_id, duel.loser_telegram_id

        found = await self._fights.participants(winner_id, loser_id)
        winner_user, _ = found.get(winner_id, (None, None))
        loser_user, loser_ghoul = found.get(loser_id, (None, None))

        reward_balance = reward_rc = hunger_restored = None
        if action == "outcome_rob":
            reward_balance = await self._rob(winner_id, loser_id, loser_user)
        elif action == "outcome_eat":
            reward_rc, hunger_restored = await self._eat(
                winner_id, loser_id, loser_ghoul
            )

        await self._records.record_duel(
            duel.initiator_telegram_id,
            duel.target_telegram_id,
            winner="a" if winner_id == duel.initiator_telegram_id else "b",
            ended_naturally=(
                duel.ended_naturally if duel.ended_naturally is not None else True
            ),
            is_forced=False,
            winner_choice=action.removeprefix("outcome_"),
            reward_level_progress=duel.reward_level_progress,
            reward_rc=reward_rc,
            reward_balance=reward_balance,
        )
        await self._records.release(winner_id, loser_id)

        scores = await self._fights.scores([winner_id, loser_id], "duel")
        nicknames = await self._names.nicknames((winner_id, loser_id), duel.chat_id)
        return DuelOutcome(
            action=action,
            winner_name=nicknames.get(
                winner_id, winner_user.full_name if winner_user else str(winner_id)
            ),
            loser_name=nicknames.get(
                loser_id, loser_user.full_name if loser_user else str(loser_id)
            ),
            reward_balance=reward_balance,
            reward_rc=reward_rc,
            hunger_restored=hunger_restored,
            reward_level_progress=duel.reward_level_progress,
            winner_score=scores[winner_id],
            loser_score=scores[loser_id],
        )

    async def _rob(
        self, winner_id: int, loser_id: int, loser: User | None
    ) -> int | None:
        if loser is None:
            return None
        balance = await self._users.balance(loser_id)
        if balance <= 0:
            return None
        percent = random.uniform(
            DUEL_CONFIG.rob_percent_min, DUEL_CONFIG.rob_percent_max
        )
        amount = round(balance * percent / 100.0)
        if amount <= 0:
            return None
        await self._users.minus_balance(
            loser_id, amount, log=f"duel robbery by {winner_id}"
        )
        await self._users.plus_balance(
            winner_id, amount, log=f"duel robbery from {loser_id}"
        )
        return amount

    async def _eat(
        self, winner_id: int, loser_id: int, loser: Ghoul | None
    ) -> tuple[int | None, int | None]:
        reward_rc = None
        if loser is not None:
            loser = await self._ghouls.materialize_passive_stats(loser)
            rc = round(
                self._ghouls.calculate_power(loser)
                * random.uniform(
                    DUEL_CONFIG.eat_rc_multiplier_min,
                    DUEL_CONFIG.eat_rc_multiplier_max,
                )
            )
            if rc > 0:
                await self._ghouls.increment_fields(winner_id, rc_money=rc)
                reward_rc = rc
        await self._ghouls.apply_death(
            loser_id, cause="eaten", killer_telegram_id=winner_id
        )
        await self._ghouls.increment_fields(winner_id, eat_ghouls=1)
        _, hunger_restored = await self._ghouls.restore_hunger_from_eating(winner_id)
        return reward_rc, hunger_restored


__all__ = [
    "BattleService",
    "BattleUpdate",
    "BattleFinished",
    "MobOutcome",
    "DuelRefusal",
    "DuelRefused",
    "DuelOutcome",
    "OpenedDuel",
]
