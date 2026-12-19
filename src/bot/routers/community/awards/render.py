from zoneinfo import ZoneInfo

from selfrot import CallbackPayload, InlineKeyboard
from selfrot.types import (
    InlineKeyboardMarkup,
    InputRichBlock,
    InputRichBlockDetails,
    InputRichBlockDivider,
    InputRichBlockParagraph,
    InputRichMessage,
    RichTextBold,
    RichTextDateTime,
    RichTextTextMention,
    User,
)

from src.bot.dialogs import LineText
from src.bot.services.award import AwardPage
from src.database.models import ChatAward

from ...rich import paragraph
from .commands import AWARDS


class PagePress(CallbackPayload, prefix="awp"):
    recipient: int
    page: int


def navigation(text: LineText, recipient: int, page: AwardPage) -> InlineKeyboardMarkup | None:
    if page.pages <= 1:
        return None
    keyboard = InlineKeyboard(width=3)
    if page.index > 0:
        keyboard.button(
            text(AWARDS.previous()), PagePress(recipient=recipient, page=page.index - 1)
        )
    label = text(AWARDS.pages(current=page.index + 1, total=page.pages))
    keyboard.button(label, PagePress(recipient=recipient, page=-1))
    if page.index + 1 < page.pages:
        keyboard.button(text(AWARDS.next()), PagePress(recipient=recipient, page=page.index + 1))
    return keyboard.markup()


def details(text: LineText, award: ChatAward, author: str, expanded: bool) -> InputRichBlockDetails:
    stamp = int(award.created_at.timestamp())
    fallback = award.created_at.astimezone(ZoneInfo("Europe/Moscow"))
    by = RichTextTextMention(
        text=author, user=User(id=award.author_id, is_bot=False, first_name=author)
    )
    info = InputRichBlockParagraph(
        text=[
            text(AWARDS.author()) + " ",
            by,
            "\n" + text(AWARDS.date()) + " ",
            RichTextDateTime(
                text=fallback.strftime("%H:%M"), unix_time=stamp, date_time_format="t"
            ),
            " ",
            RichTextDateTime(
                text=fallback.strftime("%d.%m.%Y"), unix_time=stamp, date_time_format="d"
            ),
            " (",
            RichTextDateTime(
                text=fallback.strftime("%H:%M"), unix_time=stamp, date_time_format="r"
            ),
            ")",
        ]
    )
    blocks: list[InputRichBlock] = []
    if award.description:
        blocks.append(paragraph(award.description))
    blocks.append(info)
    return InputRichBlockDetails(
        summary=[f"{award.number}. {award.icon} ", RichTextBold(text=award.title)],
        blocks=blocks,
        is_open=expanded or None,
    )


def listing(text: LineText, name: str, page: AwardPage, names: dict[int, str]) -> InputRichMessage:
    blocks: list[InputRichBlock] = [
        InputRichBlockParagraph(text=[text(AWARDS.heading()) + " ", RichTextBold(text=name)])
    ]
    if not page.awards:
        blocks.append(paragraph(text(AWARDS.empty(name=name))))
    for index, award in enumerate(page.awards):
        if index:
            blocks.append(InputRichBlockDivider())
        author = names.get(award.author_id, str(award.author_id))
        blocks.append(details(text, award, author, page.total <= 3))
    return InputRichMessage(blocks=blocks)
