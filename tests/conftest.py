"""
Тесты бота. Telegram здесь фейковый (HTTP-сервер на localhost), настоящий токен не
используется. Postgres настоящий (Docker, случайный порт), поднимается один раз на
прогон и только если тесту нужна БД; у каждого процесса `-n auto` в нём своя база, каждый
тест получает пустые таблицы.

tests/*.py — бот целиком (апдейт → ответы в Telegram), tests/unit/ — домен и сервисы
на одной сессии (фикстуры session, make_user, make_ghoul), tests/integration/ —
несколько сессий сразу (гонки).
"""

import fcntl
import functools
import json
import os
import re
import shutil
import string
import tempfile
import time
import uuid
from collections.abc import AsyncIterator, Callable, Awaitable, Iterator
from pathlib import Path
from typing import Any, TypeVar

import docker
from docker.errors import NotFound
import psycopg
from psycopg import sql
import pytest
from aiohttp import web
from aiohttp.web_request import FileField
from pydantic import TypeAdapter

# src.config требует эти настройки при импорте (а импорт DialogService тянет весь
# src.bot.services). Значения фиктивные и перекрывают .env: тесты от него не зависят.
for name, value in {
    "BOT_TOKEN": "123456:TEST",
    "POSTGRES_DATABASE": "test",
    "POSTGRES_USERNAME": "test",
    "POSTGRES_PASSWORD": "test",
    "POSTGRES_HOSTNAME": "localhost",
    "PGADMIN_DEFAULT_EMAIL": "test@example.org",
    "PGADMIN_DEFAULT_PASSWORD": "test",
    "GHOUL_QUIZ_API_KEY": "test",
}.items():
    os.environ.setdefault(name, value)

from sqlalchemy.ext.asyncio import (  # noqa: E402
    AsyncEngine,
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)

from selfrot.client.telegram import TELEGRAM_API, TELEGRAM_FILE_API  # noqa: E402
from selfrot.types import ChatMemberAdministrator, Update  # noqa: E402

REPO_ROOT = os.path.dirname(os.path.dirname(__file__))

# Ошибки приложения, которые тесты вызывают намеренно (ответ на них даёт on_error)
from src.bot.__main__ import Dispatcher  # noqa: E402
from src.bot.context import AppContext  # noqa: E402
from src.bot.dialogs import DIALOGS_DIR, Line, Phrase, load_texts  # noqa: E402
from src.bot.exceptions import (  # noqa: E402
    ChatNotFoundInDatabase,
    UserNotFound,
)
from src.bot.repositories.ghoul import GhoulRepository  # noqa: E402
from src.bot.repositories.user import UserRepository  # noqa: E402
from src.bot.services import dialog as dialog_module  # noqa: E402
from src.database.models import Ghoul, User  # noqa: E402

EXPECTED_ERRORS: tuple[type[Exception], ...] = (
    ChatNotFoundInDatabase,
    UserNotFound,
)


T = TypeVar("T")


def _parsed_once(load: Callable[[Path], T]) -> Callable[[Path], T]:
    """Тексты бота разбираются один раз, пока их файлы не менялись: Dispatcher
    создаётся в каждом тесте, а разбор всего YAML — 60 мс. Папки тестов (tmp_path)
    разбираются как обычно."""
    parsed: dict[tuple[tuple[str, int], ...], T] = {}

    def load_cached(folder: Path = DIALOGS_DIR) -> T:
        if folder != DIALOGS_DIR:
            return load(folder)
        stamp = tuple(
            (str(path), path.stat().st_mtime_ns) for path in sorted(folder.rglob("*.yaml"))
        )
        if stamp not in parsed:
            parsed[stamp] = load(folder)
        return parsed[stamp]

    return load_cached


dialog_module.load_texts = _parsed_once(dialog_module.load_texts)
dialog_module.load_translations = _parsed_once(dialog_module.load_translations)


def _form_value(value: str | bytes | FileField) -> str:
    if isinstance(value, str):
        return value
    if isinstance(value, FileField):
        return f"<file:{value.filename}>"

    return "<bytes>"


