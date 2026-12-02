import json
import os
from copy import deepcopy
from dataclasses import dataclass, field, replace
from pathlib import Path

from robouse_rsi.config.documents import load_mapping
from robouse_rsi.config.method.recipe import _load_method, merge
from robouse_rsi.config.prompt_sources import resolve_prompt_paths
from robouse_rsi.utils.plugins import load_factory


@dataclass(frozen=True)
class PreparedMethod:
    """Resolved runner command and configuration produced from a method recipe."""

    kind: str
    command: tuple[str, ...]
    config_option: str
    config: dict
    composition: dict | None = field(default=None, compare=False)


def prepare_method(path):
    """Resolve the recipe, validate its runner, and prepare paths relative to the source configuration."""
    from robouse_rsi.config.method.composition import compile_composition

    recipe, composition = compile_composition(_load_method(path))
    runtime = recipe.get("runtime", {})
    _validate_runtime(runtime)
    runtime_kind = runtime["kind"]
    config_path = Path(runtime["config_file"])
    config = resolve_prompt_paths(load_mapping(config_path), base=config_path.parent)
    from robouse_rsi.config.method.sections import apply_runtime

    command = apply_runtime(config, runtime, kind=runtime_kind)
    # The prepared file may live elsewhere; retain venv paths without following symlinks.
    path_fields = (
        ("python", "cwd") if runtime_kind == "icl" else ("policy_python", "sam3_checkpoint")
    )
    for key in path_fields:
        value = config.get(key)
        if isinstance(value, str) and value and not Path(value).expanduser().is_absolute():
            if key != "python" or "/" in value:
                config[key] = os.path.abspath(config_path.parent / value)
    components = recipe.get("components", {})
    if "assembly" in recipe:
        from robouse_rsi.config.assembly import validate_assembly

        if runtime_kind != "agent":
            raise ValueError(f"{runtime_kind} does not expose the agent assembly interface")
        validate_assembly(recipe["assembly"])
        config["assembly"] = deepcopy(recipe["assembly"])
    for component_name in ("execution", "verification"):
        if component_name not in components:
            continue
        component = components[component_name]
        if "factory" in component:
            configure = load_factory(component["factory"])
            config = configure(deepcopy(config), **component.get("settings", {}))
            if not isinstance(config, dict):
                raise TypeError(f"{component_name} configuration hook must return an object")
        else:
            config = merge(config, component.get("settings", {}))
    if runtime_kind == "icl" and "prompt_files" in config:
        config.setdefault("options", {})["prompt_files"] = json.dumps(config.pop("prompt_files"))
    if "agent" in recipe:
        if runtime_kind != "agent":
            raise ValueError(f"{runtime_kind} does not expose the agent configuration interface")
        config["agent"] = merge(config.get("agent", {}), recipe["agent"])
    if "workflow" in components:
        workflow = components["workflow"]
        if runtime_kind not in {"agent", "native_policy", "window_supervision"}:
            raise ValueError(f"{runtime_kind} does not expose a configurable workflow")
        if "factory" not in workflow:
            raise ValueError("workflow requires a factory")
        config["method"] = {"name": workflow["factory"], "settings": workflow.get("settings", {})}
    if "memory" in components:
        _apply_memory_config(config, components["memory"], runtime_kind=runtime_kind)
    prepared = PreparedMethod(runtime_kind, tuple(command), runtime["config_option"], config)
    if "learning" in components:
        learning = components["learning"]
        if "factory" not in learning:
            raise ValueError("learning requires a configuration hook")
        configure_learning = load_factory(learning["factory"])
        prepared = configure_learning(prepared, **learning.get("settings", {}))
        if not isinstance(prepared, PreparedMethod):
            raise TypeError("Learning hook must return PreparedMethod")
    return replace(prepared, composition=composition)


def _validate_runtime(runtime):
    if not {"kind", "command", "config_option", "config_file"} <= runtime.keys():
        raise ValueError("A runnable method needs kind, command, config_option and config_file")
    runtime_kind = runtime["kind"]
    if runtime_kind not in {"agent", "icl", "motion", "native_policy", "window_supervision"}:
        raise ValueError(f"Unsupported runtime kind: {runtime_kind}")
    command = runtime["command"]
    if (
        not isinstance(command, list)
        or not command
        or not all(isinstance(argument, str) for argument in command)
    ):
        raise ValueError("runtime.command must be a nonempty argument list")
    config_option = runtime["config_option"]
    if not isinstance(config_option, str) or not config_option.startswith("--"):
        raise ValueError("runtime.config_option must name a CLI option")


def _apply_memory_config(config, memory, *, runtime_kind):
    for section_name in ("experience", "knowledge"):
        if section_name not in memory:
            continue
        if runtime_kind != "agent":
            raise ValueError(
                f"{runtime_kind} does not expose the {section_name} configuration interface"
            )
        config[section_name] = merge(config.get(section_name, {}), memory[section_name])

    selector = {key: memory[key] for key in ("factory", "settings") if key in memory}
    if not selector:
        return
    from robouse_rsi.config.memory_selection import validate_selector

    validate_selector(
        {"selector": selector},
        protocol={"icl": "trajectory", "motion": "indices"}.get(runtime_kind, "memory"),
    )
    if runtime_kind == "agent":
        config["memory"] = {"selector": selector}
    elif runtime_kind == "icl":
        config.setdefault("options", {})["memory_selector"] = json.dumps(selector)
    elif runtime_kind == "motion":
        config["memory_selector"] = selector
    else:
        raise ValueError(f"{runtime_kind} does not expose the trajectory memory interface")
