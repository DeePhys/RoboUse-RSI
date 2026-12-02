# Adapted from RoboProbe (Apache-2.0); see LICENSE.
"""Per-task wiki capability dimension, Description and Scoring, as recipes.

The dimension is the benchmark's own grouping of its 42 simulation tasks --
Generalization, Memory, Precision, Long-Horizon, Open -- and says what the task
is built to test, which is the closest thing the model gets to being told how
much care a task wants. The paper's sixth group, DLC, is an auxiliary
domain-randomized training-data directory rather than an evaluation task, so no
recipe carries it.

Task descriptions contain public benchmark rules only; historical strategies
and empirical task notes are not bundled.
"""

from __future__ import annotations

from collections.abc import Mapping
from pathlib import Path

from robouse_rsi.config.motion_planning import _optional_bool

RECIPE_DIR = Path(__file__).resolve().parent / "tasks"


def task_recipe(task_name: str) -> tuple[Path, str] | None:
    """Load the wiki recipe for one task, or None when it has none.

    Random-layout variants share the base task's recipe. ``TASK RECIPE:`` is
    appended to the Goal turn when ``L3_INSPECT_USE_RECIPE`` is on.
    """
    if Path(task_name).name != task_name:
        raise ValueError(f"invalid task name for recipe lookup: {task_name!r}")
    name = task_name.removesuffix("_random")
    path = RECIPE_DIR / f"{name}.md"
    if not path.is_file():
        return None
    return path, path.read_text(encoding="utf-8")


def use_task_recipe(env: Mapping[str, str] | None = None) -> bool:
    """Whether to append prompts/tasks/<task>.md when that file exists.

    Default on. ``L3_INSPECT_USE_RECIPE=0`` keeps the files on disk but omits
    ``TASK RECIPE:`` from the Goal turn.
    """
    return _optional_bool(env or {}, "L3_INSPECT_USE_RECIPE", True)


def general_pickup_bimanual_enabled(env: Mapping[str, str]) -> bool:
    return _optional_bool(env, "L3_INSPECT_GENERAL_PICKUP_BIMANUAL", False)


def general_pickup_bimanual_lift_enabled(env: Mapping[str, str]) -> bool:
    """Dual-arm lift skill that forbids jaw-grasp pickup."""
    return _optional_bool(env, "L3_INSPECT_GENERAL_PICKUP_BIMANUAL_LIFT", False)
