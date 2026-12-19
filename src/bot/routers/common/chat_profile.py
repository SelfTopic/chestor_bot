from datetime import datetime, timezone
from zoneinfo import ZoneInfo

from selfrot.types import (
    InputRichBlock,
    InputRichBlockDetails,
    InputRichBlockSectionHeading,
    InputRichMessage,
)

from src.bot.context import AppContext
from src.bot.dialogs import Dialogs
from src.bot.utils import format_amount

from ..rich import answer_rich_or_text, paragraph
from ..types import UserMessage


async def chat_profile(
    ctx: AppContext[UserMessage],
    chat_id: int,
    user_id: int,
    name: str,
    race: str,
    balance: int,
) -> None:
    profile = Dialogs.profile
    text = ctx.text
    participant, added = await ctx.chat_service.profile(chat_id, user_id)
    awards = await ctx.award_service.page(chat_id, user_id, 0)
    title = f"👤 {name.strip()} · {race}"
    tenure = text(profile.unknown_date())
    if participant and participant.joined_at:
        zone = ZoneInfo("Europe/Moscow")
        joined = (
            participant.joined_at.replace(tzinfo=timezone.utc).astimezone(zone).date()
        )
        days = max(0, (datetime.now(zone).date() - joined).days)
        tenure = text(profile.tenure(days=days, date=joined.strftime("%d.%m.%Y")))
    money = text(profile.money(amount=format_amount(balance)))
    badges = text(Dialogs.awards.profile(count=awards.total))
    summary = f"{money} · {badges}"
    counts = text(
        profile.counts(
            today=format_amount(participant.messages_today if participant else 0),
            week=format_amount(participant.messages_week if participant else 0),
            total=format_amount(participant.messages_total if participant else 0),
        )
    )
    invitations = text(profile.additions(count=added))
    activity = text(profile.activity())
    hint = text(profile.race_hint())
    blocks: list[InputRichBlock] = [
        InputRichBlockSectionHeading(text=title, size=3),
        paragraph(tenure),
        paragraph(summary),
        InputRichBlockSectionHeading(text=activity, size=4),
        paragraph(counts),
        paragraph(invitations),
    ]
    titles = [f"{award.icon} {award.title}" for award in awards.awards]
    if titles:
        if awards.pages > 1:
            titles.append(text(profile.more_awards()))
        blocks.append(
            InputRichBlockDetails(
                summary=f"{badges} · {titles[0]}",
                blocks=[paragraph(title) for title in titles],
            )
        )
    blocks.append(paragraph(hint))
    await answer_rich_or_text(
        ctx.message,
        InputRichMessage(blocks=blocks),
        lambda: "\n".join(
            [title, tenure, summary, activity, counts, invitations, *titles, hint]
        ),
        what="chat profile",
    )
