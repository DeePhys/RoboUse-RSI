"""Resolve explicit stage configs and validate campaign structure without execution."""

import re
from copy import deepcopy
from pathlib import Path

from robouse_rsi.config.documents import load_mapping
from robouse_rsi.config.experiment import validate_experiment


def merge_config(base, override):
    result = deepcopy(base)
    for key, value in override.items():
        result[key] = (
            merge_config(result[key], value)
            if isinstance(value, dict) and isinstance(result.get(key), dict)
            else deepcopy(value)
        )
    return result


def load_campaign(path):
    config = load_mapping(path)
    for stage in config.get("stages", []):
        if "config_file" in stage:
            if "config" in stage:
                raise ValueError("Choose config_file or config")
            source = Path(path).resolve().parent / stage.pop("config_file")
            stage["config"] = load_mapping(source)
        if "overrides" in stage:
            stage["config"] = merge_config(stage.get("config", {}), stage.pop("overrides"))
    validate_campaign(config)
    return config


def validate_campaign(config):
    if not isinstance(config, dict) or set(config) - {
        "method",
        "experiment",
        "knowledge",
        "stages",
    }:
        raise ValueError("Unknown campaign fields")
    validate_experiment(config.get("experiment", {}))
    knowledge = config.get("knowledge", {})
    if not isinstance(knowledge, dict):
        raise ValueError("knowledge must map names to protocols")

    def name(value):
        if not isinstance(value, str) or not re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9_-]{0,79}", value):
            raise ValueError("Campaign names must be short path-safe identifiers")

    for key, protocol in knowledge.items():
        name(key)
        name(protocol)  # Runtime resolves the selected provider registry.
    stages = config.get("stages")
    if not isinstance(stages, list) or not stages:
        raise ValueError("Campaign needs explicit stages")
    names, written, frozen = set(), set(), set()
    for stage in stages:
        if not isinstance(stage, dict):
            raise ValueError("Stage must be an object")
        name(stage.get("name"))
        if stage["name"] in names:
            raise ValueError("Duplicate stage name")
        names.add(stage["name"])
        if "freeze" in stage:
            key = stage["freeze"]
            if set(stage) != {"name", "freeze"} or key not in written or key in frozen:
                raise ValueError("Freeze once, after a producing stage")
            frozen.add(key)
            continue
        if set(stage) - {
            "name",
            "executor",
            "config",
            "reset",
            "attempts",
            "stop_on_success",
            "knowledge",
        }:
            raise ValueError("Unknown trial stage fields")
        if not isinstance(stage.get("executor"), str) or not isinstance(stage.get("config"), dict):
            raise ValueError("Trial needs executor and config")
        if not isinstance(stage.get("reset", {}), dict):
            raise ValueError("reset must be an object")
        if type(stage.get("attempts", 1)) is not int or stage.get("attempts", 1) < 1:
            raise ValueError("attempts must be positive")
        if type(stage.get("stop_on_success", False)) is not bool:
            raise ValueError("stop_on_success must be boolean")
        if "knowledge" in stage:
            binding = stage["knowledge"]
            if not isinstance(binding, dict) or set(binding) != {"name", "access"}:
                raise ValueError("Knowledge binding needs name and access")
            key, access = binding["name"], binding["access"]
            if key not in knowledge or access not in ("write", "read"):
                raise ValueError("Unknown knowledge binding")
            if access == "write":
                if key in frozen:
                    raise ValueError("Cannot modify frozen campaign knowledge")
                written.add(key)
            elif key not in frozen:
                raise ValueError("Evaluation requires an earlier freeze stage")
    return config
