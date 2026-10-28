"""Dependency-free types shared by the public OpenRSI interfaces."""
from typing import Any, Literal, TypedDict

Camera = Literal["primary", "secondary", "wrist"]
Gripper = str | float
JSONRecord = dict[str, Any]


class JudgeResponse(TypedDict, total=False):
    result: str
    session_id: str
    duration_ms: int
    usage: dict[str, int]


class ScreenResult(TypedDict):
    flag: bool
    risk: int
    rule_hit: bool
    why: str
    port: int
    dt: float
