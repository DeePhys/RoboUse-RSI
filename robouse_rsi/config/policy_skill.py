"""Validate policy-backed skill settings before service startup."""

from robouse_rsi.evaluation.detection.grasp_stop import LiftGraspStop


def validate_skill(definition, policies):
    allowed = {
        "name",
        "description",
        "policy",
        "max_chunks",
        "max_steps",
        "check_every",
        "stop",
        "default_chunks",
        "stop_parameters",
    }
    if set(definition) - allowed:
        raise ValueError("Unknown policy skill settings")
    if definition["policy"] not in policies:
        raise ValueError("Skill policy is not configured")
    for key, default in (("max_chunks", 8), ("max_steps", 1000)):
        if type(definition.get(key, default)) is not int or definition.get(key, default) < 1:
            raise ValueError(f"{key} must be positive")
    if definition.get("check_every", "action") not in ("action", "chunk"):
        raise ValueError("check_every must be action or chunk")
    default_chunks = definition.get("default_chunks", definition.get("max_chunks", 8))
    if type(default_chunks) is not int or not 1 <= default_chunks <= definition.get(
        "max_chunks", 8
    ):
        raise ValueError("default_chunks must fit within max_chunks")
    if definition.get("stop") is not None:
        LiftGraspStop.validate_settings(**definition["stop"])
    overrides = definition.get("stop_parameters", {})
    if not isinstance(overrides, dict) or set(overrides.values()) - {
        "descent",
        "lift",
        "closed",
        "opened",
    }:
        raise ValueError("Unknown grasp stopping parameter")
    if set(overrides) & {"prompt", "max_chunks"}:
        raise ValueError("Stopping parameters cannot replace skill arguments")
    if overrides and definition.get("stop") is None:
        raise ValueError("Stopping parameter overrides require a grasp stop")
