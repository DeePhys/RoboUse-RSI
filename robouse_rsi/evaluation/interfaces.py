"""Assessment is separate from the workflow's choice to retry or stop."""

from typing import Literal, Protocol, TypedDict

from robouse_rsi.core.decisions import DecisionInput


class Assessment(TypedDict):
    verdict: Literal["passed", "failed", "unknown"]
    reason: str


class Evaluator(Protocol):
    def verify(self, request: DecisionInput, **options) -> Assessment: ...


def validate_assessment(value) -> Assessment:
    if (
        not isinstance(value, dict)
        or value.get("verdict") not in ("passed", "failed", "unknown")
        or not isinstance(value.get("reason"), str)
    ):
        raise ValueError("An assessment requires passed/failed/unknown and an evidence reason")
    return value
