import logging
import random
import time
from collections.abc import Awaitable, Callable, Collection
from dataclasses import dataclass, field
from functools import cached_property

from selfrot import BaseContext, TEvent
from selfrot.exceptions import TelegramBadRequest
from selfrot.types import ChatMember, InputFile, Message
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from src.bot.dialogs import BASE_LANGUAGE, Dialogs, Line
from src.bot.exceptions import UserNotFound
from src.bot.services import (
    MobService,
    QuoteService,
    RpCommandsService,
    VideoCutterService,
    VideoWorker,
    WikipediaService,
    WordleService,
)
from src.bot.repositories import MediaRepository
from src.bot.services.dialog import DialogService
from src.bot.types import MediaDownloadType, TimeComponents
from src.bot.utils import parse_seconds
from src.database.models import Ghoul, Media, User

from .services.lookup import find_user
from .services.media_paths import media_for, random_file
from .services.notify import Notifier, SelfrotBotNotifier
from .session_services import SessionServices
from .services.analytics import AnalyticsRecorder
from .services.battle_sessions import BattleSessionStore
from .services.chart_game import ChartGameService
from .services.roulette import RouletteService
from .services.quiz import QuizService
from .services.link_media import LinkMediaService
from .services.music import MusicService
from .services.player_docs import PlayerDocsService
from .services.roast import RoastService
from .services.search import SearchService
from .services.subscribers import SubscriberCache

logger = logging.getLogger(__name__)

# Лимит Telegram на подпись к медиа; длинный текст уходит без гифки.
CAPTION_LIMIT = 1024
_GIF_RANDOM = random.Random()


@dataclass(frozen=True)
class Addressee:
    telegram_id: int
    name: str


