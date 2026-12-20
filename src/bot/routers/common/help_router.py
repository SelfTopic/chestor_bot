from selfrot import (
    BaseRouter,
    CallbackPayload,
    CommandArgs,
    InlineKeyboard,
    MessageHandler,
    Rest,
    button,
)
from selfrot.filter import Command, HasMessageCallbackQuery
from selfrot.handlers import CallbackQueryHandler
from selfrot.types import InlineKeyboardMarkup, InputRichMessage, Message

from src.bot.dialogs import BASE_LANGUAGE, FALLBACK_LANGUAGE, Dialogs
from src.bot.services.notify import post_link
from src.bot.services.player_docs import DocPage, DocTopic, PlayerDocsService
from src.bot.services.player_docs.battles import battle_topics
from src.bot.services.player_docs.pages import normalize, topics
from src.config import settings

from ...context import AppContext
from ..types import DataMessageCallbackQuery, TextMessage

# Данные кнопки Telegram ограничивает 64 байтами; слово подсказки — кириллица, по 2 байта.
MAX_SUGGESTION_BYTES = 50


class HelpTopicPress(CallbackPayload, prefix="help"):
    word: str


# Пока своей справки у языка нет, иранцу или арабу понятнее английская, чем русская.
def docs_for(ctx: AppContext[object]) -> tuple[PlayerDocsService, str]:
    language = next(
        candidate
        for candidate in (ctx.language, FALLBACK_LANGUAGE, BASE_LANGUAGE)
        if candidate in ctx.player_docs
    )
    return ctx.player_docs[language], settings.docs_channels().get(language, "")


def folded(label: str, body: str) -> str:
    return f"<details>\n<summary>{label}</summary>\n\n{body.strip()}\n</details>"


def help_markdown(found: DocTopic | DocPage, docs: PlayerDocsService, russian: bool) -> str:
    if isinstance(found, DocTopic):
        title, _, body = found.markdown.partition("\n")
        card = docs.card(found)
        if card:
            return f"{title}\n\n{card}"
        if "<details>" in body or len(body) <= 300:
            return found.markdown
        lead, _, rest = body.strip().partition("\n\n")
        if not rest or lead.startswith("|") or "```" in lead or "⚠" in rest:
            return found.markdown
        label = "Подробнее" if russian else "Details"
        return f"{title}\n\n{lead}\n\n{folded(label, rest)}"

    markdown = found.markdown
    for topic in topics(found):
        _, _, body = topic.markdown.partition("\n")
        if "<details>" not in body and body.strip():
            markdown = markdown.replace(topic.markdown, folded(topic.heading, body), 1)
    return markdown


def help_query(asked: str, language: str) -> str:
    words = normalize(asked).rstrip("?!.").removeprefix("как ")
    if words in {
        "что делать",
        "что вообще делать",
        "а че вообще делать",
        "аче вообще делать",
        "начать",
        "с чего начать",
        "what to do",
        "how to start",
        "getting started",
    }:
        return "ache_voobche_delat"
    if words in {
        "улучшить кагуне",
        "вырастить кагуне",
        "прокачать кагуне",
        "растить",
        "upgrade kagune",
        "level up kagune",
    }:
        return "растить кагуне" if language == BASE_LANGUAGE else "grow kagune"
    if words == "щелчок":
        return "щелк" if language == BASE_LANGUAGE else "snap"
    return asked


async def topic_reply(
    ctx: AppContext[object], found: DocTopic | DocPage
) -> tuple[InputRichMessage, InlineKeyboardMarkup | None]:
    docs, channel = docs_for(ctx)
    posts = await docs.published(channel) if channel else {}
    page = found.page if isinstance(found, DocTopic) else found
    keyboard = None
    if isinstance(found, DocTopic) and set(found.words) & {"кагуне", "kagune"}:
        growth = "растить кагуне" if ctx.language == BASE_LANGUAGE else "grow kagune"
        keyboard = InlineKeyboard().row(button(growth, HelpTopicPress(word=growth)))
    if page.slug in posts:
        more = button(
            ctx.text(Dialogs.help.more()), url=post_link(channel, posts[page.slug])
        )
        keyboard = (keyboard or InlineKeyboard()).row(more)
    rich = InputRichMessage(markdown=help_markdown(found, docs, ctx.language == BASE_LANGUAGE))
    return rich, keyboard.markup() if keyboard else None


