"""Load runner configuration, apply environment and model overrides, and build its CLI arguments."""

import os
from copy import deepcopy
from pathlib import Path

from robouse_rsi.config.documents import load_mapping, resolve_document_paths

REQUIRED_RUNTIME_FIELDS = {"kind", "command", "config_option", "config_file"}
RUNTIME_FIELDS = REQUIRED_RUNTIME_FIELDS | {"arguments", "environment", "model"}


def prepare_runner(runtime):
    """Return the runner's command and config with paths relative to its own config file."""
    _validate_runtime(runtime)
    runtime_kind = runtime["kind"]
    config_path = Path(runtime["config_file"])
    config = resolve_document_paths(load_mapping(config_path), base=config_path.parent)
    command = apply_runtime(config, runtime, kind=runtime_kind)

    # The prepared file may live elsewhere; retain venv paths without following symlinks.
    if runtime_kind == "icl":
        path_fields = ("python", "cwd")
    else:
        path_fields = ("policy_python", "sam3_checkpoint")

    for key in path_fields:
        value = config.get(key)
        if not isinstance(value, str) or not value or Path(value).expanduser().is_absolute():
            continue
        if key == "python" and "/" not in value:
            continue  # Bare executable names are resolved on PATH.
        config[key] = os.path.abspath(config_path.parent / value)
    return command, config


def _validate_runtime(runtime):
    if REQUIRED_RUNTIME_FIELDS - runtime.keys():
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


def apply_runtime(config, runtime, *, kind):
    """Project task/model overrides onto each supported execution protocol."""
    if runtime.get("environment") is not None:
        _apply_environment(config, runtime["environment"], kind)
    if runtime.get("model") is not None:
        _apply_model(config, runtime["model"], kind)
    return _runner_command(runtime)


def _apply_environment(config, environment, kind):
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


def _apply_model(config, model, kind):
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


def _runner_command(runtime):
    command = list(runtime["command"])
    arguments = runtime.get("arguments", {})
    if not isinstance(arguments, dict):
        raise ValueError("runner arguments must be a mapping")

    for name, value in arguments.items():
        if not isinstance(name, str) or not name or name.startswith("-"):
            raise ValueError("runner argument names must not include leading dashes")
        flag_name = name if name == "enable_cameras" else name.replace("_", "-")
        flag = f"--{flag_name}"
        if value is True:
            command.append(flag)
        elif value is not False and value is not None:
            if not isinstance(value, (str, int, float)):
                raise ValueError(f"runner.{name} must be a scalar")
            command.extend((flag, str(value)))
    return command
