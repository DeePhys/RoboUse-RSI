import re
from copy import deepcopy
from pathlib import Path

from robouse_rsi.config.documents import load_mapping
from robouse_rsi.config.evaluation.experiment import validate_experiment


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

    def validate_name(value):
        if not isinstance(value, str) or not re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9_-]{0,79}", value):
            raise ValueError("Campaign names must be short path-safe identifiers")

    for knowledge_name, protocol in knowledge.items():
        validate_name(knowledge_name)
        validate_name(protocol)  # Runtime resolves the selected provider registry.
    stages = config.get("stages")
    if not isinstance(stages, list) or not stages:
        raise ValueError("Campaign needs explicit stages")
    stage_names = set()
    written_knowledge = set()
    frozen_knowledge = set()
    for stage in stages:
        if not isinstance(stage, dict):
            raise ValueError("Stage must be an object")
        validate_name(stage.get("name"))
        if stage["name"] in stage_names:
            raise ValueError("Duplicate stage name")
        stage_names.add(stage["name"])
        if "freeze" in stage:
            knowledge_name = stage["freeze"]
            if (
                set(stage) != {"name", "freeze"}
                or knowledge_name not in written_knowledge
                or knowledge_name in frozen_knowledge
            ):
                raise ValueError("Freeze once, after a producing stage")
            frozen_knowledge.add(knowledge_name)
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
            knowledge_name, access = binding["name"], binding["access"]
            if knowledge_name not in knowledge or access not in ("write", "read"):
                raise ValueError("Unknown knowledge binding")
            if access == "write":
                if knowledge_name in frozen_knowledge:
                    raise ValueError("Cannot modify frozen campaign knowledge")
                written_knowledge.add(knowledge_name)
            elif knowledge_name not in frozen_knowledge:
                raise ValueError("Evaluation requires an earlier freeze stage")
    return config
