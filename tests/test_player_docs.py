"""Документация для игроков: Markdown-файлы из docs/players/ становятся rich-постами канала,
а /help показывает раздел или подраздел про нужную команду. Повторный запуск правит только
изменившиеся посты; у каждой команды игроков есть свой подраздел."""

import re
from pathlib import Path

import pytest

from src.bot.dialogs import Dialogs
from src.bot.repositories import DocsPostRepository, PublishedPost
from src.bot.services.notify import TelegramDocsChannel
from src.bot.services.player_docs import PlayerDocsService, load_pages
from src.bot.services.player_docs.battles import battle_topics
from src.bot.services.player_docs.pages import load_contents_template, normalize, topics
from src.bot.services.player_docs.search import topic_index
from src.config import settings

from .conftest import button_data, callback_update, message_update, only_text

CHANNEL = "@docs_test"


def page(folder: Path, name: str, title: str, body: str) -> None:
    (folder / name).write_text(f"---\ntitle: {title}\nhelp: {title.lower()}\n---\n{body}\n")


@pytest.fixture
def folder(tmp_path: Path) -> Path:
    (tmp_path / "_contents.md").write_text("# Оглавление\n\n{sections}\n")
    page(tmp_path, "01-hunger.md", "Голод", "# Голод\n\nтекст про голод")
    page(tmp_path, "02-duels.md", "Дуэли", "# Дуэли\n\nтекст про дуэли")
    return tmp_path


@pytest.fixture
def publish(dispatcher, telegram, session_factory, folder):
    telegram.results["pinChatMessage"] = True
    service = PlayerDocsService(session_factory, folder)

    async def _publish():
        telegram.calls.clear()
        return await service.publish(TelegramDocsChannel(dispatcher.api, CHANNEL), CHANNEL)

    return _publish


async def test_first_run_posts_every_section_and_a_pinned_contents(publish, telegram):
    report = await publish()

    assert report.published == ["01-hunger", "02-duels", "_contents"]
    posts = [body["rich_message"]["markdown"] for body in telegram.bodies("sendRichMessage")]
    assert posts[:2] == ["# Голод\n\nтекст про голод", "# Дуэли\n\nтекст про дуэли"]
    assert "- [Голод](https://t.me/docs_test/100)" in posts[2]
    (pin,) = telegram.bodies("pinChatMessage")
    assert pin["chat_id"] == CHANNEL


async def test_unchanged_docs_touch_nothing_and_an_edit_touches_one_post(
    publish, telegram, folder
):
    await publish()

    await publish()
    assert telegram.calls == []

    page(folder, "02-duels.md", "Дуэли", "# Дуэли\n\nновый текст")
    report = await publish()
    assert report.edited == ["02-duels"]
    (edit,) = telegram.bodies("editMessageText")
    assert edit["rich_message"]["markdown"] == "# Дуэли\n\nновый текст"


async def test_edit_telegram_finds_unchanged_is_not_an_error(publish, telegram, folder):
    await publish()
    page(folder, "02-duels.md", "Дуэли", "# Дуэли\n\nновый текст")
    telegram.errors["editMessageText"] = (
        400,
        "Bad Request: message is not modified: specified new message content and reply "
        "markup are exactly the same as a current content and reply markup of the message",
    )

    report = await publish()

    assert report.edited == ["02-duels"]


async def test_removed_section_loses_its_post_and_its_contents_line(publish, telegram, folder):
    await publish()

    (folder / "01-hunger.md").unlink()
    report = await publish()

    assert report.deleted == ["01-hunger"]
    assert len(telegram.bodies("deleteMessage")) == 1
    (contents,) = telegram.bodies("editMessageText")
    assert "Голод" not in contents["rich_message"]["markdown"]


@pytest.mark.parametrize("folder", [Path("docs/players"), Path("docs/players/en")])
def test_real_docs_have_valid_headers_and_contents_template(folder: Path) -> None:
    pages = load_pages(folder)

    assert pages and all(page.title and page.markdown for page in pages)
    assert "{sections}" in load_contents_template(folder)


