import pytest

from src.bot.dialogs import Dialogs
from src.bot.repositories.award import AwardRepository
from src.bot.repositories.ghoul import GhoulRepository
from src.bot.repositories.user import UserRepository

from .conftest import (
    admin_dict,
    button_data,
    callback_update,
    chat_dict,
    chat_member_update,
    only_text,
    owner_dict,
    rich_texts,
    user_dict,
)

CHAT = -100900
OTHER = -100901
RECIPIENT = 700001
ADMIN = 98
A = Dialogs.awards


@pytest.fixture(autouse=True)
def admins(telegram):
    telegram.results["getChatAdministrators"] = [owner_dict(97), admin_dict(ADMIN)]


def press(data: str, uid: int):
    raw = callback_update(data, uid)
    raw["callback_query"]["message"]["chat"] = chat_dict(CHAT)
    return raw


async def test_reply_awards_an_unseen_user_and_renders_details(send, telegram, feed):
    await send("ник Честор", chat=CHAT)
    given = A.given(icon="👩🏽‍🚀", title="Космонавт", author="Честор", name="Петя", number=1)
    assert await send(
        "Наградить 👩🏽‍🚀Космонавт\nЗа <полёт> & **смелость**", chat=CHAT, reply_to_uid=RECIPIENT
    ) == [only_text(given)]
    await send("ник Кен", chat=CHAT, uid=RECIPIENT)
    await feed(chat_member_update(RECIPIENT, CHAT, "member", "left"))
    await send("мои награды", chat=CHAT, uid=RECIPIENT)
    (rich,) = telegram.bodies("sendRichMessage")
    header, detail = rich["rich_message"]["blocks"]
    assert header["text"][-1] == {"type": "bold", "text": "Кен"}
    assert detail["type"] == "details" and detail["is_open"]
    assert detail["summary"] == ["1. 👩🏽‍🚀 ", {"type": "bold", "text": "Космонавт"}]
    description, info = detail["blocks"]
    assert description["text"] == "За <полёт> & **смелость**"
    mention = info["text"][1]
    assert mention["user"]["id"] == 7 and mention["text"] == "Честор"
    dates = [
        part for part in info["text"] if isinstance(part, dict) and part["type"] == "date_time"
    ]
    assert [part["date_time_format"] for part in dates] == ["t", "d", "r"]
    assert len({part["unix_time"] for part in dates}) == 1
    assert not rich.get("reply_markup")


async def test_named_target_default_icon_and_local_cooldown(send, telegram):
    await send(
        "ник Петя",
        uid=RECIPIENT,
        chat=CHAT,
        **{"from": dict(user_dict(RECIPIENT, "Петр"), username="test_petya")},
    )
    given = A.given(icon="🥇", title="Помощник", author="Вася", name="Петя", number=1)
    assert await send("award @test_petya Помощник", chat=CHAT) == [only_text(given)]
    assert await send(f"наградить {RECIPIENT} Друг", chat=CHAT) == [
        only_text(A.cooldown(seconds=30))
    ]
    await send("награды @test_petya", chat=CHAT)
    (rich,) = telegram.bodies("sendRichMessage")
    assert len(rich["rich_message"]["blocks"][1]["blocks"]) == 1
    assert await send("мои награды", uid=RECIPIENT, chat=OTHER) == [only_text(A.empty(name="Вася"))]
    assert await send(
        "наградить Помощник", reply_to_uid=RECIPIENT, chat=OTHER, reply_to_name="Петя"
    ) == [only_text(A.given(icon="🥇", title="Помощник", author="Вася", name="Вася", number=1))]


@pytest.mark.parametrize(
    ("text", "target", "error"),
    [
        ("наградить", RECIPIENT, A.give_usage()),
        ("наградить 🐈", RECIPIENT, A.title_limit(limit=32)),
        ("наградить " + "Я" * 33, RECIPIENT, A.title_limit(limit=32)),
        ("наградить Знак\n" + "Я" * 257, RECIPIENT, A.description_limit(limit=256)),
        ("наградить Меня", 7, A.same_user()),
        ("наградить Бота", 1, A.person()),
        ("снять награду -1", RECIPIENT, A.remove_usage()),
    ],
)
async def test_invalid_award_commands(send, text, target, error):
    assert await send(text, chat=CHAT, reply_to_uid=target) == [only_text(error)]


async def test_no_awards_in_private(send):
    assert await send("мои награды") == [only_text(A.group())]


async def test_removal_permissions_and_stable_numbers(send):
    await send("наградить Первая", chat=CHAT, reply_to_uid=RECIPIENT)
    assert await send("снять награду 1", chat=CHAT, reply_to_uid=RECIPIENT) == [
        only_text(A.forbidden())
    ]
    assert await send("снять награду 1", chat=OTHER, uid=RECIPIENT) == [only_text(A.missing())]
    assert await send("снять награду 1", chat=CHAT, uid=RECIPIENT) == [
        only_text(A.removed(title="Первая"))
    ]
    await send("наградить Вторая", chat=CHAT, reply_to_uid=RECIPIENT, uid=8)
    assert await send("снять награду 1", chat=CHAT, uid=RECIPIENT) == [only_text(A.missing())]
    assert await send(f"снять награду 2 {RECIPIENT}", chat=CHAT, uid=ADMIN) == [
        only_text(A.removed(title="Вторая"))
    ]


