import random

from selfrot import BaseRouter, MessageHandler
from selfrot.filter import HasUser, Text

from src.bot.dialogs import Dialogs
from src.bot.game_configs import EAT_HUMAN_CONFIG

from ...context import AppContext
from ..types import TextUserMessage
from .battle_messaging import send_mob_prompt

COOLDOWN_NAME = "EAT_HUMAN"


class EatHumanHandler(MessageHandler[AppContext[TextUserMessage]]):
    query = (
        Text("сожрать человека", ignore_case=True) | Text("eat human", ignore_case=True)
    ) & HasUser()

    async def handle(self) -> None:
        ctx = self.ctx
        message = ctx.message
        telegram_id = message.user.id

        remaining = await ctx.cooldown_remaining(telegram_id, COOLDOWN_NAME)
        if remaining is not None:
            await ctx.say(
                Dialogs.eat_human.cooldown(
                    hours=remaining.total_hours,
                    minutes=remaining.minutes_remaining,
                    seconds=remaining.seconds_remaining,
                ),
                reply=True,
            )
            return

        ambush_chance = random.random() * 100 < EAT_HUMAN_CONFIG.ambush_chance_percent
        if ambush_chance and await ctx.battle_record_service.try_claim_mob_fight(
            telegram_id
        ):
            user = await ctx.db_user()
            ghoul = await ctx.db_ghoul()
            session = await ctx.battle_service.start_mob_fight(
                user,
                ghoul,
                name=await ctx.name(user.telegram_id, user.full_name),
                mob_name=ctx.text(Dialogs.vocab.mob()),
                chat_id=message.chat.id,
                is_forced=True,
                reward_log="mob ambush during eat_human reward",
                continuation="eat_human",
            )
            await ctx.cooldown_service.set_cooldown(telegram_id, COOLDOWN_NAME)
            await ctx.say(Dialogs.eat_human.ambush.started(), reply=True)
            if not await send_mob_prompt(ctx.bot, ctx, session):
                await ctx.battle_service.cancel_mob_start(session)
            return

        ghoul, restored = await ctx.ghoul_service.eat_human(telegram_id=telegram_id)
        await ctx.cooldown_service.set_cooldown(telegram_id, COOLDOWN_NAME)
        await ctx.say(
            Dialogs.eat_human.done(
                restored=restored, hunger=ghoul.hunger, count=ghoul.eat_humans
            ),
            reply=True,
        )


class EatHumanRouter(BaseRouter[AppContext]):
    handlers = (EatHumanHandler,)


__all__ = ["EatHumanRouter"]
