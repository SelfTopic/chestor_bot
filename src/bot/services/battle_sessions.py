from __future__ import annotations

import asyncio
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from random import Random
from typing import Literal
from uuid import uuid4

from .battle_engine.core import Battle, CombatAction, RoundResult
from .battle_engine.engine import MobIntent
from ..utils import utcnow_naive

BattleMode = Literal["mob", "duel"]


@dataclass
class BattleSession:
    id: str
    mode: BattleMode
    participant_ids: tuple[int, ...]
    battle: Battle
    rng: Random
    turn_deadline: datetime
    duel_id: int | None = None
    chat_id: int | None = None
    is_private_origin: bool = False
    prompt_message_ids: dict[int, int] = field(default_factory=dict)
    prompt_chat_ids: dict[int, int] = field(default_factory=dict)
    public_message_id: int | None = None
    submitted_actions: dict[int, CombatAction] = field(default_factory=dict)
    mob_intent: MobIntent | None = None
    continuation: str | None = None
    is_forced: bool = False
    reward_log: str | None = None
    lock: asyncio.Lock = field(default_factory=asyncio.Lock)
    finalized: bool = False


@dataclass(frozen=True)
class ActionSubmission:
    status: str
    session: BattleSession | None
    round_result: RoundResult | None = None


class BattleSessionStore:
    def __init__(self, turn_timeout: int = 30) -> None:
        self._turn_timeout = timedelta(seconds=turn_timeout)
        self._sessions: dict[str, BattleSession] = {}

    @property
    def turn_timeout_seconds(self) -> int:
        return int(self._turn_timeout.total_seconds())

    def create(
        self,
        *,
        mode: BattleMode,
        participant_ids: tuple[int, ...],
        battle: Battle,
        rng: Random,
        duel_id: int | None = None,
        chat_id: int | None = None,
        is_private_origin: bool = False,
        mob_intent: MobIntent | None = None,
        continuation: str | None = None,
        is_forced: bool = False,
        reward_log: str | None = None,
        now: datetime | None = None,
    ) -> BattleSession:
        session = BattleSession(
            id=uuid4().hex,
            mode=mode,
            participant_ids=participant_ids,
            battle=battle,
            rng=rng,
            turn_deadline=(now or utcnow_naive()) + self._turn_timeout,
            duel_id=duel_id,
            chat_id=chat_id,
            is_private_origin=is_private_origin,
            mob_intent=mob_intent,
            continuation=continuation,
            is_forced=is_forced,
            reward_log=reward_log,
        )
        self._sessions[session.id] = session
        return session

    def get(self, session_id: str) -> BattleSession | None:
        return self._sessions.get(session_id)

    def active_sessions(self) -> tuple[BattleSession, ...]:
        return tuple(self._sessions.values())

    def expired_sessions(self, now: datetime | None = None) -> tuple[BattleSession, ...]:
        current_time = now or utcnow_naive()
        return tuple(
            session
            for session in self._sessions.values()
            if session.turn_deadline <= current_time
        )

    def remove(self, session_id: str) -> None:
        self._sessions.pop(session_id, None)

    def next_deadline(self) -> datetime | None:
        return min(
            (session.turn_deadline for session in self._sessions.values()),
            default=None,
        )


__all__ = [
    "BattleMode",
    "BattleSession",
    "BattleSessionStore",
    "ActionSubmission",
]
