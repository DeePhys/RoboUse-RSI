"""Native action guards and direct simulator handle."""

from __future__ import annotations

from typing import Any

import numpy as np

from robouse_rsi.config.control.robocasa import (
    GRIP_EMPTY_W,
    GRIP_EMPTY_W_MUG,
    MOVE_TO_STEP_CLIP,
)


def _servo_steps(dist_m: float, cap: int) -> int:
    """a servo that cannot reach its target (blocked, unreachable pose) ran to its cap -- 600 steps for
    one move_to, 631 for one retreat -- and ate the episode's budget. Time out at 2.5x the steps the distance needs + 40."""
    return int(min(cap, 40 + 2.5 * float(dist_m) / MOVE_TO_STEP_CLIP))


def _grip_empty_w_for(task) -> float:
    return GRIP_EMPTY_W_MUG if "Mug" in str(task or "") else GRIP_EMPTY_W


class AimStepCap(RuntimeError):
    """one aim op ran past AIM_MAX_STEPS simulator steps (a servo that does not converge)."""


class EpisodeStepBudgetExhausted(RuntimeError):
    """The episode's step clock is at its budget while a judge window is charging it.

    Raised by ``_raw_step`` BEFORE the step that would take the episode past
    ``max_steps``, so the judge's own moves never run the episode longer than the
    policy alone may run it. The message contains "budget": ``execute_plan`` maps
    such an exception to stop_reason "budget".
    """


class _DirectEnvHandle:
    """In-process adapter giving ``primitives.RecoveryPrimitives`` its env surface.

    Upstream (``vendor/rpent/robocasa/primitives.py``) this was an RPC client to a
    separate env process; here the env lives in THIS process, so the handle is a
    thin shim that also keeps the service's observation and step counter current.
    """

    def __init__(self, service: Any) -> None:
        self._service = service

    def step(self, flat_action: np.ndarray) -> Any:
        return self._service._raw_step(np.asarray(flat_action, dtype=np.float64))

    @property
    def eef_pos(self) -> np.ndarray:
        return np.asarray(self._service._obs_value("robot0_eef_pos"), dtype=np.float64)

    @property
    def eef_quat(self) -> np.ndarray:
        return np.asarray(self._service._obs_value("robot0_eef_quat"), dtype=np.float64)

    @property
    def gripper_qpos(self) -> np.ndarray:
        return np.asarray(self._service._obs_value("robot0_gripper_qpos"), dtype=np.float64)
