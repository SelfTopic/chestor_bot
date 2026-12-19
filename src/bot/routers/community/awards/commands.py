from typing import TypeVar

from selfrot import CommandArgs
from selfrot.filter import AnyCommand, Command

from src.bot.dialogs import Dialogs

T = TypeVar("T", bound=CommandArgs)
AWARDS = Dialogs.awards


class EmptyArgs(CommandArgs):
    pass


def commands(ru: str, en: str, args: type[T], *, strict: bool = False) -> AnyCommand[T]:
    return AnyCommand(
        Command(ru, args, prefixes="", ignore_case=True, strict=strict),
        Command(en, args, prefixes="", ignore_case=True, strict=strict),
    )