# Сервисы создаются лениво, один раз на апдейт (SessionServices). Сессию БД кладёт
# DatabaseMiddleware уже после create_context, поэтому в after_handle и отложенных вызовах
# сервисы с БД недоступны.
@dataclass
class AppContext(BaseContext[TEvent], SessionServices):
    dialog_service: DialogService
    session_factory: async_sessionmaker[AsyncSession]
    ghoul_quiz_service: QuizService
    roast_service: RoastService
    search_service: SearchService
    link_media_service: LinkMediaService
    music_service: MusicService
    chart_service: ChartGameService
    roulette_service: RouletteService
    player_docs: dict[str, PlayerDocsService]
    quote_service: QuoteService
    rp_commands_service: RpCommandsService
    wordle_service: WordleService
    subscriber_cache: SubscriberCache
    wikipedia_service: WikipediaService
    mob_service: MobService
    video_cutter_service: VideoCutterService
    video_worker: VideoWorker
    analytics: AnalyticsRecorder
    battle_sessions: BattleSessionStore
    # Ставит SyncEntitiesMiddleware; у фоновой задачи апдейта нет, она говорит по-русски.
    language: str = field(default=BASE_LANGUAGE, init=False)
    _administrators: list[ChatMember] | None = field(
        default=None, init=False, repr=False, compare=False
    )
    _nicknames: dict[int, str] | None = field(
        default=None, init=False, repr=False, compare=False
    )

    @cached_property
    def notifier(self) -> Notifier:
        return SelfrotBotNotifier(self.bot)

    def text(self, line: Line) -> str:
        return self.dialog_service.text(line, self.language)

    # Список админов нужен и фильтру, и хендлеру одного апдейта: запрос к Telegram один.
    async def chat_administrators(self) -> list[ChatMember]:
        if self._administrators is None:
            chat = self.chat
            if chat is None:
                raise ValueError("У апдейта нет чата")
            self._administrators = await self.bot.get_chat_administrators(chat.id)
        return self._administrators

    # Ник действует только в группе, где его поставили; в личке — имя из Telegram.
    @property
    def nickname_chat(self) -> int | None:
        chat = self.chat
        if chat is None or chat.type not in ("group", "supergroup"):
            return None
        return chat.id

    # Ники чата нужны многим строкам одного ответа: запрос к базе один на апдейт.
    async def nicknames(self) -> dict[int, str]:
        if self._nicknames is None:
            chat_id = self.nickname_chat
            self._nicknames = (
                {} if chat_id is None else await self.nickname_service.in_chat(chat_id)
            )
        return self._nicknames

    async def name(self, telegram_id: int, real: str) -> str:
        return (await self.nicknames()).get(telegram_id, real)

    async def names(self, telegram_ids: Collection[int]) -> dict[int, str]:
        return await self.player_names(telegram_ids, self.nickname_chat)

    # Модератору важно, кто за ником на самом деле: ник «Админ» не должен никого запутать.
    async def moderated_name(self, telegram_id: int, real: str) -> str:
        return self.with_real_name((await self.nicknames()).get(telegram_id), real)

    def with_real_name(self, nickname: str | None, real: str) -> str:
        if nickname is None:
            return real
        return self.text(Dialogs.nickname.with_real(nickname=nickname, name=real))

    async def db_user(self) -> User:
        sender = self.user
        user = await self.user_service.get(sender.id) if sender is not None else None

        if user is None:
            logger.error("User not found in database")
            raise ValueError("User not found in database")

        return user

    async def db_ghoul(self) -> Ghoul:
        sender = self.user
        ghoul = (
            await self.ghoul_service.get(find_by=sender.id)
            if sender is not None
            else None
        )

        if ghoul is None:
            logger.error("Ghoul not found in database")
            raise ValueError("Ghoul not found in database")

        return ghoul

    async def addressee(self, mention: str = "") -> Addressee | None:
        event = self.event
        if isinstance(event, Message):
            replied = event.reply_to_message
            if replied is not None and replied.user is not None:
                return Addressee(
                    replied.user.id, await self.name(replied.user.id, replied.user.first_name)
                )

        if "@" not in mention:
            return None

        user = await find_user(self.user_service, mention)
        if user is None:
            raise UserNotFound(mention.lstrip("@"))

        return Addressee(user.telegram_id, await self.name(user.telegram_id, user.first_name))

    async def say(
        self,
        line: Line,
        *,
        reply: bool = False,
        parse_mode: str | None = None,
    ) -> Message:
        text = self.text(line)
        media = await self._phrase_gif(line) if len(text) <= CAPTION_LIMIT else None
        if media is not None:
            send_gif = self.reply_animation if reply else self.answer_animation
            return self._remember_addressee(
                await self._send_gif(send_gif, media, text, parse_mode=parse_mode)
            )

        send = self.reply_message if reply else self.answer_message
        return self._remember_addressee(await send(text, parse_mode=parse_mode))

    # Огрызалке нужно знать, кому бот ответил: во вложенном реплае Telegram этого не пришлёт.
    def _remember_addressee(self, sent: Message) -> Message:
        event = self.event
        if isinstance(event, Message) and event.user is not None:
            # say() зовут и из on_error, где сессии уже нет: ник — только если уже загружен.
            name = (self._nicknames or {}).get(event.user.id, event.user.first_name)
            self.roast_service.remember_bot_message(
                event.chat.id, sent.message_id, event.user.id, name
            )
        return sent

    # Своя сессия: say() зовут и из on_error / defer, где сессии апдейта уже нет.
    async def _phrase_gif(self, line: Line) -> Media | None:
        gifs = self.dialog_service.gifs(line)
        if gifs.chance < 1 and _GIF_RANDOM.random() >= gifs.chance:
            return None

        path = random_file(gifs.folder)
        if path is None:
            return None

        registered_by = self.user.id if self.user is not None else 0
        async with self.session_factory() as session:
            media = await media_for(
                MediaRepository(session),
                path,
                MediaDownloadType.ANIMATION,
                line.key,
                registered_by,
            )
            await session.commit()
        return media

    async def _send_gif(
        self,
        send: Callable[..., Awaitable[Message]],
        media: Media,
        caption: str,
        *,
        parse_mode: str | None = None,
    ) -> Message:
        options = {"caption": caption, "parse_mode": parse_mode}
        try:
            sent = await send(
                animation=media.telegram_file_id or InputFile.from_path(media.path),
                **options,
            )
        except TelegramBadRequest:
            sent = await send(animation=InputFile.from_path(media.path), **options)
        else:
            if media.telegram_file_id and media.file_unique_id:
                return sent

        if sent.animation is not None:
            async with self.session_factory() as session:
                await MediaRepository(session).update_file_id(
                    path=media.path,
                    new_file_id=sent.animation.file_id,
                    file_unique_id=sent.animation.file_unique_id,
                )
                await session.commit()
        return sent

    async def answer_gif(self, media: Media, caption: str = "") -> Message:
        return await self._send_gif(self.answer_animation, media, caption)

    async def reply_gif(self, media: Media, caption: str = "") -> Message:
        return await self._send_gif(self.reply_animation, media, caption)

    async def cooldown_remaining(
        self, telegram_id: int, cooldown_name: str
    ) -> TimeComponents | None:
        cooldown = await self.cooldown_service.get_active_cooldown(
            telegram_id, cooldown_name
        )
        if cooldown is None:
            return None

        return parse_seconds(int(cooldown.end_at - time.time()))
