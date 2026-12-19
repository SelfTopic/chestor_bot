from dataclasses import dataclass
from datetime import timedelta
from enum import Enum, auto

import emoji

from src.database.models import ChatAward
from src.database.models.award import DESCRIPTION_LIMIT, TITLE_LIMIT

from ..repositories.award import AwardRepository

COOLDOWN = timedelta(seconds=30)
PAGE_SIZE = 10


class AwardProblem(Enum):
    SELF = auto()
    TITLE = auto()
    DESCRIPTION = auto()
    COOLDOWN = auto()


@dataclass(frozen=True)
class AwardPage:
    awards: list[ChatAward]
    index: int
    pages: int
    total: int


class AwardService:
    def __init__(self, repository: AwardRepository) -> None:
        self.repository = repository

    async def participant(self, chat_id: int, user_id: int) -> bool:
        return await self.repository.participant(chat_id, user_id)

    async def give(
        self, chat_id: int, author_id: int, recipient_id: int, text: str, recipient_name: str | None
    ) -> ChatAward | AwardProblem:
        if author_id == recipient_id:
            return AwardProblem.SELF
        title, _, description = text.strip().partition("\n")
        title = title.strip()
        description = description.strip()
        icon = "🥇"
        first = emoji.emoji_list(title)[:1]
        if first and first[0]["match_start"] == 0:
            icon = first[0]["emoji"]
            title = title[len(icon) :].strip()
        if not title or len(title) > TITLE_LIMIT:
            return AwardProblem.TITLE
        if len(description) > DESCRIPTION_LIMIT:
            return AwardProblem.DESCRIPTION
        if not await self.repository.claim(chat_id, author_id, COOLDOWN):
            return AwardProblem.COOLDOWN
        if recipient_name is not None:
            await self.repository.ensure_recipient(recipient_id, recipient_name)
        award = ChatAward(
            chat_id=chat_id,
            author_id=author_id,
            recipient_id=recipient_id,
            icon=icon,
            title=title,
            description=description,
        )
        await self.repository.add(award)
        return award

    async def count(self, chat_id: int | None, recipient_id: int) -> int:
        return await self.repository.count(chat_id, recipient_id) if chat_id is not None else 0

    async def page(self, chat_id: int, recipient_id: int, index: int) -> AwardPage:
        total = await self.count(chat_id, recipient_id)
        pages = max(1, (total + PAGE_SIZE - 1) // PAGE_SIZE)
        index = min(max(0, index), pages - 1)
        awards = await self.repository.page(chat_id, recipient_id, index * PAGE_SIZE, PAGE_SIZE)
        return AwardPage(awards, index, pages, total)

    async def remove(self, chat_id: int, recipient_id: int, number: int) -> str | None:
        return await self.repository.remove(chat_id, recipient_id, number)

    async def latest(self, chat_id: int, recipient_id: int) -> int | None:
        return await self.repository.latest(chat_id, recipient_id)

    async def clear(self, chat_id: int, recipient_id: int, through: int) -> int:
        return await self.repository.clear(chat_id, recipient_id, through)