class FakeTelegram:
    """Записывает вызовы Bot API и отвечает заготовками (results — свои ответы)."""

    def __init__(self) -> None:
        self.calls: list[tuple[str, dict[str, Any]]] = []
        self.results: dict[str, Any] = {}
        self.errors: dict[str, tuple[int, str]] = {}  # метод -> (код, описание)
        self._files: dict[str, bytes] = {}  # file_path -> содержимое, для ctx.download
        self.downloads: list[str] = []  # file_path каждого запроса на скачивание
        # метод -> (поле, значение, код, описание): следующий вызов метода с этим
        # значением поля падает этой ошибкой один раз, дальше — как обычно. Для
        # тестов кэша устаревшего telegram_file_id (первая попытка с ним падает,
        # повторная — с диска — проходит).
        self._fail_once: dict[str, tuple[str, str | Callable[[Any], bool], int, str]] = {}

    def fail_next(
        self,
        method: str,
        field: str,
        value: str | Callable[[Any], bool],
        code: int = 400,
        description: str = "Bad Request: wrong file identifier/HTTP URL specified",
    ) -> None:
        self._fail_once[method] = (field, value, code, description)

    @property
    def sent(self) -> list[str]:
        """Тексты всех sendMessage."""
        return [b["text"] for m, b in self.calls if m == "sendMessage"]

    def methods_called(self, method: str) -> int:
        return len(self.bodies(method))

    def bodies(self, method: str) -> list[dict[str, Any]]:
        return [b for m, b in self.calls if m == method]

    def set_file(self, file_path: str, content: bytes) -> None:
        """Что отдавать на скачивание file_path (getFile → тот же file_path)."""
        self._files[file_path] = content

    async def handle_file(self, request: web.Request) -> web.Response:
        file_path = request.match_info["file_path"]
        self.downloads.append(file_path)
        content = self._files.get(file_path)
        if content is None:
            return web.Response(status=404, text="Not Found")

        return web.Response(body=content)

    async def handle(self, request: web.Request) -> web.Response:
        method = request.match_info["method"]
        if request.content_type.startswith("multipart/"):
            # файлы загружаются multipart'ом: вместо содержимого пишем имя файла
            form = await request.post()
            body: dict[str, Any] = {k: _form_value(v) for k, v in form.items()}
        else:
            body = json.loads(await request.text() or "{}")
        self.calls.append((method, body))

        once = self._fail_once.get(method)
        if once is not None:
            field, value, code, description = once
            if value(body.get(field)) if callable(value) else body.get(field) == value:
                del self._fail_once[method]
                return web.json_response(
                    {"ok": False, "error_code": code, "description": description},
                    status=code,
                )

        if method in self.errors:
            code, description = self.errors[method]
            return web.json_response(
                {"ok": False, "error_code": code, "description": description},
                status=code,
            )

        default: Any = {
            "getMe": {
                "id": 1,
                "is_bot": True,
                "first_name": "B",
                "username": "dev_bot",
            },
            "deleteMessage": True,
            "answerCallbackQuery": True,
            "sendChatAction": True,
            "deleteWebhook": True,
            "setWebhook": True,
        }.get(
            method,
            {
                "message_id": 100,
                "date": 5,
                "chat": {"id": 7, "type": "private"},
                "text": "x",
            },
        )
        return web.json_response(
            {"ok": True, "result": self.results.get(method, default)}
        )


@pytest.fixture
async def telegram(monkeypatch: pytest.MonkeyPatch) -> AsyncIterator[FakeTelegram]:
    fake = FakeTelegram()
    app = web.Application()
    app.router.add_route("*", "/bot{token}/{method}", fake.handle)
    app.router.add_route("*", "/file/bot{token}/{file_path:.*}", fake.handle_file)
    runner = web.AppRunner(app, access_log=None)
    await runner.setup()
    site = web.TCPSite(runner, "127.0.0.1", 0)
    await site.start()

    port = runner.addresses[0][1]
    monkeypatch.setattr(
        TELEGRAM_API, "url", f"http://127.0.0.1:{port}/bot{{token}}/{{method}}"
    )
    monkeypatch.setattr(
        TELEGRAM_FILE_API,
        "url",
        f"http://127.0.0.1:{port}/file/bot{{token}}/{{file_path}}",
    )

    yield fake
    await runner.cleanup()


