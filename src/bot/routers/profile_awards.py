from typing import Any

from ..context import AppContext
from ..dialogs import Dialogs, Line


async def award_line(ctx: AppContext[Any], user_id: int) -> Line | None:
    count = await ctx.award_service.count(ctx.nickname_chat, user_id)
    return Dialogs.awards.profile(count=count) if count else None


def with_awards(card: Line, awards: Line | None) -> Line:
    return Dialogs.awards.with_profile(card=card, awards=awards) if awards else card
