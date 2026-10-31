"""Observation-only tools available to the recovery agent."""

from openrsi.tools.api import ModelAPI


class ProbeTools:
    def __init__(self, api: ModelAPI | None = None) -> None:
        self._api = api if api is not None else ModelAPI()

    def state(self) -> dict:
        return self._api.state()

    def meta(self) -> dict:
        return self._api.meta()

    def render(self) -> dict:
        return self._api.render()

    def unproject(self, row: int, col: int, camera: str = "primary") -> dict:
        return self._api.unproject(row, col, camera)
