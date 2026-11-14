# Adapted from RoboProbe (Apache-2.0); see licenses/RoboProbe-Apache-2.0.txt.
"""Task instructions and tool descriptions for the RoboProbe policy."""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from openrsi.config.motion_planning import _optional_bool
from openrsi.core.motion import ActionSpec


def _format_bound(value: float) -> str:
    """Format one finite action bound compactly for the model-facing schema."""
    return f"{float(value):.4g}"


def _tool_schemas(
    action_spec: ActionSpec,
    *,
    env: Mapping[str, str] | None = None,
) -> list[dict[str, Any]]:
    bounds = ", ".join(
        f"{label}: [{_format_bound(low)}, {_format_bound(high)}]"
        for label, low, high in zip(
            action_spec.labels, action_spec.low, action_spec.high, strict=True
        )
    )
    tools: list[dict[str, Any]] = [
        {
            "type": "function",
            "function": {
                "name": "move_joints",
                "description": (
                    "Move the robot toward absolute joint targets. "
                    "Name only the joints you intend to change. "
                    f"Per-dimension bounds: {bounds}."
                ),
                "parameters": {
                    "type": "object",
                    "properties": {
                        "targets": {
                            "type": "object",
                            "additionalProperties": {"type": "number"},
                            "description": "Named absolute joint targets in radians or gripper units.",
                        },
                        "note": {
                            "type": "string",
                            "description": "Brief rationale for the motion.",
                        },
                    },
                    "required": ["targets", "note"],
                },
            },
        },
    ]
    # Default: no "done". RoboDojo ends the episode itself when its reward
    # fires; declaring finished early used to forfeit otherwise-scorable runs.
    # Opt in with L3_INSPECT_ALLOW_DONE=1 for probe arms that need an explicit
    # terminal call.
    if _optional_bool(env or {}, "L3_INSPECT_ALLOW_DONE", False):
        tools.append(
            {
                "type": "function",
                "function": {
                    "name": "done",
                    "description": (
                        "End the episode because the task is complete from your point of view."
                    ),
                    "parameters": {
                        "type": "object",
                        "properties": {
                            "summary": {"type": "string"},
                            "hindsight": {"type": "string"},
                        },
                        "required": ["summary"],
                    },
                },
            }
        )
    # Opt out with L3_INSPECT_DISABLE_GIVE_UP=1 so the model must keep acting
    # until the env step budget or reward ends the episode.
    if not _optional_bool(env or {}, "L3_INSPECT_DISABLE_GIVE_UP", False):
        tools.append(
            {
                "type": "function",
                "function": {
                    "name": "give_up",
                    "description": "End the episode because the task cannot be completed.",
                    "parameters": {
                        "type": "object",
                        "properties": {
                            "reason": {"type": "string"},
                            "hindsight": {"type": "string"},
                        },
                        "required": ["reason", "hindsight"],
                    },
                },
            }
        )
    return tools


def use_task_recipe(env: Mapping[str, str] | None = None) -> bool:
    """Whether to append recipes/<task>.md when that file exists.

    Default on. ``L3_INSPECT_USE_RECIPE=0`` keeps the files on disk but omits
    ``TASK RECIPE:`` from the Goal turn.
    """
    return _optional_bool(env or {}, "L3_INSPECT_USE_RECIPE", True)


def _general_pickup_bimanual_enabled(env: Mapping[str, str]) -> bool:
    return _optional_bool(env, "L3_INSPECT_GENERAL_PICKUP_BIMANUAL", False)


def _general_pickup_bimanual_lift_enabled(env: Mapping[str, str]) -> bool:
    """Dual-arm lift skill that forbids jaw-grasp pickup."""
    return _optional_bool(env, "L3_INSPECT_GENERAL_PICKUP_BIMANUAL_LIFT", False)