ROUTERS = Path("src/bot/routers")
# Команды владельца бота и обмен с юзерботом игрокам не нужны и в справку не идут.
NOT_FOR_PLAYERS = (ROUTERS / "creator", ROUTERS / "system")
TRIGGERS = (
    re.compile(r'\bCommand\(\s*"([^"]+)"'),
    re.compile(r'\bText\(\s*"([^"]+)"'),
)
# Хелперы, которым слова команды передаются списком: top_command("топ щелк", "top snap").
WORD_LISTS = re.compile(r'\b(?:top_command|chat_text_command|commands)\(([^)]*)\)')
# Действия после «бот …» / «bot …»: bot_command(Args, "выбери", "pick") и список в цикле.
BOT_ACTIONS = (re.compile(r"\bbot_command\(\s*\w+,([^)]*)\)"), re.compile(r"for action in \(([^)]*)\)"))
SLASH_AND_TEXT = re.compile(r'\bcommand\(\s*"([a-z_]+)",\s*(\([^)]*\)|"[^"]*"|[A-Z_]+)')
CYRILLIC = re.compile(r"[а-яё]", re.IGNORECASE)
WORD_TUPLES = re.compile(r"^([A-Z_]+_WORDS) = \(([^)]*)\)", re.MULTILINE)


def player_triggers() -> set[str]:
    sources = [
        path
        for path in ROUTERS.rglob("*.py")
        if not any(path.is_relative_to(skip) for skip in NOT_FOR_PLAYERS)
    ]
    found: set[str] = set()
    for path in sources:
        text = path.read_text("utf-8")
        tuples = {name: re.findall(r'"([^"]+)"', words) for name, words in WORD_TUPLES.findall(text)}
        for pattern in TRIGGERS:
            found.update(pattern.findall(text))
        for words in WORD_LISTS.findall(text):
            found.update(re.findall(r'"([^"]+)"', words))
        for pattern in BOT_ACTIONS:
            for actions in pattern.findall(text):
                found.update(
                    f"{'бот' if CYRILLIC.search(action) else 'bot'} {action}"
                    for action in re.findall(r'"([^"]+)"', actions)
                )
        for slash, words in SLASH_AND_TEXT.findall(text):
            found.add(slash)
            found.update(tuples.get(words) or re.findall(r'"([^"]+)"', words))
    return found




# Русские слова команд ищутся в русской справке, всё латиницей (английские слова и слэш-команды)
# — в английской.
@pytest.mark.parametrize(
    ("folder", "is_russian"), [(Path("docs/players"), True), (Path("docs/players/en"), False)]
)
def test_every_player_command_has_its_own_help_topic(folder: Path, is_russian: bool) -> None:
    words = {word for page in load_pages(folder) for topic in topics(page) for word in topic.words}

    missing = sorted(
        trigger
        for trigger in player_triggers()
        if bool(CYRILLIC.search(trigger)) == is_russian and normalize(trigger) not in words
    )

    assert missing == [], f"нет подраздела «### …» в {folder} для: {missing}"


async def test_help_lists_sections_with_links_to_the_channel(
    send, telegram, session_factory, monkeypatch
):
    monkeypatch.setattr(settings, "DOCS_CHANNEL", "@chestor_docs")
    async with session_factory() as session:
        await DocsPostRepository(session).save("@chestor_docs", "04-hunger", PublishedPost(7, "x"))
        await session.commit()

    await send("/help")

    (body,) = telegram.bodies("sendRichMessage")
    markdown = body["rich_message"]["markdown"]
    assert "- [Голод и жертвы](https://t.me/chestor_docs/7)" in markdown
    assert "- Деньги" in markdown
    assert "/ache_voobche_delat" in markdown


async def test_help_word_shows_its_topic_with_a_link_to_the_whole_section(
    send, telegram, session_factory, monkeypatch
):
    monkeypatch.setattr(settings, "DOCS_CHANNEL", "@chestor_docs")
    async with session_factory() as session:
        await DocsPostRepository(session).save("@chestor_docs", "06-economy", PublishedPost(9, "x"))
        await session.commit()
    coffee = next(
        topic
        for page in load_pages(Path("docs/players"))
        for topic in topics(page)
        if "пить кофе" in topic.words
    )

    await send("/help кофе")

    (body,) = telegram.bodies("sendRichMessage")
    assert body["rich_message"]["markdown"] == coffee.markdown
    (row,) = body["reply_markup"]["inline_keyboard"]
    assert row[0]["url"] == "https://t.me/chestor_docs/9"


