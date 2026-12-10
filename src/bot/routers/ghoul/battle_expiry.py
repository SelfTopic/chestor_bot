import logging
from datetime import timedelta

from selfrot import Bot

from src.bot.session_services import SessionServices
from src.bot.services.battle_sessions import BattleSessionStore
from src.bot.utils import utcnow_naive

from .battle_completion import complete_battle_continuation
from .battle_messaging import update_battle_messages

logger = logging.getLogger(__name__)


async def expire_overdue_battles(
    services: SessionServices, sessions: BattleSessionStore, bot: Bot
) -> None:
    for session in sessions.expired_sessions():
        try:
            update = await services.battle_service.resolve_expired_turn(session)
            if update.status in ("waiting", "stale"):
                continue
            await update_battle_messages(bot, services, update)
            if update.finished is not None:
                await complete_battle_continuation(bot, services, update)
            await services.session.commit()
        except Exception:
            logger.exception("battle %s: turn expiry failed", session.id)
            await services.session.rollback()
            session.turn_deadline = utcnow_naive() + timedelta(
                seconds=sessions.turn_timeout_seconds
            )
            await services.session.commit()
    active_mob_participants = {
        session.participant_ids[0]
        for session in sessions.active_sessions()
        if session.mode == "mob"
    }
    await services.battle_record_service.release_orphaned_mob_claims(
        active_mob_participants,
        utcnow_naive() - timedelta(seconds=sessions.turn_timeout_seconds),
    )
    await services.session.commit()


__all__ = ["expire_overdue_battles"]
