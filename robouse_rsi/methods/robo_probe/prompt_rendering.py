# Adapted from RoboProbe (Apache-2.0); see THIRD_PARTY_NOTICES.md#roboprobe.
"""RoboProbe joint/EEF instructions and task goal presentation."""

from collections.abc import Mapping

from robouse_rsi.config.motion_prompts import (
    _general_pickup_bimanual_enabled,
    _general_pickup_bimanual_lift_enabled,
    use_task_recipe,
)
from robouse_rsi.config.prompt_sources import prompt_files, read_prompt, render_prompt
from robouse_rsi.config.prompts.roboprobe import task_recipe

DEFAULT_FILES = {
    name: f"robouse_rsi/methods/robo_probe/prompts/{name}.md"
    for name in (
        "joint",
        "eef",
        "press_by_number",
        "bimanual_lift",
        "bimanual",
        "bimanual_lift_recipe",
        "bimanual_recipe",
    )
}


def task_goal(
    *,
    instruction: str | None,
    task_name: str | None,
    env: Mapping[str, str],
    sources=None,
) -> str:
    files = prompt_files(sources, defaults=DEFAULT_FILES)
    goal = f"Goal: {instruction or ''}"
    if task_name == "press_by_number":
        goal += " " + read_prompt(files["press_by_number"]).strip()
    if task_name == "general_pickup" and _general_pickup_bimanual_lift_enabled(env):
        goal += " " + read_prompt(files["bimanual_lift"]).strip()
    elif task_name == "general_pickup" and _general_pickup_bimanual_enabled(env):
        goal += " " + read_prompt(files["bimanual"]).strip()
    if not task_name or not use_task_recipe(env):
        return goal
    recipe = task_recipe(task_name)
    if recipe is None:
        return goal
    _, text = recipe
    if task_name == "general_pickup" and _general_pickup_bimanual_lift_enabled(env):
        text = text.rstrip() + "\n\n" + read_prompt(files["bimanual_lift_recipe"]).strip()
    elif task_name == "general_pickup" and _general_pickup_bimanual_enabled(env):
        text = text.rstrip() + "\n\n" + read_prompt(files["bimanual_recipe"]).strip()
    return f"{goal}\n\nTASK RECIPE:\n{text.rstrip()}"


def joint_system(embodiment_docs=None, sources=None):
    files = prompt_files(sources, defaults=DEFAULT_FILES)
    prompt = render_prompt(files["joint"])
    if embodiment_docs and embodiment_docs.strip():
        prompt += "\n\nEmbodiment notes:\n" + embodiment_docs.strip()
    return prompt


def eef_system(embodiment_docs, max_llm_calls, sources=None):
    files = prompt_files(sources, defaults=DEFAULT_FILES)
    return render_prompt(files["eef"], {"max_llm_calls": max_llm_calls}) + (
        "\n\nEmbodiment notes:\n" + embodiment_docs.strip()
    )
