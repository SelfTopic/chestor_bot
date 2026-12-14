"""Язык ответа: в группе — язык чата, в личке — выбранный игроком, иначе язык его Telegram."""

import pytest
from sqlalchemy import select, update

from src.bot.dialogs import DIALOGS_DIR, Dialogs, load_texts
from src.bot.routers.common.language_router import LanguagePress, TonePress
from src.bot.services.dialog import DialogService
from src.database.models import Chat, User

from .conftest import (
    button_data,
    callback_update,
    chat_dict,
    chat_member_update,
    matches_phrase,
    message_update,
    only_text,
    owner_dict,
    phrase_texts,
)

GROUP = -100123
HINT = only_text(Dialogs.language.hint())


@pytest.fixture
def english(dispatcher, tmp_path):
    for path in DIALOGS_DIR.glob("*.yaml"):
        (tmp_path / path.name).write_text(path.read_text("utf-8"), "utf-8")
    (tmp_path / "en").mkdir()
    (tmp_path / "en" / "common.yaml").write_text("start: 'Hi {name} {hint}'\n", "utf-8")
    dispatcher.dialog_service = DialogService(tmp_path)


async def said(feed, text: str, telegram_language: str | None, chat: int | None = None) -> list[str]:
    update = message_update(text, uid=42, chat=chat)
    sender = update["message"]["from"]
    if telegram_language is None:
        del sender["language_code"]
    else:
        sender["language_code"] = telegram_language
    return (await feed(update)).sent


async def start(feed, telegram_language: str | None, chat: int | None = None) -> str:
    (reply,) = await said(feed, "/start", telegram_language, chat)
    return reply


@pytest.mark.parametrize("telegram_language", ["en", "en-GB", "fa", None])
async def test_new_player_gets_english_unless_telegram_is_russian(
    feed, english, telegram_language
):
    assert await start(feed, telegram_language) == f"Hi Вася {HINT}"


async def test_russian_telegram_gets_russian(feed, english):
    assert await start(feed, "ru") in phrase_texts(Dialogs.start(name="Вася", hint=Dialogs.language.hint()))


async def test_chosen_language_beats_telegram_language(feed, english, session_factory):
    await start(feed, "en")
    async with session_factory() as session:
        await session.execute(update(User).values(language="ru"))
        await session.commit()

    assert await start(feed, "en") in phrase_texts(Dialogs.start(name="Вася", hint=Dialogs.language.hint()))


async def test_group_speaks_chat_language_not_sender_language(
    feed, english, session_factory, telegram
):
    telegram.results["getChatAdministrators"] = [owner_dict(99)]
    assert await start(feed, "en", chat=GROUP) in phrase_texts(
        Dialogs.start(name="Вася", hint=Dialogs.language.hint())
    )

    async with session_factory() as session:
        await session.execute(update(Chat).values(language="en"))
        await session.commit()

    assert await start(feed, "ru", chat=GROUP) == f"Hi Вася {HINT}"


@pytest.mark.parametrize(
    ("text", "phrase"),
    [
        ("profile", "profile.card"),
        ("race profile", "profile.card"),
        ("bal", "balance"),
        ("send", "transfer.usage"),
        # цвет понят, раз дошло до проверки ставки
        ("bet red 1", "roulette.bet_out_of_range"),
        ("grow kagune", "ghoul.new"),
        ("snap", "ghoul.not_a_ghoul"),
        ("drink coffee", "ghoul.not_a_ghoul"),
        ("eat human", "ghoul.not_a_ghoul"),
        ("hunger", "ghoul.not_a_ghoul"),
        ("regen", "ghoul.not_a_ghoul"),
        ("train", "ghoul.not_a_ghoul"),
        ("cp", "ghoul.not_a_ghoul"),
        ("combat power", "ghoul.not_a_ghoul"),
        ("evolution", "ghoul.not_a_ghoul"),
        ("mutation", "ghoul.not_a_ghoul"),
        ("quiz", "ghoul.not_a_ghoul"),
        ("promo x", "ghoul.not_a_ghoul"),
        ("top snap", "ghoul.not_a_ghoul"),
        ("top cp", "ghoul.not_a_ghoul"),
        ("top kagune", "ghoul.not_a_ghoul"),
        ("fight mob", "ghoul.not_a_ghoul"),
        ("duel", "ghoul.not_a_ghoul"),
        ("marry @nobody", "marriage.user_not_found"),
        ("family", "family.single"),
        ("families", "family.list.empty"),
        ("divorce", "divorce.not_married"),
        ("family name", "family.rename.usage"),
        ("bot", "bot"),
        ("bot pick pizza or sushi", "fun.pick.result"),
        ("bot number 1 3", "fun.number"),
        ("rules", "errors.chat_not_found"),
    ],
)
async def test_english_command_words(send, text, phrase):
    (reply,) = await send(text, uid=42)

    assert matches_phrase(reply, phrase)


