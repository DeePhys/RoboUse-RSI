"""Benchmark-independent episode interaction contracts."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field
from typing import Any


@dataclass(frozen=True)
class Observation:
    """Public sensor evidence. Native payloads and privileged state stay in adapters."""

    instruction: str = ""
    step: int = 0
    images: Mapping[str, Any] = field(default_factory=dict)
    robot_state: Mapping[str, Any] = field(default_factory=dict)
    episode_step_limit: int | None = None
    metadata: Mapping[str, Any] = field(default_factory=dict)

    @property
    def remaining_steps(self):
        return (
            None if self.episode_step_limit is None else max(0, self.episode_step_limit - self.step)
        )

    def __post_init__(self):
        if self.episode_step_limit is not None and (
            type(self.episode_step_limit) is not int or self.episode_step_limit < 0
        ):
            raise ValueError("episode_step_limit must be a nonnegative integer or None")


@dataclass(frozen=True)
class Action:
    actuator: str
    command: str
    parameters: Mapping[str, Any] = field(default_factory=dict)
    metadata: Mapping[str, Any] = field(default_factory=dict)


@dataclass(frozen=True)
class ActionChunk:
    actions: tuple[Action, ...]
    source: str = "agent"
    requested_horizon: int | None = None
    execution_note: str = ""


@dataclass(frozen=True)
class ControllerEvent:
    kind: str
    reason: str = ""
    details: Mapping[str, Any] = field(default_factory=dict)


@dataclass(frozen=True)
class ExecutionReceipt:
    requested: int
    executed: int
    status: str
    controller_events: tuple[ControllerEvent, ...] = ()
    final_step: int = 0


@dataclass(frozen=True)
class MonitorResult:
    status: str = "ok"
    confidence: float | None = None
    reason: str = ""
    source: str = "none"
    recommended_action: str = "continue"
    evidence: Mapping[str, Any] = field(default_factory=dict)


@dataclass(frozen=True)
class InterventionEvent:
    strategy: str
    status: str
    details: Mapping[str, Any] = field(default_factory=dict)


@dataclass(frozen=True)
class Interaction:
    observation: Observation
    proposed_action: ActionChunk
    receipt: ExecutionReceipt
    result_observation: Observation
    monitor_events: tuple[MonitorResult, ...] = ()
    intervention_events: tuple[InterventionEvent, ...] = ()
    provenance: str = "agent"


@dataclass(frozen=True)
class EpisodeResult:
    success: bool
    steps: int
    status: str
    metrics: Mapping[str, Any] = field(default_factory=dict)
