import asyncio

from src.bot.repositories.award import AwardRepository
from src.bot.repositories.chat_participant import ChatParticipantRepository
from src.bot.repositories.user import UserRepository
from src.bot.services.award import AwardProblem, AwardService
from src.database.models import Chat, ChatAward


async def test_concurrent_grants_and_removal(session_factory):
    chat_id = -900
    async with session_factory.begin() as session:
        session.add(Chat(telegram_id=chat_id, title="Test"))
        await session.flush()
        for uid in (12, 13, 14):
            await UserRepository(session).upsert(telegram_id=uid, first_name=str(uid))
            await ChatParticipantRepository(session).record_message(chat_id, uid)

    async def give(uid: int):
        async with session_factory.begin() as session:
            service = AwardService(AwardRepository(session))
            return await service.give(chat_id, uid, 14, "Приз", None)

    results = await asyncio.gather(give(12), give(12), give(13))
    assert results.count(AwardProblem.COOLDOWN) == 1
    assert sorted(a.number for a in results if isinstance(a, ChatAward)) == [1, 2]

    async def remove():
        async with session_factory.begin() as session:
            return await AwardRepository(session).remove(chat_id, 14, 1)

    assert set(await asyncio.gather(remove(), remove())) == {"Приз", None}
