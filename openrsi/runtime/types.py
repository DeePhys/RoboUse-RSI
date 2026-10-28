"""Benchmark-independent episode interaction contracts."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Mapping


@dataclass(frozen=True)
class Observation:
    instruction: str
    step: int
    images: Mapping[str, Any] = field(default_factory=dict)
    robot_state: Mapping[str, Any] = field(default_factory=dict)
    environment_state: Mapping[str, Any] = field(default_factory=dict)


@dataclass(frozen=True)
class Action:
    actuator: str
    command: str
    parameters: Mapping[str, Any] = field(default_factory=dict)


@dataclass(frozen=True)
class ActionChunk:
    actions: tuple[Action, ...]
    source: str = "agent"
    requested_horizon: int | None = None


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
    confidence: float = 1.0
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
