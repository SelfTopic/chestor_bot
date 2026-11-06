from pathlib import Path

from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from src.database.models import Media

from ..repositories import MediaRepository
from ..types import MediaDownloadType
from .media_paths import media_for


# Записи гифок фраз держатся в памяти: say() внутри хендлера иначе берёт второе соединение
# у пула, пока сессия апдейта держит первое, и под нагрузкой хендлеры ждут друг друга.
class PhraseGifCache:
    def __init__(self, session_factory: async_sessionmaker[AsyncSession]) -> None:
        self._session_factory = session_factory
        self._media: dict[str, Media] = {}

    async def media(self, path: Path, collection: str, registered_by: int) -> Media:
        cached = self._media.get(str(path))
        if cached is not None:
            return cached

        async with self._session_factory() as session:
            media = await media_for(
                MediaRepository(session),
                path,
                MediaDownloadType.ANIMATION,
                collection,
                registered_by,
            )
            await session.commit()
        self._media[str(path)] = media
        return media

    async def remember_file_id(self, path: str, file_id: str, file_unique_id: str) -> None:
        async with self._session_factory() as session:
            await MediaRepository(session).update_file_id(
                path=path, new_file_id=file_id, file_unique_id=file_unique_id
            )
            await session.commit()
        self._media.pop(path, None)


__all__ = ["PhraseGifCache"]