# Процессы xdist наследуют окружение главного: по этой метке они находят общий Postgres.
TEST_RUN = "CHESTOR_TEST_RUN"


def pytest_configure(config: pytest.Config) -> None:
    os.environ.setdefault(TEST_RUN, uuid.uuid4().hex)


def _run_dir() -> Path:
    path = Path(tempfile.gettempdir()) / f"chestor-tests-{os.environ[TEST_RUN]}"
    path.mkdir(exist_ok=True)
    return path


def pytest_unconfigure(config: pytest.Config) -> None:
    if hasattr(config, "workerinput"):
        return
    run = _run_dir()
    server = run / "postgres.json"
    if server.exists():
        # Вежливая остановка ждёт финального checkpoint за весь прогон (~5 с), а данные
        # всё равно выбрасываются вместе с контейнером.
        try:
            docker.from_env().containers.get(json.loads(server.read_text())["id"]).kill()
        except NotFound:
            pass
    shutil.rmtree(run, ignore_errors=True)


def _start_postgres() -> dict[str, str]:
    container = docker.from_env().containers.run(
        "postgres:16-alpine",
        # База одноразовая: долговечность не нужна, а fsync на каждый коммит и
        # TRUNCATE — основное время подготовки тестов.
        command=[
            "postgres",
            "-c", "fsync=off",
            "-c", "synchronous_commit=off",
            "-c", "full_page_writes=off",
            # Сервер общий на все процессы xdist, у каждого свой пул соединений.
            "-c", "max_connections=300",
        ],
        tmpfs={"/var/lib/postgresql/data": "rw"},
        ports={"5432/tcp": None},  # случайный порт: не мешает другим Postgres
        environment={
            "POSTGRES_USER": "test",
            "POSTGRES_PASSWORD": "test",
            "POSTGRES_DB": "test_db",
        },
        detach=True,
        remove=True,
    )
    try:
        container.reload()
        bindings = container.ports["5432/tcp"]
        assert bindings, "Docker не пробросил порт Postgres"
        server = f"test:test@127.0.0.1:{bindings[0]['HostPort']}"

        deadline = time.monotonic() + 60
        while True:
            try:
                psycopg.connect(f"postgresql://{server}/test_db").close()
                break
            except psycopg.OperationalError:
                if time.monotonic() > deadline:
                    raise
                time.sleep(0.3)
    except BaseException:
        container.kill()
        raise
    return {"id": container.id or "", "server": server}


@pytest.fixture(scope="session")
def postgres_url(worker_id: str) -> str:
    """Postgres один на прогон: поднимает его первый процесс, которому нужна БД, а у
    каждого процесса xdist в нём своя база. Свой контейнер на процесс — лишние секунды
    запуска и сотни мегабайт памяти на каждый."""
    run = _run_dir()
    with open(run / "postgres.lock", "w") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        info = run / "postgres.json"
        if not info.exists():
            info.write_text(json.dumps(_start_postgres()))
        server = json.loads(info.read_text())["server"]

    database = f"test_{worker_id}"
    with psycopg.connect(f"postgresql://{server}/test_db", autocommit=True) as conn:
        conn.execute(sql.SQL("CREATE DATABASE {}").format(sql.Identifier(database)))
    return f"postgresql+psycopg://{server}/{database}"


@pytest.fixture(scope="session")
def database_url(postgres_url: str) -> str:
    """Схема создаётся один раз на прогон. Пересоздавать её перед каждым тестом —
    260 мс на тест (почти 2,5 минуты на весь набор); очистка таблиц — единицы мс."""
    from sqlalchemy import create_engine

    from src.database.models import Base

    engine = create_engine(postgres_url)
    Base.metadata.create_all(engine)
    engine.dispose()
    return postgres_url


