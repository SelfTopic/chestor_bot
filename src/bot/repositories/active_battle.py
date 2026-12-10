import logging
from datetime import datetime
from typing import List, Optional

from sqlalchemy import delete, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from src.database.models import ActiveBattle

from .base import Base

logger = logging.getLogger(__name__)


class ActiveBattleRepository(Base):
    session: AsyncSession

    def __init__(self, session: AsyncSession) -> None:
        self.session = session

    # Все участники занимаются одним INSERT: либо все, либо никто.
    async def try_claim(self, rows: List[dict]) -> bool:
        if not rows:
            return True

        stmt = (
            insert(ActiveBattle)
            .values(rows)
            .on_conflict_do_nothing(index_elements=["telegram_id"])
            .returning(ActiveBattle.telegram_id)
        )
        claimed = (await self.session.scalars(stmt)).all()

        if len(claimed) != len(rows):
            if claimed:
                await self.session.execute(
                    delete(ActiveBattle).where(ActiveBattle.telegram_id.in_(claimed))
                )
            logger.debug(f"Partial/failed battle claim ({len(claimed)}/{len(rows)}) - rolled back")
            return False

        return True

    async def release(self, telegram_ids: List[int]) -> None:
        if not telegram_ids:
            return
        await self.session.execute(
            delete(ActiveBattle).where(ActiveBattle.telegram_id.in_(telegram_ids))
        )

    async def release_orphaned_mob_claims(
        self, active_telegram_ids: set[int], created_before: datetime
    ) -> None:
        statement = delete(ActiveBattle).where(
            ActiveBattle.battle_type == "mob",
            ActiveBattle.created_at < created_before,
        )
        if active_telegram_ids:
            statement = statement.where(
                ActiveBattle.telegram_id.not_in(active_telegram_ids)
            )
        await self.session.execute(statement)

    async def get(self, telegram_id: int) -> Optional[ActiveBattle]:
        return await self.session.scalar(
            select(ActiveBattle).where(ActiveBattle.telegram_id == telegram_id)
        )


__all__ = ["ActiveBattleRepository"]
