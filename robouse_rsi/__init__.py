"""RoboUse-RSI robotics runtime framework."""

import os


def _load_legacy_environment():
    """Honor pre-rename launch environments, giving explicit new settings priority."""
    for name, value in os.environ.copy().items():
        if name.startswith("OPENRSI_"):
            os.environ.setdefault("ROBOUSE_RSI_" + name[len("OPENRSI_") :], value)


_load_legacy_environment()