@pytest.mark.parametrize(
    ("text", "line"),
    [
        ("quote kaneki", Dialogs.not_in_language.quote()),
        ("цитата канеки", Dialogs.not_in_language.quote()),
        ("/anime 1 1", Dialogs.not_in_language.anime()),
        ("/wordle", Dialogs.not_in_language.wordle()),
    ],
)
async def test_russian_only_features_say_so_in_other_languages(feed, dispatcher, text, line):
    assert await said(feed, text, "en") == [dispatcher.dialog_service.text(line, "en")]


async def test_search_is_silent_outside_russian(feed):
    # без запроса поиск сразу отвечает подсказкой, а вне русского — молчит
    assert await said(feed, "бот найди", "en") == []
    assert await said(feed, "бот найди", "ru") == [only_text(Dialogs.fun.search.usage())]


async def chat_language(session_factory) -> str | None:
    async with session_factory() as session:
        return await session.scalar(select(Chat.language).where(Chat.telegram_id == GROUP))


async def test_new_chat_speaks_the_adders_language_and_keeps_it(feed, session_factory):
    added = chat_member_update(42, GROUP, "left", "member", my_chat_member=True)
    added["my_chat_member"]["from"]["language_code"] = "en"

    (greeting,) = (await feed(added)).sent

    english = load_texts(DIALOGS_DIR / "en")[Dialogs.moderation.bot_added().key].options()
    hint = only_text(Dialogs.language.hint())
    assert "/tone" in greeting
    assert greeting in {f"{text}\n\n{hint}" for text in english}
    assert await chat_language(session_factory) == "en"

    added["my_chat_member"]["from"]["language_code"] = "ru"
    await feed(added)
    assert await chat_language(session_factory) == "en"


async def press(feed, data: str, uid: int, chat: int):
    update = callback_update(data, uid=uid)
    update["callback_query"]["message"]["chat"] = chat_dict(chat)
    return await feed(update)


async def test_player_picks_own_language_in_private(feed, dispatcher, telegram, session_factory):
    await said(feed, "/lang", "ru")
    (body,) = telegram.bodies("sendMessage")
    english = only_text(Dialogs.language.name.en())

    telegram = await press(feed, button_data(body, english), uid=42, chat=42)

    (edit,) = telegram.bodies("editMessageText")
    assert edit["text"] == dispatcher.dialog_service.text(
        Dialogs.language.private_set(language=Dialogs.language.name.en()), "en"
    )
    async with session_factory() as session:
        assert await session.scalar(select(User.language).where(User.telegram_id == 42)) == "en"


async def test_only_admins_change_the_chat_language(feed, telegram, session_factory):
    telegram.results["getChatAdministrators"] = [owner_dict(99)]
    (refused,) = await said(feed, "/lang", "ru", chat=GROUP)
    assert refused == only_text(Dialogs.language.admins_only())

    data = LanguagePress(language="en").pack()
    telegram = await press(feed, data, uid=42, chat=GROUP)
    (alert,) = telegram.bodies("answerCallbackQuery")
    assert alert["show_alert"] is True
    assert await chat_language(session_factory) != "en"

    await press(feed, data, uid=99, chat=GROUP)
    assert await chat_language(session_factory) == "en"


async def test_tone_is_private_and_independent_of_language(feed, telegram):
    await said(feed, "/tone", "ru")
    (body,) = telegram.bodies("sendMessage")
    await press(feed, button_data(body, only_text(Dialogs.tone.polite())), 42, 42)
    (reply,) = await said(feed, "bot", "en")
    assert reply in load_texts(DIALOGS_DIR / "en")["bot"].variants
    await press(feed, TonePress(polite=False).pack(), 42, 42)
    (reply,) = await said(feed, "бот", "ru")
    assert reply in load_texts()["bot"].rough


async def test_only_admins_can_set_group_tone(feed, telegram):
    telegram.results["getChatAdministrators"] = [owner_dict(99)]
    assert await said(feed, "/tone", "ru", GROUP) == [only_text(Dialogs.tone.admins_only())]
    data = TonePress(polite=True).pack()
    alert = await press(feed, data, 42, GROUP)
    assert alert.bodies("answerCallbackQuery")[0]["show_alert"]
    (reply,) = await said(feed, "бот", "ru", GROUP)
    assert reply in load_texts()["bot"].rough
    await press(feed, data, 99, GROUP)
    (reply,) = await said(feed, "бот", "ru", GROUP)
    assert reply in load_texts()["bot"].variants
    (reply,) = await said(feed, "бот", "ru")
    assert reply in load_texts()["bot"].rough
