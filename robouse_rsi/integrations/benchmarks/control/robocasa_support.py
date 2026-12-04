from __future__ import annotations

from typing import Any

import numpy as np

from robouse_rsi.config.execution.control.robocasa import (
    GRIP_EMPTY_W,
    GRIP_EMPTY_W_MUG,
    MOVE_TO_STEP_CLIP,
)


def _servo_steps(dist_m: float, cap: int) -> int:
    """Bound a stalled servo by 2.5 times the estimated travel steps plus 40."""
    return int(min(cap, 40 + 2.5 * float(dist_m) / MOVE_TO_STEP_CLIP))


def _grip_empty_w_for(task) -> float:
    return GRIP_EMPTY_W_MUG if "Mug" in str(task or "") else GRIP_EMPTY_W


class AimStepCap(RuntimeError):
    """one aim op ran past AIM_MAX_STEPS simulator steps (a servo that does not converge)."""


class EpisodeStepBudgetExhausted(RuntimeError):
    """Raised before a charged intervention step would exceed the episode's control budget."""


class _DirectEnvHandle:
    """Keep service observations and step counts current during primitive motion."""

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