# Таблицы с данными и таблицы, чей счётчик id уже сдвинут (строки могли удалить).
# TRUNCATE стоит ~1,5 мс на таблицу даже пустую, а тест трогает лишь несколько из десятков.
USED_SEQUENCES = """
SELECT DISTINCT tbl.relname FROM pg_sequences seq
JOIN pg_class seq_class ON seq_class.relname = seq.sequencename AND seq_class.relkind = 'S'
JOIN pg_depend dep ON dep.objid = seq_class.oid AND dep.refclassid = 'pg_class'::regclass
JOIN pg_class tbl ON tbl.oid = dep.refobjid
WHERE seq.schemaname = 'public' AND seq.last_value IS NOT NULL
"""


@pytest.fixture(scope="session")
def database_cleaner(database_url: str) -> Iterator[Callable[[], None]]:
    """Опустошает таблицы и возвращает id к 1. Соединение одно на процесс: новое на
    каждый тест стоило бы ещё 20 мс."""
    from src.database.models import Base

    connection = psycopg.connect(database_url.replace("+psycopg", ""), autocommit=True)
    quote = sql.Identifier
    filled = sql.SQL(" UNION ALL ").join(
        sql.SQL("SELECT {name} WHERE EXISTS (SELECT FROM {table})").format(
            name=sql.Literal(table.name), table=quote(table.name)
        )
        for table in Base.metadata.sorted_tables
    )
    dirty_tables = sql.SQL("{} UNION {}").format(
        filled, sql.SQL(USED_SEQUENCES)
    )

    def clean() -> None:
        dirty = [row[0] for row in connection.execute(dirty_tables)]
        if dirty:
            connection.execute(
                sql.SQL("TRUNCATE {} RESTART IDENTITY CASCADE").format(
                    sql.SQL(", ").join(map(quote, dirty))
                )
            )

    yield clean
    connection.close()


@pytest.fixture
async def session_factory(
    database_url: str, database_cleaner: Callable[[], None]
) -> AsyncIterator[async_sessionmaker[AsyncSession]]:
    database_cleaner()
    engine = create_async_engine(database_url)
    yield async_sessionmaker(engine, expire_on_commit=False)
    await engine.dispose()


@pytest.fixture
async def engine(
    database_url: str, database_cleaner: Callable[[], None]
) -> AsyncIterator[AsyncEngine]:
    """Для tests/unit и tests/integration: пустые таблицы, сессии тест открывает сам."""
    database_cleaner()
    engine = create_async_engine(database_url)
    yield engine
    await engine.dispose()


@pytest.fixture
async def session(engine: AsyncEngine) -> AsyncIterator[AsyncSession]:
    async with async_sessionmaker(engine, expire_on_commit=False)() as session:
        yield session


@pytest.fixture
def user_repo(session: AsyncSession) -> UserRepository:
    return UserRepository(session)


@pytest.fixture
def ghoul_repo(session: AsyncSession) -> GhoulRepository:
    return GhoulRepository(session)


@pytest.fixture
def make_user(user_repo: UserRepository) -> Callable[..., Awaitable[User]]:
    async def _make(
        telegram_id: int = 100_000_001,
        first_name: str = "Test",
        last_name: str | None = None,
        username: str | None = "testuser",
    ) -> User:
        return await user_repo.upsert(
            telegram_id=telegram_id,
            first_name=first_name,
            last_name=last_name,
            username=username,
            telegram_language="ru",
        )

    return _make


@pytest.fixture
def make_ghoul(ghoul_repo: GhoulRepository) -> Callable[..., Awaitable[Ghoul]]:
    async def _make(telegram_id: int = 100_000_001, **kwargs: Any) -> Ghoul:
        return await ghoul_repo.upsert(telegram_id=telegram_id, **kwargs)

    return _make


@functools.cache
def texts() -> dict[str, Phrase]:
    """Тексты из YAML один раз на прогон: тесты их не правят, а разбор всех файлов на
    каждую проверку ответа был заметной долей времени набора."""
    return load_texts()


def phrase_texts(line: Line) -> set[str]:
    """Все тексты, которыми бот может ответить фразой с этими подстановками.

    Подстановка-фраза (Line) раскрывается во все свои варианты: так проверяются
    составные сообщения, например итог боя с фразой поражения внутри. Тесты сверяют
    фразу и значения, а не формулировку: текст из YAML в тестах не пишется."""
    expanded: list[dict[str, object]] = [{}]
    for name, value in line.params.items():
        options = phrase_texts(value) if isinstance(value, Line) else {value}
        expanded = [{**params, name: option} for params in expanded for option in options]
    return {
        variant.format_map(params)
        for variant in texts()[line.key].options()
        for params in expanded
    }


