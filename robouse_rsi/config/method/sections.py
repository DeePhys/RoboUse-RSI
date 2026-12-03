"""Translate experiment sections and runner aliases into the shared recipe format."""

from copy import deepcopy
from pathlib import Path

from robouse_rsi.utils.paths import package_resource

FIELDS = {
    "schema_version",
    "extends",
    "defaults",
    "runner",
    "environment",
    "model",
    "agent",
    "workflow",
    "memory",
    "context",
    "execution",
    "verification",
    "learning",
    "assembly",
}

# Runner name -> runtime kind, CLI command, configuration flag.
RUNNERS = {
    "agent": ("agent", ["agent"], "--config"),
    "icl": ("icl", ["launch"], "--config"),
    "launch": ("icl", ["launch"], "--config"),
    "motion": ("motion", ["evaluate", "motion"], "--manifest"),
    "python_cells": ("native_policy", ["pyrualean"], "--config"),
    "robot_cells": ("native_policy", ["hexashell"], "--config"),
    "supervised_policy": ("window_supervision", ["serve", "robodojo"], "--reviewer-config"),
}

COMPONENT_NAMES = {
    "workflow": {
        "sequential": "robouse_rsi.orchestration.workflows.agent:AgentWorkflow",
        "verified": "robouse_rsi.orchestration.workflows.verified_agent:VerifiedAgentWorkflow",
        "native_policy": "robouse_rsi.orchestration.workflows.native_policy:NativePolicyWorkflow",
        "window_supervision": (
            "robouse_rsi.orchestration.workflows.window_supervision:WindowSupervisionWorkflow"
        ),
    },
    "memory": {
        "full": "robouse_rsi.context.selection.trajectory:FullTrajectoryView",
        "recent": "robouse_rsi.context.selection.recent:RecentInteractionView",
    },
}


def document_path(value, base):
    if not isinstance(value, str) or not value:
        raise ValueError("Configuration source must be a nonempty path")
    path = Path(value).expanduser()
    if (
        len(path.parts) >= 2
        and path.parts[0] == "robouse_rsi"
        and path.parts[1] in {"config", "methods", "recipes"}
    ):
        return package_resource(f"robouse_rsi.{path.parts[1]}", *path.parts[2:])
    return (base / path).absolute()


def lower(config, *, base, kind=None):
    """Translate v2 sections into v1 runner fields, preserving nulls for inheritance."""
    unknown = set(config) - FIELDS
    if unknown:
        raise ValueError(f"Unknown experiment fields: {sorted(unknown)}")
    version = config.get("schema_version", 2)
    if type(version) is not int or version != 2:
        raise ValueError("Experiment schema_version must be 2")

    result = {"schema_version": 1}
    runtime = _runtime_section(config, base)
    if runtime:
        result["runtime"] = runtime
    kind = runtime.get("kind", kind)

    if "agent" in config:
        result["agent"] = _agent_section(config["agent"])

    components = {}
    for name in ("workflow", "memory", "execution", "verification", "learning"):
        if name in config:
            components[name] = _component(name, config[name])

    # ICL keeps prompt files beside its launcher options.
    execution = components.get("execution")
    if kind == "icl" and execution and "settings" in execution:
        settings = execution["settings"]
        launcher = {"options": settings}
        if "prompt_files" in settings:
            launcher["prompt_files"] = settings.pop("prompt_files")
        execution["settings"] = launcher

    if "context" in config:
        context_builder = _context_builder(config["context"])
        execution = components.setdefault("execution", {})
        execution.setdefault("settings", {})["context_builder"] = context_builder

    if components:
        result["components"] = components
    if "assembly" in config:
        result["assembly"] = config["assembly"]
    return result


def _runtime_section(config, base):
    runtime = {}
    if "runner" in config:
        runner_settings = config["runner"]
        if not isinstance(runner_settings, dict):
            raise ValueError("runner must be a mapping")
        runner_settings = deepcopy(runner_settings)

        if "name" in runner_settings:
            runner_name = runner_settings.pop("name")
            if not isinstance(runner_name, str) or runner_name not in RUNNERS:
                raise ValueError(f"Unknown runner {runner_name!r}; choose from {sorted(RUNNERS)}")
            runner_kind, command, config_option = RUNNERS[runner_name]
            runtime.update(
                kind=runner_kind,
                command=list(command),
                config_option=config_option,
            )

        if "config" in runner_settings:
            runtime["config_file"] = str(document_path(runner_settings.pop("config"), base))
        if runner_settings:
            runtime["arguments"] = runner_settings

    for key in ("environment", "model"):
        if key in config:
            runtime[key] = config[key]
    return runtime


def _agent_section(settings):
    if settings is None:
        return None
    if not isinstance(settings, dict):
        raise ValueError("agent must be a mapping or null")
    if "policy" in settings:
        raise ValueError("agent: put policy parameters directly in the section")

    agent_fields = {"role", "kind", "factory", "settings"}
    agent = {key: value for key, value in settings.items() if key in agent_fields}
    policy = {key: value for key, value in settings.items() if key not in agent_fields}
    if policy:
        agent["policy"] = policy
    return agent


def _context_builder(settings):
    if settings is None:
        return None
    if not isinstance(settings, dict):
        raise ValueError("context must be a mapping or null")
    parameters = deepcopy(settings)
    factory = parameters.pop("factory", None)
    if not isinstance(factory, str):
        raise ValueError("context requires a ContextBuilder factory")
    return {"factory": factory, "settings": parameters}


def _component(name, value):
    if value is None:
        return None
    if not isinstance(value, dict):
        raise ValueError(f"{name} must be a mapping or null")
    values = deepcopy(value)
    result = {}
    if "name" in values:
        alias = values.pop("name")
        if "factory" in values:
            raise ValueError(f"{name}: choose name or factory")
        choices = COMPONENT_NAMES.get(name, {})
        if not isinstance(alias, str) or alias not in choices:
            raise ValueError(f"Unknown {name} name {alias!r}; choose from {sorted(choices)}")
        result["factory"] = choices[alias]
    elif "factory" in values:
        result["factory"] = values.pop("factory")
    if name == "memory":
        for key in ("experience", "knowledge"):
            if key in values:
                result[key] = values.pop(key)
    if {"settings", "settings_files"} & values.keys():
        raise ValueError(f"{name}: put parameters directly in the section; use defaults for files")
    if values:
        result["settings"] = values
    return result
