import os
from copy import deepcopy
from pathlib import Path

from robouse_rsi.config.documents import load_mapping
from robouse_rsi.config.prompt_sources import resolve_prompt_paths

COMPONENTS = frozenset({"workflow", "memory", "execution", "verification", "learning"})
RECIPE_FIELDS = frozenset(
    {"schema_version", "runtime", "agent", "components", "assembly", "composition"}
)


def _omit_empty_sections(config):
    """Omit null recipe slots, preserving null values inside backend settings."""
    for name in ("runtime", "assembly", "agent", "components"):
        if name in config and config[name] is None:
            config.pop(name)
    for name, spec in list(config.get("components", {}).items()):
        if spec is None:
            del config["components"][name]
        elif isinstance(spec, dict):
            for key in ("factory", "settings", "experience", "knowledge"):
                if key in spec and spec[key] is None:
                    spec.pop(key)
    agent = config.get("agent")
    if isinstance(agent, dict):
        for key in ("role", "kind", "policy"):
            if key in agent and agent[key] is None:
                agent.pop(key)
    assembly = config.get("assembly")
    if isinstance(assembly, dict) and assembly.get("settings") is None:
        assembly.pop("settings", None)
    return config


def merge(base, override, *, remove_null=True):
    """Objects merge, lists replace, and null removes an inherited setting."""
    result = deepcopy(base)
    for key, value in override.items():
        if value is None and remove_null:
            result.pop(key, None)
        elif isinstance(value, dict) and isinstance(result.get(key), dict):
            result[key] = merge(result[key], value, remove_null=remove_null)
        else:
            result[key] = deepcopy(value)
    return result


def load_method(path):
    """Return the resolved legacy-compatible recipe, independent of its source format."""
    from robouse_rsi.config.method.composition import compile_composition

    return compile_composition(_load_method(path))[0]


def _load_method(path, *, _parents=(), _kind=None, _base=None):
    path = Path(path).absolute()
    identity = path.resolve()
    if identity in _parents:
        raise ValueError("Method template inheritance contains a cycle")
    config = resolve_prompt_paths(load_mapping(path), base=path.parent)
    composition = None
    if config.get("schema_version") == 3:
        from robouse_rsi.config.method.composition import declaration, with_component_file

        config, composition = declaration(with_component_file(config, path.parent))
    from robouse_rsi.config.method.sections import RUNNERS, document_path, lower

    parent = config.pop("extends", None)
    base = deepcopy(_base or {})
    if parent is not None:
        if not isinstance(parent, str) or not parent:
            raise ValueError("extends must name a template file")
        parent_config = _load_method(
            document_path(parent, path.parent), _parents=(*_parents, identity), _kind=_kind
        )
        base = merge(base, parent_config)
    runtime_kind = base.get("runtime", {}).get("kind", _kind)
    runner = config.get("runner")
    if isinstance(runner, dict) and isinstance(runner.get("name"), str):
        runtime_kind = RUNNERS.get(runner["name"], (runtime_kind,))[0]
    default_files = config.pop("defaults", [])
    if not isinstance(default_files, list):
        raise ValueError("defaults must be a list of configuration files")
    for default_file in default_files:
        base = _load_method(
            document_path(default_file, path.parent),
            _parents=(*_parents, identity),
            _kind=runtime_kind,
            _base=base,
        )
    if not isinstance(runner, dict) or "name" not in runner:
        runtime_kind = base.get("runtime", {}).get("kind", runtime_kind)
    if config.get("schema_version") == 2 or set(config) & {
        "runner",
        "environment",
        "model",
        *COMPONENTS,
    }:
        config = lower(config, base=path.parent, kind=runtime_kind)
    if composition is not None:
        config["composition"] = composition
    unknown_fields = set(config) - (RECIPE_FIELDS | {"extends"})
    if unknown_fields:
        raise ValueError(f"Unknown method recipe fields: {sorted(unknown_fields)}")
    # Read each component's documents where declared, before inheriting settings.
    # Runtime backends still validate their own keys and combinations.
    _load_component_settings(config, path.parent)
    overrides = None
    if "composition" in base or composition is not None:
        inline_overrides = {
            key: value
            for key, value in config.items()
            if key in {"agent", "components", "assembly"}
        }
        inherited_overrides = base.get("composition", {}).get("overrides", {})
        overrides = merge(inherited_overrides, inline_overrides, remove_null=False)
    if base:
        config = merge(base, config)
    if overrides:
        config.setdefault("composition", {})["overrides"] = overrides
    config = _omit_empty_sections(config)
    _validate_recipe(config)

    # Resolve only paths owned by the recipe. Native resources keep their loader's semantics.
    runtime = config.get("runtime")
    if runtime is not None and "config_file" in runtime:
        runtime["config_file"] = os.path.abspath(path.parent / runtime["config_file"])
    return config


