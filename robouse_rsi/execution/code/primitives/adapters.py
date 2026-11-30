# Adapted for RoboUse-RSI: package imports and shared execution/recording boundaries.
# Copyright 2026 PyRUA-Lean Contributors.
#
# Licensed under the Apache License, Version 2.0 (the "License");
# you may not use this file except in compliance with the License.
# You may obtain a copy of the License at
#
#     https://www.apache.org/licenses/LICENSE-2.0

"""Lazy metadata for the implemented robot-facing Python APIs.

These descriptors describe capabilities and prompt text. Runtime resource startup
belongs to integrations and runtime, not to a component-selected host module.
"""

from __future__ import annotations

import importlib
from dataclasses import dataclass

ROBOTS: tuple[str, ...] = ("robodojo_xpl_rgb",)


@dataclass(frozen=True)
class RobotAdapter:
    """What the host and the prompt need to know about one robot."""

    #: Robot identifier and the stem of its operating guide.
    name: str
    #: The policy-facing robot class (a :class:`robouse_rsi.execution.code.primitives.robot.RobotBase`).
    robot_cls: type
    #: Knowledge file stem (``knowledge/<knowledge>.md``).
    knowledge: str
    #: How the contract names the robot: "a simulated Franka arm in the LIBERO benchmark".
    blurb: str
    #: Example ``robo.show(...)`` calls quoted by the on-demand image note.
    show_examples: str = "`robo.show(<camera>)`"
    #: Services the robot object is bound to besides the simulator, as a
    #: phrase: "a frozen Pi0.5 VLA and a SAM3 segmentation service".
    services: str = ""
    #: The same phrase under the ``no-vla`` primitive set (the VLA left out;
    #: empty when the VLA was the only service).
    services_novla: str = ""

    @property
    def cameras(self) -> tuple[str, ...]:
        return tuple(getattr(self.robot_cls, "CAMERAS", ()))

    @property
    def live_success(self) -> bool:
        """Whether the benchmark reports task success while the episode runs.

        True when the robot class has ``done`` (and ``terminated`` flags on its
        results).  False for a robot whose success the runtime reads only after its
        planner has finished (RoboDojo declares ``done`` absent): the contract
        then says that the final scene is judged and nothing reports success.
        """
        return "done" not in getattr(self.robot_cls, "ABSENT_MEMBERS", ())


def get_adapter(name: str) -> RobotAdapter:
    """Return the adapter of robot ``name`` (one of :data:`ROBOTS`)."""

    if name not in ROBOTS:
        raise ValueError(f"unknown robot {name!r}; known: {ROBOTS}")
    module = importlib.import_module("robouse_rsi.execution.code.primitives.robodojo_rgb")
    adapter = getattr(module, "ADAPTER", None)
    if not isinstance(adapter, RobotAdapter):
        raise ImportError(f"Robot API {name} defines no ADAPTER")
    return adapter


__all__ = ["ROBOTS", "RobotAdapter", "get_adapter"]