def only_text(line: Line) -> str:
    """Текст фразы с одним вариантом, например надпись на кнопке."""
    (text,) = phrase_texts(line)
    return text


def rich_texts(body: dict[str, Any]) -> list[str]:
    """Тексты всех блоков rich-сообщения: сегменты (жирное имя и т. п.) склеены."""

    def flat(value: object) -> str:
        if isinstance(value, str):
            return value
        if isinstance(value, list):
            return "".join(flat(item) for item in value)
        if isinstance(value, dict):
            return flat(value.get("text", ""))
        return ""

    found: list[str] = []

    def walk(node: object) -> None:
        if isinstance(node, dict):
            for key, value in node.items():
                if key in ("text", "summary"):
                    found.append(flat(value))
                walk(value)
        elif isinstance(node, list):
            for item in node:
                walk(item)

    walk(body)
    return found


def matches_phrase(text: str, key: str) -> bool:
    """Ответ — один из вариантов фразы key при любых значениях подстановок: варианты
    выбираются случайно, поэтому тест не знает, какой именно пришёл."""
    for variant in texts()[key].options():
        pattern = "".join(
            re.escape(literal) + (".*?" if field is not None else "")
            for literal, field, _, _ in string.Formatter().parse(variant)
        )
        if re.fullmatch(pattern, text, re.DOTALL):
            return True
    return False


def chat_dict(chat_id: int) -> dict[str, Any]:
    if chat_id < 0:
        return {"id": chat_id, "type": "supergroup", "title": "группа"}
    return {"id": chat_id, "type": "private", "first_name": "Вася"}


def user_dict(uid: int, first_name: str) -> dict[str, Any]:
    # Без языка Telegram бот отвечает по-английски, а тесты сверяют русские фразы.
    return {"id": uid, "is_bot": False, "first_name": first_name, "language_code": "ru"}


def message_update(
    text: str | None,
    uid: int = 7,
    first_name: str = "Вася",
    chat: int | None = None,
    reply_to_uid: int | None = None,
    reply_to_name: str = "Петя",
    reply_extra: dict[str, Any] | None = None,
    **extra: Any,
) -> dict[str, Any]:
    chat_id = chat if chat is not None else uid
    message: dict[str, Any] = {
        "message_id": 1,
        "date": 5,
        "chat": chat_dict(chat_id),
        "from": user_dict(uid, first_name),
        **extra,
    }
    if text is not None:
        message["text"] = text

    if reply_to_uid is not None:
        # reply_extra: медиа-сообщение (animation/video/...) вместо текста по умолчанию
        message["reply_to_message"] = {
            "message_id": 0,
            "date": 4,
            "chat": chat_dict(chat_id),
            "from": user_dict(reply_to_uid, reply_to_name),
            **(reply_extra or {"text": "исходное"}),
        }

    return {"update_id": 1, "message": message}


def callback_update(data: str, uid: int = 7) -> dict[str, Any]:
    return {
        "update_id": 1,
        "callback_query": {
            "id": "cq1",
            "from": user_dict(uid, "Вася"),
            "chat_instance": "ci",
            "data": data,
            "message": {
                "message_id": 44,
                "date": 5,
                "chat": chat_dict(uid),
                "text": "кнопки",
            },
        },
    }


def admin_dict(uid: int) -> dict[str, Any]:
    """Администратор без прав: все обязательные флаги False."""
    flags = {
        name: False
        for name, field in ChatMemberAdministrator.model_fields.items()
        if field.is_required() and name not in ("status", "user")
    }
    return {"status": "administrator", "user": user_dict(uid, "Админ"), **flags}


def owner_dict(uid: int) -> dict[str, Any]:
    return {
        "status": "creator",
        "user": user_dict(uid, "Владелец"),
        "is_anonymous": False,
    }