async def test_confirm_rechecks_admin_and_keeps_new_awards(send, feed, telegram, session_factory):
    await send("наградить Первая", chat=CHAT, reply_to_uid=RECIPIENT)
    assert await send("снять все награды", chat=CHAT, reply_to_uid=RECIPIENT) == [
        only_text(A.forbidden())
    ]
    await send(f"снять все награды {RECIPIENT}", chat=CHAT, uid=ADMIN)
    data = button_data(telegram.bodies("sendMessage")[0], only_text(A.confirm()))
    await feed(press(data, 7))
    assert telegram.bodies("answerCallbackQuery")[0]["text"] == only_text(A.wrong_user())
    telegram.results["getChatAdministrators"] = [owner_dict(97)]
    await feed(press(data, ADMIN))
    assert telegram.bodies("answerCallbackQuery")[0]["text"] == only_text(A.forbidden())
    await send("снять все награды", chat=CHAT, uid=RECIPIENT)
    data = button_data(telegram.bodies("sendMessage")[0], only_text(A.confirm()))
    await send("наградить Вторая", chat=CHAT, uid=8, reply_to_uid=RECIPIENT)
    await feed(press(data, RECIPIENT))
    assert telegram.bodies("editMessageText")[0]["text"] == only_text(A.cleared(count=1))
    async with session_factory() as session:
        awards = await AwardRepository(session).page(CHAT, RECIPIENT, 0, 10)
        assert [award.title for award in awards] == ["Вторая"]


async def test_long_list_collapses_and_edits_the_same_message(send, feed, telegram):
    for i in range(1, 12):
        await send(f"наградить Знак {i}", chat=CHAT, uid=200 + i, reply_to_uid=RECIPIENT)
    await send("награды", chat=CHAT, reply_to_uid=RECIPIENT)
    (body,) = telegram.bodies("sendRichMessage")
    blocks = body["rich_message"]["blocks"]
    assert len(blocks) == 20
    assert blocks[2]["type"] == "divider"
    assert all(not block.get("is_open") for block in blocks[1::2])
    assert blocks[1]["summary"][0] == "11. 🥇 "
    await feed(press(button_data(body, only_text(A.next())), 7))
    (edited,) = telegram.bodies("editMessageText")
    assert edited["message_id"] == 44
    assert "1. 🥇 Знак 1" in rich_texts(edited)


async def test_profile_count_is_local_including_ghoul(send, telegram, session_factory):
    await send("наградить Друг", chat=CHAT, reply_to_uid=RECIPIENT)
    line = only_text(A.profile(count=1))
    for command in ["профиль", "распрофиль"]:
        replies = await send(command, chat=CHAT, uid=RECIPIENT)
        if command == "профиль":
            body, = telegram.bodies("sendRichMessage")
            texts = rich_texts(body)
            assert any(line in part for part in texts)
            assert any("Друг" in part for part in texts)
        else:
            assert line in replies[0]
        (private,) = await send(command, uid=RECIPIENT)
        assert line not in private
    async with session_factory() as session:
        await UserRepository(session).change_data(RECIPIENT, race_bit=1)
        await GhoulRepository(session).upsert(telegram_id=RECIPIENT, kagune_type_bit=1)
        await session.commit()
    await send("распрофиль", chat=CHAT, uid=RECIPIENT)
    assert line in rich_texts(telegram.bodies("sendRichMessage")[0])


async def test_clickable_name_in_description_is_not_the_recipient(send):
    await send("ник Кен", chat=CHAT, uid=RECIPIENT)
    command = f"наградить {RECIPIENT} Друг\nЗа помощь Ане"
    mention = dict(
        type="text_mention", offset=command.index("Ане"), length=3, user=user_dict(66, "Аня")
    )
    given = A.given(icon="🥇", title="Друг", author="Вася", name="Кен", number=1)
    assert await send(command, chat=CHAT, entities=[mention]) == [only_text(given)]


async def test_clickable_recipient_with_two_names(send):
    await send("ник Кен", chat=CHAT, uid=RECIPIENT)
    command = "наградить Кен Канеки 🐉 Дракон"
    mention = dict(
        type="text_mention",
        offset=command.index("Кен"),
        length=len("Кен Канеки"),
        user=user_dict(RECIPIENT, "Кен"),
    )
    given = A.given(icon="🐉", title="Дракон", author="Вася", name="Кен", number=1)
    assert await send(command, chat=CHAT, entities=[mention]) == [only_text(given)]
