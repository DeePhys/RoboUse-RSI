"""Recovery action tools; the service enforces motion limits and budgets."""

from collections.abc import Sequence

from openrsi.tools.api import ModelAPI


class PrimitiveTools:
    def __init__(self, api: ModelAPI | None = None) -> None:
        self._api = api if api is not None else ModelAPI()

    def move_to(self, xyz: Sequence[float], gripper: str | float = "hold") -> dict:
        return self._api.move_to(xyz, gripper)

    def nudge(self, dxyz: Sequence[float], gripper: str | float = "hold") -> dict:
        return self._api.nudge(dxyz, gripper)

    def lift(self, dz: float, gripper: str | float = "hold") -> dict:
        return self._api.lift(dz, gripper)

    def rotate(self, drot: Sequence[float], gripper: str | float = "hold") -> dict:
        return self._api.rotate(drot, gripper)

    def gripper(self, action: str) -> dict:
        return self._api.gripper(action)

    def execute_plan(self, plan: Sequence[dict]) -> dict:
        return self._api.execute_plan(plan)

    def reset_window(self) -> dict:
        return self._api.reset_window()