def member_dict(status: str, uid: int, first_name: str = "Вася") -> dict[str, Any]:
    """ChatMemberMember/Left/Banned — минимум полей, каких хватает для этого статуса."""
    body: dict[str, Any] = {"status": status, "user": user_dict(uid, first_name)}
    if status == "kicked":
        body["until_date"] = 0
    return body


def chat_member_update(
    uid: int,
    chat: int,
    old_status: str,
    new_status: str,
    first_name: str = "Вася",
    my_chat_member: bool = False,
) -> dict[str, Any]:
    payload = {
        "chat": chat_dict(chat),
        "from": user_dict(uid, first_name),
        "date": 5,
        "old_chat_member": member_dict(old_status, uid, first_name),
        "new_chat_member": member_dict(new_status, uid, first_name),
    }
    field = "my_chat_member" if my_chat_member else "chat_member"
    return {"update_id": 1, field: payload}


class RecordingDispatcher(Dispatcher):
    """
    Dispatcher, который запоминает ошибки, дошедшие до on_error. Сам on_error тихо
    отвечает пользователю текстом, поэтому упавший хендлер легко принять за успешный:
    записанные ошибки тесты проверяют после себя.
    """

    def __init__(self, *args: Any, **kwargs: Any) -> None:
        super().__init__(*args, **kwargs)
        self.errors: list[Exception] = []

    async def on_error(self, ctx: AppContext, exc: Exception) -> None:
        self.errors.append(exc)
        await super().on_error(ctx, exc)


@pytest.fixture
async def dispatcher(
    telegram: FakeTelegram, session_factory, monkeypatch: pytest.MonkeyPatch
) -> AsyncIterator[RecordingDispatcher]:
    # пути к ассетам (src/bot/config.py и др.) относительные — от корня репозитория
    monkeypatch.chdir(REPO_ROOT)

    dp = RecordingDispatcher(token="1:TEST", session_factory=session_factory)

    yield dp
    # after_handle и defer живут в фоне: не оставляем их работать после теста
    await dp._background.drain(1)
    await dp.api.close_session()

    unexpected = [e for e in dp.errors if not isinstance(e, EXPECTED_ERRORS)]
    assert not unexpected, f"хендлеры упали с неожиданными ошибками: {unexpected!r}"


@pytest.fixture
def feed(
    dispatcher: RecordingDispatcher, telegram: FakeTelegram
) -> Callable[..., Awaitable[FakeTelegram]]:
    """Прогнать сырой апдейт через диспетчер порта (можно свой диспетчер)."""

    async def _feed(raw: dict[str, Any], dp: Dispatcher | None = None) -> FakeTelegram:
        dp = dp or dispatcher
        telegram.calls.clear()
        update = TypeAdapter(Update).validate_python(raw, context={"bot": dp.api})
        await dp._handle(dp.create_context(update))
        return telegram

    return _feed


class Sender:
    """Отправить сообщение с текстом; вернуть тексты ответов бота."""

    def __init__(
        self,
        feed: Callable[..., Awaitable[FakeTelegram]],
        dispatcher: RecordingDispatcher,
    ) -> None:
        self.feed = feed
        self.dispatcher = dispatcher

    async def __call__(self, text: str, **kwargs: Any) -> list[str]:
        return (await self.feed(message_update(text, **kwargs))).sent


@pytest.fixture
def send(feed: Callable[..., Awaitable[FakeTelegram]], dispatcher: RecordingDispatcher):
    return Sender(feed, dispatcher)


def button_data(body: dict[str, Any], label: str) -> str:
    """callback_data кнопки с этим текстом из reply_markup отправленного сообщения."""
    markup = body["reply_markup"]
    if isinstance(markup, str):  # multipart присылает объекты JSON-строкой
        markup = json.loads(markup)

    for row in markup["inline_keyboard"]:
        for button in row:
            if button["text"] == label:
                return button["callback_data"]

    raise AssertionError(f"нет кнопки {label!r} в {markup}")


@pytest.fixture
def settle(dispatcher):
    """Дождаться фоновой работы хендлеров (after_handle). Спящие defer-таймеры
    drain отменяет, их ждут по времени."""

    async def _settle(timeout: float = 5.0) -> None:
        await dispatcher._background.drain(timeout)

    return _settle
