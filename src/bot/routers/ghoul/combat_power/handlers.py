from selfrot import BaseRouter, MessageHandler
from selfrot.filter import HasUser, Text

from src.bot.dialogs import Dialogs
from src.database.models import Ghoul

from ....context import AppContext
from ...types import TextUserMessage
from ...rich import answer_rich_or_text
from .tables import combat_power_rich


class CombatPowerHandler(MessageHandler[AppContext[TextUserMessage]]):
    query = (
        Text("боевая мощь", ignore_case=True) | Text("combat power", ignore_case=True)
    ) & HasUser()

    def plain_text(self, name: str, ghoul: Ghoul, danger_rank: str) -> str:
        ctx = self.ctx
        ghoul_service = ctx.ghoul_service
        engine = ctx.battle_engine

        snapshot = engine.snapshot_from_ghoul(ghoul, name, ghoul_service)
        stats = engine.display_stats(snapshot)
        return ctx.text(
            Dialogs.combat_power.full(
                name=name,
                danger_rank=danger_rank,
                vacuum_strength=ghoul.strength,
                effective_strength=round(stats.strength, 1),
                vacuum_dexterity=ghoul.dexterity,
                effective_dexterity=round(stats.dexterity, 1),
                vacuum_speed=ghoul.speed,
                effective_speed=round(stats.speed, 1),
                vacuum_health=ghoul.max_health,
                effective_health=round(stats.health, 1),
                vacuum_regeneration=ghoul.regeneration,
                effective_regeneration=round(stats.regeneration, 1),
                vacuum_kagune=ghoul_service.total_kagune_strength(ghoul),
                effective_kagune=round(stats.kagune_strength, 1),
                vacuum_power=ghoul_service.calculate_power(ghoul),
                effective_power=round(engine.effective_power_of(stats), 1),
            )
        )

    async def handle(self) -> None:
        ctx = self.ctx
        user = await ctx.db_user()
        name = await ctx.name(user.telegram_id, user.full_name)
        ghoul = await ctx.db_ghoul()

        if ghoul.is_dead:
            await ctx.say(Dialogs.ghoul.dead_profile(name=name))
            return

        ghoul_service = ctx.ghoul_service
        danger_rank = ghoul_service.get_danger_rank(
            ghoul_service.calculate_power(ghoul)
        )

        await answer_rich_or_text(
            ctx.message,
            combat_power_rich(
                ctx, name, ghoul, danger_rank, ghoul_service, ctx.battle_engine
            ),
            lambda: self.plain_text(name, ghoul, danger_rank),
            what="combat power",
        )


class CombatPowerShortHandler(MessageHandler[AppContext[TextUserMessage]]):
    query = (Text("бм", ignore_case=True) | Text("cp", ignore_case=True)) & HasUser()

    async def handle(self) -> None:
        ctx = self.ctx
        user = await ctx.db_user()
        name = await ctx.name(user.telegram_id, user.full_name)
        ghoul = await ctx.db_ghoul()

        if ghoul.is_dead:
            await ctx.say(Dialogs.ghoul.dead_profile(name=name))
            return

        snapshot = ctx.battle_engine.snapshot_from_ghoul(
            ghoul, name, ctx.ghoul_service
        )
        stats = ctx.battle_engine.display_stats(snapshot)
        await ctx.say(
            Dialogs.combat_power.short(
                vacuum_power=ctx.ghoul_service.calculate_power(ghoul),
                effective_power=round(
                    ctx.battle_engine.effective_power_of(stats), 1
                ),
            )
        )


class CombatPowerRouter(BaseRouter[AppContext]):
    handlers = (CombatPowerHandler, CombatPowerShortHandler)
