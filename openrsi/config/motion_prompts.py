# Adapted from RoboProbe (Apache-2.0); see licenses/RoboProbe-Apache-2.0.txt.
"""Task instructions and tool descriptions for the RoboProbe policy."""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from openrsi.config.motion_planning import _optional_bool
from openrsi.config.prompts.roboprobe import task_recipe
from openrsi.core.motion import RoboDojoActionSpec


def _format_bound(value: float) -> str:
    """Format one finite action bound compactly for the model-facing schema."""
    return f"{float(value):.4g}"


def _tool_schemas(
    action_spec: RoboDojoActionSpec,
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


def _goal_content(
    *,
    instruction: str | None,
    task_name: str | None,
    env: Mapping[str, str],
) -> str:
    goal = f"Goal: {instruction or ''}"
    if task_name == "press_by_number":
        goal += (
            " After completing each red button, press the blue confirmation "
            "button immediately; do not finish both reds before pressing blue."
        )
    if task_name == "general_pickup" and _general_pickup_bimanual_lift_enabled(env):
        goal += (
            " Lift the target with both arms by pressing from opposite sides; "
            "do not pick it up by grasping with a gripper jaw. Keep the "
            "grippers from closing onto the object as the lift method."
        )
    elif task_name == "general_pickup" and _general_pickup_bimanual_enabled(env):
        goal += (
            " Pick with both arms together: first close both grippers into "
            "fists, then press the two closed grippers onto opposite sides of "
            "the target object and lift it with both arms. Do not grasp with "
            "a single hand."
        )
    if not task_name or not use_task_recipe(env):
        return goal
    recipe = task_recipe(task_name)
    if recipe is None:
        return goal
    _, text = recipe
    if task_name == "general_pickup" and _general_pickup_bimanual_lift_enabled(env):
        text = (
            text.rstrip() + "\n\n## Notes\n\n"
            "Raise the official target with both arms. Press from opposite "
            "sides and lift together. Do not use a gripper-jaw grasp as the "
            "pickup method: do not close a gripper onto the object to pinch "
            "and carry it.\n"
        )
    elif task_name == "general_pickup" and _general_pickup_bimanual_enabled(env):
        text = (
            text.rstrip() + "\n\n## Notes\n\n"
            "Use a bimanual press-lift, not a one-handed grasp. Close both "
            "grippers first, seat them on opposite faces of the object, and "
            "raise both arms together so the object is pinched between the "
            "two fists.\n"
        )
    return f"{goal}\n\nTASK RECIPE:\n{text.rstrip()}"


def _system_prompt(embodiment_docs: str | None = None) -> str:
    prompt = (
        "You are controlling a real robot embodiment named 'robodojo-arx-x5'. "
        "You receive RGB camera images, the current state of every dimension "
        "you can command, and a task instruction. Respond with exactly one "
        "tool call per turn. The environment has its own step limit, reported "
        "with each observation as the env steps remaining, and an accepted "
        "motion reports how many env steps it spent. Steps are spent by "
        "distance travelled, not by turns taken, so a small correction is "
        "nearly free and there is no reason to cover extra ground in one turn."
    )
    if embodiment_docs and embodiment_docs.strip():
        prompt += "\n\nEmbodiment notes:\n" + embodiment_docs.strip()
    return prompt
