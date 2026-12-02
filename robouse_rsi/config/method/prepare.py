"""Prepare a resolved recipe for its selected runner."""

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
    if not {"kind", "command", "config_option", "config_file"} <= runtime.keys():
        raise ValueError("A runnable method needs kind, command, config_option and config_file")
    kind = runtime["kind"]
    if kind not in {"agent", "icl", "motion", "native_policy", "window_supervision"}:
        raise ValueError(f"Unsupported runtime kind: {kind}")
    command = runtime["command"]
    if not isinstance(command, list) or not command or not all(isinstance(s, str) for s in command):
        raise ValueError("runtime.command must be a nonempty argument list")
    if not isinstance(runtime["config_option"], str) or not runtime["config_option"].startswith(
        "--"
    ):
        raise ValueError("runtime.config_option must name a CLI option")
    source = Path(runtime["config_file"])
    config = resolve_prompt_paths(load_mapping(source), base=source.parent)
    from robouse_rsi.config.method.sections import apply_runtime

    command = apply_runtime(config, runtime, kind=kind)
    # The prepared file may live elsewhere; retain venv paths without following symlinks.
    fields = ("python", "cwd") if kind == "icl" else ("policy_python", "sam3_checkpoint")
    for key in fields:
        value = config.get(key)
        if isinstance(value, str) and value and not Path(value).expanduser().is_absolute():
            if key != "python" or "/" in value:
                config[key] = os.path.abspath(source.parent / value)
    components = recipe.get("components", {})
    if "assembly" in recipe:
        from robouse_rsi.config.assembly import validate_assembly

        if kind != "agent":
            raise ValueError(f"{kind} does not expose the agent assembly interface")
        validate_assembly(recipe["assembly"])
        config["assembly"] = deepcopy(recipe["assembly"])
    for name in ("execution", "verification"):
        if name not in components:
            continue
        spec = components[name]
        if "factory" in spec:
            config = load_factory(spec["factory"])(deepcopy(config), **spec.get("settings", {}))
            if not isinstance(config, dict):
                raise TypeError(f"{name} configuration hook must return an object")
        else:
            config = merge(config, spec.get("settings", {}))
    if kind == "icl" and "prompt_files" in config:
        import json

        config.setdefault("options", {})["prompt_files"] = json.dumps(config.pop("prompt_files"))
    if "agent" in recipe:
        if kind != "agent":
            raise ValueError(f"{kind} does not expose the agent configuration interface")
        config["agent"] = merge(config.get("agent", {}), recipe["agent"])
    if "workflow" in components:
        spec = components["workflow"]
        if kind not in {"agent", "native_policy", "window_supervision"}:
            raise ValueError(f"{kind} does not expose a configurable workflow")
        if "factory" not in spec:
            raise ValueError("workflow requires a factory")
        config["method"] = {"name": spec["factory"], "settings": spec.get("settings", {})}
    if "memory" in components:
        memory = components["memory"]
        for field in ("experience", "knowledge"):
            if field not in memory:
                continue
            if kind != "agent":
                raise ValueError(f"{kind} does not expose the {field} configuration interface")
            config[field] = merge(config.get(field, {}), memory[field])
    if "memory" in components and set(components["memory"]) & {"factory", "settings"}:
        spec = {
            k: components["memory"][k] for k in ("factory", "settings") if k in components["memory"]
        }
        from robouse_rsi.config.memory_selection import validate_selector

        validate_selector(
            {"selector": spec},
            protocol={"icl": "trajectory", "motion": "indices"}.get(kind, "memory"),
        )
        if kind == "agent":
            config["memory"] = {"selector": spec}
        elif kind == "icl":
            import json

            config.setdefault("options", {})["memory_selector"] = json.dumps(spec)
        elif kind == "motion":
            config["memory_selector"] = spec
        else:
            raise ValueError(f"{kind} does not expose the trajectory memory interface")
    prepared = PreparedMethod(kind, tuple(command), runtime["config_option"], config)
    if "learning" in components:
        spec = components["learning"]
        if "factory" not in spec:
            raise ValueError("learning requires a configuration hook")
        prepared = load_factory(spec["factory"])(prepared, **spec.get("settings", {}))
        if not isinstance(prepared, PreparedMethod):
            raise TypeError("Learning hook must return PreparedMethod")
    return replace(prepared, composition=composition)