async def test_help_for_an_unknown_word(send):
    (reply,) = await send("/help абракадабра")

    assert reply == only_text(Dialogs.help.not_found(query="абракадабра"))


async def test_typo_gets_suggestions_and_a_press_turns_into_the_topic(feed, send, telegram):

    (reply,) = await send("/help щелу")

    assert reply == only_text(Dialogs.help.did_you_mean(query="щелу"))
    (body,) = telegram.bodies("sendMessage")
    await feed(callback_update(button_data(body, "щелк")))
    (edit,) = telegram.bodies("editMessageText")
    markdown = edit["rich_message"]["markdown"]
    assert "500–1 500 CheSton" in markdown.split("<details>")[0]
    assert "<summary>Как открыть кофе?</summary>" in markdown


async def test_english_help_comes_from_english_docs_and_channel(
    feed, telegram, session_factory, monkeypatch
):
    monkeypatch.setattr(settings, "DOCS_CHANNEL_EN", "@chestor_docs_en")
    async with session_factory() as session:
        await DocsPostRepository(session).save("@chestor_docs_en", "04-hunger", PublishedPost(5, "x"))
        await session.commit()
    update = message_update("/help hunger")
    update["message"]["from"]["language_code"] = "en"

    await feed(update)

    (body,) = telegram.bodies("sendRichMessage")
    markdown = body["rich_message"]["markdown"]
    assert markdown.startswith("### hunger")
    assert "<summary>Details</summary>" in markdown
    assert "At zero the ghoul dies" in markdown.split("<details>")[1]
    (row,) = body["reply_markup"]["inline_keyboard"]
    assert row[0]["url"] == "https://t.me/chestor_docs_en/5"


@pytest.mark.parametrize("command", ["/ache_voobche_delat", "/help что делать?", "/help как начать"])
async def test_first_steps_are_collapsible_and_start_with_money(send, telegram, command):
    await send(command)
    (body,) = telegram.bodies("sendRichMessage")
    markdown = body["rich_message"]["markdown"]
    assert markdown.count("<details>") == markdown.count("</details>") == 5
    assert re.findall(r"<summary>(.*?) — ", markdown) == [
        "щелк", "растить кагуне", "бить моба", "качаться", "распрофиль"
    ]


async def test_english_first_steps(feed, telegram):
    update = message_update("/ache_voobche_delat")
    update["message"]["from"]["language_code"] = "en"
    await feed(update)
    (body,) = telegram.bodies("sendRichMessage")
    assert "<summary>snap — " in body["rich_message"]["markdown"]


async def test_moderation_folds_each_topic(send, telegram):
    await send("/help модерация")
    (body,) = telegram.bodies("sendRichMessage")
    markdown = body["rich_message"]["markdown"]
    page = next(p for p in load_pages(Path("docs/players")) if p.slug == "08-moderation")
    assert re.findall(r"<summary>(.*?)</summary>", markdown) == [t.heading for t in topics(page)]
    assert "мут 30м флуд" in markdown


async def test_kagune_links_to_growth(feed, send, telegram):
    await send("/help кагуне")
    (body,) = telegram.bodies("sendRichMessage")
    await feed(callback_update(button_data(body, "растить кагуне")))
    (edit,) = telegram.bodies("editMessageText")
    assert edit["rich_message"]["markdown"].startswith("### растить кагуне")


@pytest.mark.parametrize("word", ["улучшить кагуне", "прокачать кагуне", "вырастить кагуне"])
async def test_growth_aliases(send, telegram, word):
    await send(f"/help {word}")
    (body,) = telegram.bodies("sendRichMessage")
    assert body["rich_message"]["markdown"].startswith("### растить кагуне")


async def test_help_button_opens_first_steps(feed, send, telegram):
    await send("/help")
    (body,) = telegram.bodies("sendRichMessage")
    await feed(callback_update(button_data(body, "/ache_voobche_delat")))
    (edit,) = telegram.bodies("editMessageText")
    assert edit["rich_message"]["markdown"].count("<details>") == 5


