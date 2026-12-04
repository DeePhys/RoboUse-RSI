"""Prepare executable method configurations from resolved recipes."""

import json
from copy import deepcopy
from dataclasses import dataclass, field, replace
from pathlib import Path

from robouse_rsi.config.method.inheritance import merge
from robouse_rsi.config.method.recipe import resolve_method
from robouse_rsi.config.method.runner import prepare_runner
from robouse_rsi.utils.plugins import load_factory


@dataclass(frozen=True)
class PreparedMethod:
    """Resolved runner command and configuration produced from a method recipe."""

    kind: str
    command: tuple[str, ...]
    config_option: str
    config: dict
    composition: dict | None = field(default=None, compare=False)


def prepare_method(path: str | Path) -> PreparedMethod:
    """Apply a resolved method's components to its runner and return the launch configuration."""
    recipe, composition = resolve_method(path)
    runtime = recipe.get("runtime", {})
    command, config = prepare_runner(runtime)
    kind = runtime["kind"]
    components = recipe.get("components", {})

    if "assembly" in recipe:
        if kind != "agent":
            raise ValueError(f"{kind} does not expose the agent assembly interface")
        from robouse_rsi.config.orchestration.assembly import validate_assembly

        validate_assembly(recipe["assembly"])
        config["assembly"] = deepcopy(recipe["assembly"])

    config = _apply_configuration_hooks(config, components)
    if kind == "icl" and "prompt_files" in config:
        options = config.setdefault("options", {})
        options["prompt_files"] = json.dumps(config.pop("prompt_files"))

    if "agent" in recipe:
        if kind != "agent":
            raise ValueError(f"{kind} does not expose the agent configuration interface")
        config["agent"] = merge(config.get("agent", {}), recipe["agent"])

    if "workflow" in components:
        config["method"] = _workflow_config(components["workflow"], kind)
    if "memory" in components:
        _apply_memory_config(config, components["memory"], runtime_kind=kind)

    prepared = PreparedMethod(
        kind=kind,
        command=tuple(command),
        config_option=runtime["config_option"],
        config=config,
    )
    if "learning" in components:
        prepared = _apply_learning_hook(prepared, components["learning"])
    return replace(prepared, composition=composition)


def _apply_configuration_hooks(config, components):
    """Apply execution before verification so each hook sees the preceding result."""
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
    return config


def _workflow_config(workflow, runtime_kind):
    if runtime_kind not in {"agent", "native_policy", "window_supervision"}:
        raise ValueError(f"{runtime_kind} does not expose a configurable workflow")
    if "factory" not in workflow:
        raise ValueError("workflow requires a factory")
    return {"name": workflow["factory"], "settings": workflow.get("settings", {})}


def _apply_learning_hook(prepared, learning):
    if "factory" not in learning:
        raise ValueError("learning requires a configuration hook")
    configure = load_factory(learning["factory"])
    result = configure(prepared, **learning.get("settings", {}))
    if not isinstance(result, PreparedMethod):
        raise TypeError("Learning hook must return PreparedMethod")
    return result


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
    from robouse_rsi.config.context.selection import validate_selector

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
