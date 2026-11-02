"""Explicit model-visible RPC surface, matching :mod:`openrsi.cli.tools_commands.model`.

Environment creation, policy seeds, object identities and oracle scoring belong
to the runtime service host. They have no public entry point on this class.
Server-side budgets and privilege checks remain authoritative.
"""

from collections.abc import Sequence
from typing import Any

from openrsi.services import json_rpc
from openrsi.tools.registry import BY_OPERATION
from openrsi.tools.validation import gripper_value
from openrsi.utils.validation.values import nonnegative_int, positive_int, vector3


class ModelAPI:
    def __init__(
        self, endpoint: str = json_rpc.DEFAULT_ENDPOINT, *, timeout: float = 1800, service=None
    ) -> None:
        self.service = service
        self.endpoint = endpoint
        self.timeout = timeout

    def invoke(self, operation: str, **parameters: Any) -> Any:
        """Resolve a public capability and validate arguments before transport."""
        try:
            tool = BY_OPERATION[operation]
        except KeyError:
            raise ValueError(f"not a model-visible operation: {operation}") from None
        return getattr(self, tool.name)(**parameters)

    def _call(self, method: str, **kwargs: Any) -> Any:
        if method not in BY_OPERATION:
            raise ValueError(f"not a model-visible method: {method}")
        if self.service is not None:
            return self.service.call(kwargs, operation=method)
        return json_rpc.call(self.endpoint, method, timeout=self.timeout, **kwargs)

    def meta(self) -> dict:
        return self._call("env_meta")

    def state(self) -> dict:
        return self._call("read_state")

    def render(self) -> dict:
        return self._call("render")

    def unproject(self, row: int, col: int, camera: str = "primary") -> dict:
        if camera not in ("primary", "secondary", "wrist"):
            raise ValueError("camera must be primary, secondary or wrist")
        return self._call(
            "unproject",
            row=nonnegative_int(row, "row"),
            col=nonnegative_int(col, "col"),
            camera=camera,
        )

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