@pytest.mark.parametrize("query", ["драться", "драца", "как сразиться?", "хочу в бой"])
async def test_help_offers_both_opponents(feed, send, telegram, query):
    await send(f"/help {query}")
    (body,) = telegram.bodies("sendMessage")
    assert [row[0]["text"] for row in body["reply_markup"]["inline_keyboard"]] == [
        "дуэль", "бить моба"
    ]
    await feed(callback_update(button_data(body, "дуэль")))
    (edit,) = telegram.bodies("editMessageText")
    assert edit["rich_message"]["markdown"].startswith("### дуэль")


@pytest.mark.parametrize(
    ("lang", "question", "heading"),
    [
        ("ru", "как драться с другом", "дуэль"),
        ("ru", "как атаковать моба", "бить моба"),
        ("ru", "пойти на мобов", "бить моба"),
        ("ru", "бой", "⚔️ Бои и дуэли"),
        ("en", "fight a friend", "duel"),
        ("en", "attack a mob", "fight mob"),
        ("ru", "как передать другу деньги", "кинуть"),
        ("ru", "где посмотреть мои деньги", "бал"),
        ("ru", "как отменить предупреждение", "снять варн"),
        ("ru", "как мне вылечиться", "реген"),
        ("ru", "хочу выйти замуж", "брак"),
        ("ru", "как получить больше опыта", "уровень"),
        ("ru", "как снять предупреждение", "снять варн"),
        ("ru", "сколько боёв в день", "лимиты боёв"),
        ("en", "how do I restore health", "regen"),
        ("en", "how to send coins to a friend", "send"),
    ],
)
async def test_help_opens_matching_topic(feed, telegram, lang, question, heading):
    update = message_update(f"/help {question}")
    update["message"]["from"]["language_code"] = lang
    await feed(update)
    (body,) = telegram.bodies("sendRichMessage")
    assert heading in body["rich_message"]["markdown"].splitlines()[0]


@pytest.mark.parametrize(
    "query",
    ["привет", "передать деньги другу", "подержать", "как отменить дуэль", "не хочу драться",
     "как восстановить здоровье после боя", "сколько дают за моба", "how to leave a duel"],
)
def test_unrelated_questions_do_not_suggest_starting_a_fight(query):
    assert not battle_topics(query, russian=True)


@pytest.mark.parametrize("folder", [Path("docs/players"), Path("docs/players/en")])
def test_search_examples_cover_each_topic(folder):
    pages = tuple(load_pages(folder))
    examples = (folder / "_queries.tsv").read_text()
    model = topic_index(pages, examples)
    rows = [line.split("\t") for line in examples.splitlines()]
    assert sorted(row[0] for row in rows) == sorted(t.heading for p in pages for t in topics(p))
    for title, *questions in rows:
        assert questions
        for question in questions:
            assert title in [t.heading for t in model.rank(question)], question
    for noise in ("привет", "я люблю тебя", "погода на завтра", "не хочу драться", "hello", "xyz"):
        assert not model.rank(noise)


@pytest.mark.parametrize(
    ("question", "visible", "hidden", "count"),
    [
        ("дуэль", "жизнь гуля", "Почему дуэль не началась?", 4),
        ("щелк", "10 минут", "топ щелк", 4),
        ("как заработать деньги", "500–1 500 CheSton", "пить кофе", 4),
        ("бой", "Бои и дуэли", "дуэль", 4),
    ],
)
async def test_help_card(send, telegram, question, visible, hidden, count):
    await send(f"/help {question}")
    (body,) = telegram.bodies("sendRichMessage")
    markdown = body["rich_message"]["markdown"]
    lead, _, rest = markdown.partition("<details>")
    assert visible in lead and len(lead) < 300
    assert hidden in rest
    assert markdown.count("<details>") == markdown.count("</details>") == count


@pytest.mark.parametrize(("word", "hint"), [("duel", "Your ghoul can die"), ("snap", "500–1,500")])
async def test_english_cards(feed, telegram, word, hint):
    update = message_update(f"/help {word}")
    update["message"]["from"]["language_code"] = "en"
    await feed(update)
    (body,) = telegram.bodies("sendRichMessage")
    markdown = body["rich_message"]["markdown"]
    assert hint in markdown.partition("<details>")[0]
    assert markdown.count("<details>") == markdown.count("</details>") == 4
