from selfrot import BaseRouter

from ....context import AppContext
from ..duel_callback_data import DuelPress
from .callbacks import (
    DuelPressHandler,
    NotYourDuelButtonHandler,
)
from .invite import DuelHandler, DuelRepliedHandler
from .expiry import expire_overdue_duels


class DuelRouter(BaseRouter[AppContext]):
    handlers = (
        DuelRepliedHandler,
        DuelHandler,
        DuelPressHandler,
        NotYourDuelButtonHandler,
    )


__all__ = ["DuelPress", "DuelRouter", "expire_overdue_duels"]
