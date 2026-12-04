"""Read method declarations and resolve file-relative settings and inheritance."""

import os
from pathlib import Path

from robouse_rsi.config.documents import load_mapping, resolve_document_paths
from robouse_rsi.config.method.composition import (
    compile_composition,
    declaration,
    with_component_file,
)
from robouse_rsi.config.method.inheritance import merge, merge_recipe_layer
from robouse_rsi.config.method.runner import RUNTIME_FIELDS
from robouse_rsi.config.method.sections import RUNNERS, document_path, lower

COMPONENTS = frozenset({"workflow", "memory", "execution", "verification", "learning"})
EXPERIMENT_SECTIONS = COMPONENTS | {"runner", "environment", "model"}
RECIPE_FIELDS = frozenset(
    {"schema_version", "runtime", "agent", "components", "assembly", "composition"}
)


def load_method(path: str | Path) -> dict:
    """Read a method and return its resolved runner and component settings."""
    recipe, _ = resolve_method(path)
    return recipe


def resolve_method(path: str | Path) -> tuple[dict, dict | None]:
    """Return the resolved recipe and its optional map of named components to roles."""
    recipe = _read_recipe(Path(path).absolute())
    return compile_composition(recipe)


def _read_recipe(path, *, ancestors=(), inherited=None, runner_kind=None):
    """Resolve one file in precedence order: parent template, defaults, then local fields."""
    identity = path.resolve()
    if identity in ancestors:
        raise ValueError("Method template inheritance contains a cycle")

    directory = path.parent
    local = resolve_document_paths(load_mapping(path), base=directory)
    composition = None
    if local.get("schema_version") == 3:
        local = with_component_file(local, directory)
        local, composition = declaration(local)

    inherited, runner_kind = _read_inherited_layers(
        local,
        directory,
        ancestors=(*ancestors, identity),
        inherited=inherited,
        runner_kind=runner_kind,
    )
    if local.get("schema_version") == 2 or local.keys() & EXPERIMENT_SECTIONS:
        local = lower(local, base=directory, kind=runner_kind)

    unknown_fields = local.keys() - RECIPE_FIELDS
    if unknown_fields:
        raise ValueError(f"Unknown method recipe fields: {sorted(unknown_fields)}")

    _load_component_settings(local, directory)
    recipe = merge_recipe_layer(inherited, local, composition)
    _validate_recipe(recipe)

    # The runner config belongs to its declaring file, even if a child later inherits it.
    runtime = recipe.get("runtime")
    if runtime is not None and "config_file" in runtime:
        runtime["config_file"] = os.path.abspath(directory / runtime["config_file"])
    return recipe


def _read_inherited_layers(local, directory, *, ancestors, inherited, runner_kind):
    """Consume extends and defaults, applying each file to the accumulated settings."""
    base = inherited if inherited is not None else {}
    parent = local.pop("extends", None)
    if parent is not None:
        if not isinstance(parent, str) or not parent:
            raise ValueError("extends must name a template file")
        template = _read_recipe(
            document_path(parent, directory), ancestors=ancestors, runner_kind=runner_kind
        )
        base = merge(base, template)

    # Defaults use the local runner when interpreting sections such as ICL execution.
    runner_kind = base.get("runtime", {}).get("kind", runner_kind)
    runner = local.get("runner")
    has_runner_name = isinstance(runner, dict) and "name" in runner
    if has_runner_name and isinstance(runner["name"], str) and runner["name"] in RUNNERS:
        runner_kind, _, _ = RUNNERS[runner["name"]]

    defaults = local.pop("defaults", [])
    if not isinstance(defaults, list):
        raise ValueError("defaults must be a list of configuration files")
    for source in defaults:
        base = _read_recipe(
            document_path(source, directory),
            ancestors=ancestors,
            inherited=base,
            runner_kind=runner_kind,
        )
    if not has_runner_name:
        runner_kind = base.get("runtime", {}).get("kind", runner_kind)
    return base, runner_kind


def _load_component_settings(config, directory):
    """Apply settings files in declaration order, then overlay inline component settings."""
    declarations = config.get("components")
    if declarations is None:
        return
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
            document = resolve_document_paths(
                load_mapping(fragment_path), base=fragment_path.parent
            )
            file_settings = merge(file_settings, document, remove_null=False)

        inline_settings = component.get("settings", {})
        if inline_settings is None:
            inline_settings = {}
        if not isinstance(inline_settings, dict):
            raise ValueError(f"{component_name}.settings must be an object")
        component["settings"] = merge(file_settings, inline_settings, remove_null=False)


def _validate_recipe(config):
    agent = config.get("agent", {})
    agent_fields = {"role", "kind", "policy", "factory", "settings"}
    if not isinstance(agent, dict) or agent.keys() - agent_fields:
        raise ValueError("agent requires role, kind and/or policy settings")
    if "policy" in agent and not isinstance(agent["policy"], dict):
        raise ValueError("agent.policy must be an object")
    for key in ("role", "kind"):
        if key in agent and (not isinstance(agent[key], str) or not agent[key]):
            raise ValueError("agent.role and agent.kind must be nonempty strings")

    version = config.get("schema_version")
    if type(version) is not int or version != 1:
        raise ValueError("Method schema_version must be 1")

    components = config.get("components", {})
    if not isinstance(components, dict) or set(components) - COMPONENTS:
        raise ValueError(f"Unknown method component; choose from {sorted(COMPONENTS)}")
    for name, spec in components.items():
        allowed = {"factory", "settings"}
        if name == "memory":
            allowed.update(("experience", "knowledge"))
        if not isinstance(spec, dict) or set(spec) - allowed:
            raise ValueError(f"{name} requires factory and/or settings")
        if not isinstance(spec.get("settings", {}), dict):
            raise ValueError(f"{name}.settings must be an object")
        if "factory" in spec and not isinstance(spec["factory"], str):
            raise ValueError(f"{name}.factory must name a Python factory")
        for section in ("experience", "knowledge"):
            if section in spec and not isinstance(spec[section], dict):
                raise ValueError(f"memory.{section} must be an object")

    runtime = config.get("runtime")
    if runtime is not None and (not isinstance(runtime, dict) or runtime.keys() - RUNTIME_FIELDS):
        raise ValueError("Invalid runtime description")
