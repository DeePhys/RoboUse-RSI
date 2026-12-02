"""Robot observation boundary over the environment service.

The framework implements simulated RoboCasa/RoboTwin backends. This adapter exposes
their deployment-visible sensors; it does not claim a physical robot driver.
"""

from robouse_rsi.execution.tools.probe import ProbeTools


class SensorTools(ProbeTools):
    """Observation capabilities with an injected ModelAPI."""
