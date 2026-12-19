import logging

from selfrot import BaseRouter, MessageHandler
from selfrot.filter import Command, HasUser, Text

from src.bot.dialogs import Dialogs
from src.database.models import Ghoul, User

from ....context import AppContext
from ...profile_awards import award_line, with_awards
from ...rich import answer_rich_or_text
from ...types import UserMessage
from .card import BattleStats, plain_profile, rich_profile
from .filters import GhoulRace

logger = logging.getLogger(__name__)


class GhoulProfileHandler(MessageHandler[AppContext[UserMessage]]):
    query = (
        (
            Text("распрофиль", ignore_case=True)
            | Text("race profile", ignore_case=True)
            | Command("race_profile")
        )
        & HasUser()
        & GhoulRace()
    )

    async def battle_stats(self, telegram_id: int) -> BattleStats:
        # Запросы по очереди: у одной AsyncSession параллельные запросы недопустимы.
        battles = self.ctx.battle_record_service
        return BattleStats(
            wins=await battles.count_wins_vs_players(telegram_id),
            losses=await battles.count_losses_vs_players(telegram_id),
            total=await battles.count_total_battles_vs_players(telegram_id),
            mob_wins=await battles.count_wins_vs_mobs(telegram_id),
            mob_losses=await battles.count_losses_vs_mobs(telegram_id),
            mob_total=await battles.count_total_battles_vs_mobs(telegram_id),
        )

    async def send_ghoul_profile(self, user: User, ghoul: Ghoul) -> None:
        ghoul_service = self.ctx.ghoul_service
        name = await self.ctx.name(user.telegram_id, user.full_name)

        awards = await award_line(self.ctx, user.telegram_id)

        if ghoul.is_dead:
            await self.ctx.say(with_awards(Dialogs.ghoul.dead_profile(name=name), awards))
            return

        power = ghoul_service.calculate_power(ghoul)
        danger_rank = ghoul_service.get_danger_rank(power)
        stats = await self.battle_stats(ghoul.telegram_id)

        await answer_rich_or_text(
            self.ctx.message,
            rich_profile(self.ctx, name, ghoul, ghoul_service, danger_rank, power, stats, awards),
            lambda: plain_profile(
                self.ctx, name, ghoul, ghoul_service, danger_rank, power, stats, awards
            ),
            what="ghoul profile",
        )

    async def handle(self) -> None:
        user = await self.ctx.db_user()

        ghoul = await self.ctx.ghoul_service.get(self.ctx.message.user.id)
        if not ghoul:
            logger.error("Ghoul not found in database")
            raise ValueError("Ghoul not found in database")

        await self.send_ghoul_profile(user, ghoul)


class GhoulProfileRouter(BaseRouter[AppContext]):
    handlers = (GhoulProfileHandler,)
