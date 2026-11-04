# Adapted from RoboProbe (Apache-2.0); see licenses/RoboProbe-Apache-2.0.txt.
"""RoboDojo L3 inspect-inspired adapter types."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from typing import Any, Protocol, runtime_checkable

import numpy as np

SCHEMA_VERSION = "l3-inspect-trace/v1"

# The arx_x5 websocket action dict, in channel order.
JOINT_CHANNELS: tuple[tuple[str, int], ...] = (
    ("left_arm_joint_state", 6),
    ("left_ee_joint_state", 1),
    ("right_arm_joint_state", 6),
    ("right_ee_joint_state", 1),
)


@dataclass(frozen=True)
class Observation:
    """One environment observation as the policy sees it."""

    images: Mapping[str, np.ndarray]
    state: Mapping[str, np.ndarray]
    instruction: str | None = None
    step: int = 0
    remaining_steps: int | None = None
    extra: Mapping[str, Any] = field(default_factory=dict)


@dataclass(frozen=True)
class Action:
    """One environment action, already in websocket channel form."""

    data: Mapping[str, np.ndarray]
    meta: Mapping[str, Any] = field(default_factory=dict)


@dataclass(frozen=True)
class ActionChunk:
    """Open-loop actions executed before the policy is consulted again."""

    actions: Sequence[Action]
    reasoning: str | None = None
    latency_s: float | None = None
    control_hz: float | None = None
    usage: Mapping[str, int] = field(default_factory=dict)
    meta: Mapping[str, Any] = field(default_factory=dict)

    def __post_init__(self) -> None:
        if not self.actions:
            raise ValueError("An action chunk must contain at least one action.")

    def __len__(self) -> int:
        return len(self.actions)


@runtime_checkable
class Policy(Protocol):
    """What the RoboDojo harness drives for the L3 inspect condition."""

    def reset(self) -> None:
        """Clear per-episode state before the first observation."""
        ...

    def act(self, observation: Observation) -> ActionChunk:
        """Return a non-empty open-loop action chunk for this observation."""
        ...


class ActionSpace:
    """Joint channel layout used to encode/decode websocket action dicts."""

    def __init__(self, channels: Sequence[tuple[str, int]] = JOINT_CHANNELS) -> None:
        self.channels = tuple(channels)

    @property
    def width(self) -> int:
        return sum(size for _, size in self.channels)

    @property
    def names(self) -> tuple[str, ...]:
        return tuple(name for name, _ in self.channels)

    def offsets(self) -> dict[str, tuple[int, int]]:
        """Where each channel sits in the flat vector, as ``(start, size)``.

        Per-dimension declarations -- labels, bounds, per-step limits -- are
        indexed by flat position, so anything reading one channel's slice out
        of them has to locate it from the layout rather than count by hand.
        """
        located: dict[str, tuple[int, int]] = {}
        offset = 0
        for name, size in self.channels:
            located[name] = (offset, size)
            offset += size
        return located

    def flat_labels(self) -> tuple[str, ...]:
        labels: list[str] = []
        for name, size in self.channels:
            if size == 1:
                labels.append(name)
            else:
                labels.extend(f"{name}[{i}]" for i in range(size))
        return tuple(labels)

    def decode(self, vector: Sequence[float]) -> Action:
        """Split one flat vector into the websocket action dict."""
        values = np.asarray(list(vector), dtype=np.float32).reshape(-1)
        if values.size != self.width:
            raise ValueError(
                f"Action has {values.size} numbers, expected {self.width} "
                f"({', '.join(self.flat_labels())})."
            )
        if not np.all(np.isfinite(values)):
            raise ValueError("Action contains a non-finite number.")
        data: dict[str, np.ndarray] = {}
        offset = 0
        for name, size in self.channels:
            data[name] = values[offset : offset + size].copy()
            offset += size
        return Action(data=data)

    def encode(self, state: Mapping[str, Any]) -> list[float]:
        """Read the current state back out in flat channel order."""
        values: list[float] = []
        for name, size in self.channels:
            channel = np.asarray(state.get(name, np.zeros(size)), dtype=np.float32)
            channel = channel.reshape(-1)
            if channel.size < size:
                channel = np.pad(channel, (0, size - channel.size))
            values.extend(float(v) for v in channel[:size])
        return values


class CapabilityFailure(Exception):
    """Model-side failure: repair exhaustion, no tool call, give_up, or budget."""


class InfrastructureFailure(BaseException):
    """Provider-side failure: missing key, auth, misconfiguration, exhausted retries.

    Derived from ``BaseException`` on purpose. RoboDojo's layout loop in
    ``src/eval_client/main.py`` wraps each episode in ``except Exception`` and
    advances to the next layout, which would silently fold provider outages into
    the success rate. Every adapter site that must observe one catches it by
    name, so the only handler this bypasses is a blanket ``except Exception``.
    """

    def __init__(
        self,
        message: str,
        *,
        retryable: bool = False,
        retry_after_s: float | None = None,
        status: int | None = None,
        key_unusable: bool = False,
    ) -> None:
        super().__init__(message)
        self.retryable = retryable
        self.retry_after_s = retry_after_s
        self.status = status
        # Set when the provider refused the credential rather than the request:
        # the key is not one this account can serve the model with, now or in an
        # hour. Waiting cannot fix it; another key can.
        self.key_unusable = key_unusable


@dataclass(frozen=True)
class RoboDojoActionSpec:
    """The semantics RoboDojo exposes to the joint agent policy."""

    labels: tuple[str, ...]
    low: np.ndarray
    high: np.ndarray
    control_hz: float
    docs: str
    max_step: tuple[float | None, ...] | None = None

    def __post_init__(self) -> None:
        width = len(self.labels)
        channel_width = ActionSpace(JOINT_CHANNELS).width
        if width != channel_width:
            raise ValueError(
                f"action spec has {width} labels but the joint channels carry "
                f"{channel_width}; labels name channels by position"
            )
        if self.low.shape != (width,) or self.high.shape != (width,):
            raise ValueError("action bounds must be flat and match labels")
        if not np.all(np.isfinite(self.low)) or not np.all(np.isfinite(self.high)):
            raise ValueError("action bounds must be finite")
        if np.any(self.low > self.high):
            raise ValueError("action lower bounds must not exceed upper bounds")
        if not np.isfinite(self.control_hz) or self.control_hz <= 0:
            raise ValueError("control_hz must be finite and > 0")
        if self.max_step is None:
            return
        if len(self.max_step) != width:
            raise ValueError("max_step must be one entry per action dimension")
        for entry in self.max_step:
            if entry is not None and (not np.isfinite(entry) or entry <= 0):
                raise ValueError("max_step entries must be finite and > 0 or None")


@dataclass(frozen=True)
class MotionOutcome:
    """Result of validating one model motion call."""

    chunk: ActionChunk | None
    tool_result: str
    repairable: bool = False
    notes: tuple[str, ...] = ()