def _load_component_settings(config, directory):
    declarations = config.get("components")
    declarations = {} if declarations is None else declarations
    if not isinstance(declarations, dict):
        raise ValueError("Method components must be an object")
    if set(declarations) - COMPONENTS:
        raise ValueError(f"Unknown method component; choose from {sorted(COMPONENTS)}")
    for component_name, component in declarations.items():
        if not isinstance(component, dict) or "settings_files" not in component:
            continue
        settings_files = component.pop("settings_files")
        if settings_files is None:
            continue
        if not isinstance(settings_files, list) or not all(
            isinstance(source, str) and source for source in settings_files
        ):
            raise ValueError(f"{component_name}.settings_files must be a list of paths")
        file_settings = {}
        for settings_file in settings_files:
            fragment_path = directory / settings_file
            document = resolve_prompt_paths(load_mapping(fragment_path), base=fragment_path.parent)
            file_settings = merge(file_settings, document, remove_null=False)
        inline_settings = component.get("settings", {})
        if inline_settings is None:
            inline_settings = {}
        if not isinstance(inline_settings, dict):
            raise ValueError(f"{component_name}.settings must be an object")
        component["settings"] = merge(file_settings, inline_settings, remove_null=False)


def _validate_recipe(config):
    if "agent" in config and (
        not isinstance(config["agent"], dict)
        or set(config["agent"]) - {"role", "kind", "policy", "factory", "settings"}
    ):
        raise ValueError("agent requires role, kind and/or policy settings")
    agent = config.get("agent", {})
    if "policy" in agent and not isinstance(agent["policy"], dict):
        raise ValueError("agent.policy must be an object")
    if any(
        not isinstance(agent[key], str) or not agent[key]
        for key in ("role", "kind")
        if key in agent
    ):
        raise ValueError("agent.role and agent.kind must be nonempty strings")
    if type(config.get("schema_version")) is not int or config["schema_version"] != 1:
        raise ValueError("Method schema_version must be 1")
    components = config.get("components", {})
    if not isinstance(components, dict) or set(components) - COMPONENTS:
        raise ValueError(f"Unknown method component; choose from {sorted(COMPONENTS)}")
    for name, spec in components.items():
        allowed = {"factory", "settings"} | (
            {"experience", "knowledge"} if name == "memory" else set()
        )
        if not isinstance(spec, dict) or set(spec) - allowed:
            raise ValueError(f"{name} requires factory and/or settings")
        if not isinstance(spec.get("settings", {}), dict):
            raise ValueError(f"{name}.settings must be an object")
        if "factory" in spec and not isinstance(spec["factory"], str):
            raise ValueError(f"{name}.factory must name a Python factory")
        if "experience" in spec and not isinstance(spec["experience"], dict):
            raise ValueError("memory.experience must be an object")
        if "knowledge" in spec and not isinstance(spec["knowledge"], dict):
            raise ValueError("memory.knowledge must be an object")
    runtime = config.get("runtime")
    if runtime is not None:
        if not isinstance(runtime, dict) or set(runtime) - {
            "kind",
            "command",
            "config_option",
            "config_file",
            "arguments",
            "environment",
            "model",
        }:
            raise ValueError("Invalid runtime description")