async def reply_to_query(ctx: AppContext[TextMessage], asked: str) -> None:
    docs, _ = docs_for(ctx)
    found = docs.find(help_query(asked, ctx.language))
    choices: tuple[str, ...] = ()
    if found is None:
        choices = battle_topics(asked, russian=ctx.language == BASE_LANGUAGE)
        if len(choices) == 1:
            found = docs.find(choices[0])
    if found is None and not choices:
        matches = docs.related(asked)
        if len(matches) == 1:
            found = matches[0]
        elif matches:
            choices = tuple(
                word for topic in matches
                for word in [next((w for w in topic.words if docs.find(w) == topic), "")]
                if word
            )
    if found is not None:
        rich, keyboard = await topic_reply(ctx, found)
        await ctx.message.reply_rich_message(rich_message=rich, reply_markup=keyboard)
        return
    suggestions = [
        word
        for word in (choices or docs.suggest(asked))
        if len(word.encode()) <= MAX_SUGGESTION_BYTES
    ]
    if not suggestions:
        await ctx.say(Dialogs.help.not_found(query=asked), reply=True)
        return
    keyboard = InlineKeyboard()
    for word in suggestions:
        keyboard.row(button(word, HelpTopicPress(word=word)))
    await ctx.message.reply(
        ctx.text(Dialogs.help.did_you_mean(query=asked)), reply_markup=keyboard.markup()
    )


class GettingStartedHandler(MessageHandler[AppContext[TextMessage]]):
    query = Command("ache_voobche_delat")

    async def handle(self) -> None:
        await reply_to_query(self.ctx, "ache_voobche_delat")


class HelpArgs(CommandArgs):
    query: Rest = ""


class HelpHandler(MessageHandler[AppContext[TextMessage]]):
    cmd = Command("help", HelpArgs)
    query = cmd

    async def handle(self) -> None:
        asked = self.cmd.parse(self.ctx).query.strip()
        if not asked:
            await self.sections()
            return

        await reply_to_query(self.ctx, asked)

    async def sections(self) -> None:
        docs, channel = docs_for(self.ctx)
        posts = await docs.published(channel) if channel else {}
        rows = "\n".join(
            f"- [{page.title}]({post_link(channel, posts[page.slug])})"
            if page.slug in posts
            else f"- {page.title}"
            for page in docs.pages()
        )
        markdown = self.ctx.text(Dialogs.help.sections(rows=rows))
        guide = button("/ache_voobche_delat", HelpTopicPress(word="ache_voobche_delat"))
        await self.ctx.message.reply_rich_message(
            rich_message=InputRichMessage(markdown=markdown),
            reply_markup=InlineKeyboard().row(guide).markup(),
        )


class HelpTopicPressHandler(CallbackQueryHandler[AppContext[DataMessageCallbackQuery]]):
    press = HelpTopicPress.filter()
    query = press & HasMessageCallbackQuery()

    async def handle(self) -> None:
        callback = self.ctx.callback_query
        docs, _ = docs_for(self.ctx)
        found = docs.find(self.press.parse(self.ctx).word)
        message = callback.message
        if found is None or not isinstance(message, Message):
            await callback.answer(self.ctx.text(Dialogs.errors.cannot_process()))
            return
        rich, keyboard = await topic_reply(self.ctx, found)
        await message.edit_text(rich_message=rich, reply_markup=keyboard)
        await callback.answer()


class HelpRouter(BaseRouter[AppContext]):
    handlers = (HelpHandler, GettingStartedHandler, HelpTopicPressHandler)
