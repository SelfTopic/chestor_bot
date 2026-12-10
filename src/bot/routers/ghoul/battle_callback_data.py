from typing import Literal

from selfrot import CallbackPayload


class BattleMove(CallbackPayload, prefix="fight"):
    session_id: str
    action: Literal[
        "quick_strike", "parry", "crushing_blow", "concentrate"
    ]
    expected_id: int


__all__ = ["BattleMove"]
