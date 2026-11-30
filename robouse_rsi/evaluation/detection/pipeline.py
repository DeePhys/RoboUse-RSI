"""Composable monitoring pipeline independent of benchmark implementations."""

from __future__ import annotations

from dataclasses import asdict, dataclass
from typing import Literal, Protocol

from robouse_rsi.core.types import ActionChunk, Interaction, MonitorResult, Observation
from robouse_rsi.evaluation.detection.types import DetectionInput, DetectionOutput

MonitorMode = Literal["off", "passive", "active"]


@dataclass(frozen=True)
class MonitorInput:
    phase: str
    observation: Observation
    proposed_action: ActionChunk | None = None
    interaction: Interaction | None = None
    history: tuple[Interaction, ...] = ()


class MonitorStrategy(Protocol):
    name: str

    def evaluate(self, request: MonitorInput) -> MonitorResult: ...


class MonitorPipeline:
    def __init__(self, mode: MonitorMode = "off", strategies: tuple[MonitorStrategy, ...] = ()):
        if mode not in ("off", "passive", "active"):
            raise ValueError("monitor mode must be off, passive or active")
        self.mode = mode
        self.strategies = strategies

    def evaluate(self, request: MonitorInput) -> tuple[MonitorResult, ...]:
        if self.mode == "off":
            return ()
        return tuple(strategy.evaluate(request) for strategy in self.strategies)

    def actionable(self, results: tuple[MonitorResult, ...]) -> MonitorResult | None:
        if self.mode != "active":
            return None
        priority = {"continue": 0, "interrupt": 1, "replan": 2, "recover": 3, "terminate": 4}
        if any(result.recommended_action not in priority for result in results):
            raise ValueError("Unknown monitor recommendation")
        candidates = [result for result in results if result.recommended_action != "continue"]
        return max(
            candidates, key=lambda result: priority.get(result.recommended_action, 0), default=None
        )


def monitor_result(finding: DetectionOutput, *, on_detected="recover", on_unknown="interrupt"):
    """Convert evidence to a scheduling recommendation, without executing a response."""
    recommendation = (
        on_unknown
        if finding.status != "ok" or finding.detected is None
        else on_detected
        if finding.detected
        else "continue"
    )
    return MonitorResult(
        status=finding.status,
        confidence=finding.confidence,
        reason=finding.reason,
        source=finding.source,
        recommended_action=recommendation,
        evidence=asdict(finding),
    )


class DetectorMonitor:
    """Connect any injected detector to the common episode monitoring pipeline."""

    def __init__(
        self,
        detector,
        *,
        encode=None,
        on_detected="recover",
        on_unknown="interrupt",
        name="detector",
    ):
        self.detector, self.encode, self.name = detector, encode, name
        self.on_detected, self.on_unknown = on_detected, on_unknown

    def evaluate(self, request):
        value = (
            self.encode(request)
            if self.encode
            else DetectionInput(
                request.observation.instruction,
                asdict(request.observation),
                metadata={"phase": request.phase, "history": request.history},
            )
        )
        return monitor_result(
            self.detector(value), on_detected=self.on_detected, on_unknown=self.on_unknown
        )


def risk_finding(risk, reason, *, threshold, source="screen"):
    if (
        type(risk) is not int
        or not 0 <= risk <= 10
        or type(threshold) is not int
        or not 0 <= threshold <= 10
    ):
        raise ValueError("Screen risk and threshold must be integers in 0..10")
    return DetectionOutput(
        risk >= threshold, None, reason, category="failure_risk", source=source, risk=risk
    )
