"""Robot observation boundary over the environment service.

The framework implements simulated RoboCasa/RoboTwin backends. This adapter exposes
their deployment-visible sensors; it does not claim a physical robot driver.
"""

from openrsi.tools.api import ModelAPI
from openrsi.tools.probe import ProbeTools


class SensorTools(ProbeTools):
    @classmethod
    def connect(cls, endpoint: str, *, timeout: float = 1800) -> "SensorTools":
        return cls(ModelAPI(endpoint, timeout=timeout))
