"""Explicit model-visible RPC surface, matching :mod:`tools.rex`.

Environment creation, policy seeds, object identities and oracle scoring belong
to ``benchmark.env_wrapper``. They have no public entry point on this class.
Server-side budgets and privilege checks remain authoritative.
"""
from collections.abc import Sequence
from typing import Any

from ..utils.validation.values import gripper_value, positive_int, vector3
from . import rex

_MODEL_METHODS = frozenset({
    "env_meta", "read_state", "render", "unproject", "move_to", "nudge",
    "lift", "rotate", "gripper", "execute_plan", "reset_window", "call_cosmos",
})


class ModelAPI:
    def __init__(self, endpoint: str = rex.DEFAULT_ENDPOINT, *, timeout: float = 1800) -> None:
        self.endpoint = endpoint
        self.timeout = timeout

    def _call(self, method: str, **kwargs: Any) -> Any:
        if method not in _MODEL_METHODS:
            raise ValueError(f"not a model-visible method: {method}")
        return rex.call(self.endpoint, method, timeout=self.timeout, **kwargs)

    def meta(self) -> dict:
        return self._call("env_meta")

    def state(self) -> dict:
        return self._call("read_state")

    def render(self) -> dict:
        return self._call("render")

    def unproject(self, row: int, col: int, camera: str = "primary") -> dict:
        if camera not in ("primary", "secondary", "wrist"):
            raise ValueError("camera must be primary, secondary or wrist")
        return self._call("unproject", row=row, col=col, camera=camera)

    def move_to(self, xyz: Sequence[float], gripper: str | float = "hold") -> dict:
        return self._call("move_to", xyz=vector3(xyz), gripper=gripper_value(gripper))

    def nudge(self, dxyz: Sequence[float], gripper: str | float = "hold") -> dict:
        return self._call("nudge", dxyz=vector3(dxyz), gripper=gripper_value(gripper))

    def lift(self, dz: float, gripper: str | float = "hold") -> dict:
        dz = vector3((0, 0, dz))[2]
        return self._call("lift", dz=dz, gripper=gripper_value(gripper))

    def rotate(self, drot: Sequence[float], gripper: str | float = "hold") -> dict:
        return self._call("rotate", drot=vector3(drot), gripper=gripper_value(gripper))

    def gripper(self, action: str) -> dict:
        if action not in ("open", "close"):
            raise ValueError("action must be open or close")
        return self._call("gripper", action=action)

    def execute_plan(self, plan: Sequence[dict]) -> dict:
        # Operation-specific validation and intervention budgets live on the server.
        return self._call("execute_plan", plan=list(plan))

    def reset_window(self) -> dict:
        """Use rex's bounded intervention rewind; this is not an episode reset."""
        return self._call("reset_window")

    def resume_policy(self, num_chunks: int = 2) -> dict:
        """Run the configured policy through the legacy call_cosmos RPC."""
        return self._call("call_cosmos", num_chunks=positive_int(num_chunks, "num_chunks"))
