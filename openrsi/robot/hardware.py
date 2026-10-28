"""Robot observation boundary over the environment service.

The framework implements simulated RoboCasa/RoboTwin backends. This adapter exposes
their deployment-visible sensors; it does not claim a physical robot driver.
"""
from ..tools.api import ModelAPI
from ..tools.probe import ProbeTools


class Hardware(ProbeTools):
    @classmethod
    def connect(cls, endpoint: str, *, timeout: float = 1800) -> "Hardware":
        return cls(ModelAPI(endpoint, timeout=timeout))
