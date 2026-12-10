from selfrot import BaseRouter, MessageHandler
from selfrot.filter import HasUser, Text

from src.bot.dialogs import Dialogs
from src.bot.exceptions import (
    FighterHasPendingBattleError,
    FighterIsDeadError,
    FighterNotCombatReadyError,
)

from ...context import AppContext
from ..types import TextUserMessage
from .battle_messaging import send_mob_prompt

COOLDOWN_NAME = "MOB_FIGHT"


class MobFightHandler(MessageHandler[AppContext[TextUserMessage]]):
    query = (
        Text("бить моба", ignore_case=True) | Text("fight mob", ignore_case=True)
    ) & HasUser()

    busy_text = Dialogs.mob.busy()

    async def handle(self) -> None:
        ctx = self.ctx
        message = ctx.message
        telegram_id = message.user.id

        try:
            ghoul = await ctx.db_ghoul()
            await ctx.battle_engine.validate_ghoul(
                ghoul,
                has_pending_confirmation=lambda ghoul: ctx.battle_record_service.is_busy(
                    ghoul.telegram_id
                ),
            )
        except FighterIsDeadError:
            await ctx.say(Dialogs.ghoul.dead(), reply=True)
            return
        except FighterNotCombatReadyError as exc:
            await ctx.say(
                Dialogs.fight.not_ready(health=exc.health, threshold=exc.threshold),
                reply=True,
            )
            return
        except FighterHasPendingBattleError:
            await ctx.say(self.busy_text, reply=True)
            return

        remaining = await ctx.cooldown_remaining(telegram_id, COOLDOWN_NAME)
        if remaining is not None:
            await ctx.say(
                Dialogs.mob.cooldown(
                    minutes=remaining.minutes_remaining,
                    seconds=remaining.seconds_remaining,
                ),
                reply=True,
            )
            return

        if not await ctx.battle_record_service.try_claim_mob_fight(telegram_id):
            await ctx.say(self.busy_text, reply=True)
            return

        user = await ctx.db_user()
        session = await ctx.battle_service.start_mob_fight(
            user,
            ghoul,
            name=await ctx.name(user.telegram_id, user.full_name),
            mob_name=ctx.text(Dialogs.vocab.mob()),
            chat_id=message.chat.id,
            is_forced=False,
            reward_log="mob fight reward",
        )
        await ctx.cooldown_service.set_cooldown(telegram_id, COOLDOWN_NAME)
        if not await send_mob_prompt(ctx.bot, ctx, session):
            await ctx.battle_service.cancel_mob_start(session)


class MobFightRouter(BaseRouter[AppContext]):
    handlers = (MobFightHandler,)

__all__ = ["MobFightRouter"]
