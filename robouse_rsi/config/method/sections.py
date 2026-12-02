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

# These select execution protocols, not reference methods. All method-specific
# policies, prompts, selectors and learning hooks remain in the experiment.
RUNNERS = {
    "agent": ("agent", ["agent"], "--config"),
    "icl": ("icl", ["launch"], "--config"),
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
        "window_supervision": "robouse_rsi.orchestration.workflows.window_supervision:WindowSupervisionWorkflow",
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


def lower(config, *, base, kind=None):
    """Lower one declaration, retaining nulls until the ordinary inheritance merge."""
    unknown = set(config) - FIELDS
    if unknown:
        raise ValueError(f"Unknown experiment fields: {sorted(unknown)}")
    version = config.get("schema_version", 2)
    if type(version) is not int or version != 2:
        raise ValueError("Experiment schema_version must be 2")
    result = {"schema_version": 1}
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
            kind, command, config_option = RUNNERS[runner_name]
            runtime.update(kind=kind, command=list(command), config_option=config_option)
        if "config" in runner_settings:
            runtime["config_file"] = str(document_path(runner_settings.pop("config"), base))
        if runner_settings:
            runtime["arguments"] = runner_settings
    for key in ("environment", "model"):
        if key in config:
            runtime[key] = config[key]
    if runtime:
        result["runtime"] = runtime
    kind = runtime.get("kind", kind)
    if "agent" in config:
        agent_settings = config["agent"]
        if agent_settings is None:
            result["agent"] = None
        elif isinstance(agent_settings, dict):
            if "policy" in agent_settings:
                raise ValueError("agent: put policy parameters directly in the section")
            agent_fields = {"role", "kind", "factory", "settings"}
            result["agent"] = {
                key: value for key, value in agent_settings.items() if key in agent_fields
            }
            policy = {
                key: value for key, value in agent_settings.items() if key not in agent_fields
            }
            if policy:
                result["agent"]["policy"] = policy
        else:
            raise ValueError("agent must be a mapping or null")
    components = {}
    for name in ("workflow", "memory", "execution", "verification", "learning"):
        if name not in config:
            continue
        component = _component(name, config[name])
        # ICL's launcher options are an internal transport envelope. Expose the
        # actual policy arguments directly, while keeping prompt documents separate.
        if name == "execution" and kind == "icl" and component and "settings" in component:
            settings = component["settings"]
            component["settings"] = {"options": settings}
            if "prompt_files" in settings:
                component["settings"]["prompt_files"] = settings.pop("prompt_files")
        components[name] = component
    if components:
        result["components"] = components
    if "context" in config:
        context_settings = config["context"]
        if context_settings is None:
            context_builder = None
        else:
            if not isinstance(context_settings, dict):
                raise ValueError("context must be a mapping or null")
            context_settings = deepcopy(context_settings)
            factory = context_settings.pop("factory", None)
            if not isinstance(factory, str):
                raise ValueError("context requires a ContextBuilder factory")
            context_builder = {"factory": factory, "settings": context_settings}
        execution = result.setdefault("components", {}).setdefault("execution", {})
        execution.setdefault("settings", {})["context_builder"] = context_builder
    if "assembly" in config:
        result["assembly"] = config["assembly"]
    return result


def apply_runtime(config, runtime, *, kind):
    """Project task/model overrides onto each supported execution protocol."""
    environment = runtime.get("environment")
    if environment is not None:
        if not isinstance(environment, dict):
            raise ValueError("environment must be a mapping")
        environment_overrides = deepcopy(environment)
        if kind == "agent":
            environment_service = config.get("services", {}).get("environment", {})
            if environment_service.get("adapter") != "benchmark":
                raise ValueError("environment overrides require the benchmark service adapter")
            benchmark_settings = environment_service.setdefault("settings", {})
            if "name" in environment_overrides:
                benchmark_settings["name"] = environment_overrides.pop("name")
            benchmark_settings.setdefault("settings", {}).update(environment_overrides)
        elif kind == "icl":
            if set(environment_overrides) - {"task", "seed", "layout", "data_root"}:
                raise ValueError("ICL environment supports task, seed, layout and data_root")
            if "task" in environment_overrides:
                config["arguments"] = [environment_overrides.pop("task")]
            config.setdefault("options", {}).update(environment_overrides)
        else:
            raise ValueError(f"{kind}: configure environment options in runner or its config file")
    model = runtime.get("model")
    if model is not None:
        if not isinstance(model, str) or not model:
            raise ValueError("model must be a nonempty model name")
        if kind == "agent":
            model_service = config.get("services", {}).get("model")
            if model_service is None:
                raise ValueError("model requires a service named model")
            model_service.setdefault("settings", {})["model"] = model
        elif kind == "native_policy":
            config["model"] = model
        else:
            raise ValueError(f"{kind}: configure named model services in the runner config file")
    command = list(runtime["command"])
    arguments = runtime.get("arguments", {})
    if not isinstance(arguments, dict):
        raise ValueError("runner arguments must be a mapping")
    for name, value in arguments.items():
        if not isinstance(name, str) or not name or name.startswith("-"):
            raise ValueError("runner argument names must not include leading dashes")
        flag = "--" + (name if name == "enable_cameras" else name.replace("_", "-"))
        if value is True:
            command.append(flag)
        elif value is not False and value is not None:
            if not isinstance(value, (str, int, float)):
                raise ValueError(f"runner.{name} must be a scalar")
            command.extend((flag, str(value)))
    return command
