from selfrot import BaseRouter

from ....context import AppContext
from .clear import ClearHandler, ClearOwnHandler, ClearPressHandler, ClearRepliedHandler
from .give import GiveHandler, GiveRepliedHandler
from .listing import AwardsHandler, AwardsRepliedHandler, MyAwardsHandler, PageHandler
from .remove import RemoveHandler, RemoveOwnHandler, RemoveRepliedHandler


class AwardRouter(BaseRouter[AppContext]):
    handlers = (
        GiveRepliedHandler,
        GiveHandler,
        MyAwardsHandler,
        AwardsRepliedHandler,
        AwardsHandler,
        PageHandler,
        RemoveOwnHandler,
        RemoveRepliedHandler,
        RemoveHandler,
        ClearOwnHandler,
        ClearRepliedHandler,
        ClearHandler,
        ClearPressHandler,
    )
