"""Configuration for optional plan, verification and recovery control."""

import math
from copy import deepcopy

from robouse_rsi.config.prompt_sources import instructions_from_file, read_prompt

TOOL_NAMES = {
    "create": "plan.create",
    "mode": "plan.mode",
    "tool": "plan.tool",
    "perceive": "perception.inspect",
}
LEGACY_TOOL_NAMES = {
    "create": "emerge.plan",
    "mode": "emerge.mode",
    "tool": "emerge.tool",
    "perceive": "emerge.perceive",
}


def control_settings(values):
    """Validate before services start. Omitted context leaves memory selection alone."""
    if not isinstance(values, dict) or set(values) - {
        "plan",
        "checks",
        "recovery",
        "context",
        "perception",
        "tool_names",
        "record_name",
    }:
        raise ValueError("Unknown plan control settings")
    defaults = {
        "plan": {"require_tool_read": True, "max_steps": 32},
        "checks": {
            "before_action": True,
            "during_execution": False,
            "monitor_every_steps": 1,
            "monitor_tolerance_rad": 0.01,
            "unmonitored_tools": "reject",
        },
        "recovery": {"strategy": "branch", "max_attempts": 3, "replan_after": 2, "max_depth": 8},
        "context": {},
        "perception": {},
        "tool_names": TOOL_NAMES,
    }
    fields = {
        "plan": set(defaults["plan"]),
        "checks": set(defaults["checks"])
        | {
            "verifier_role",
            "instructions",
            "instructions_file",
            "tool_instructions",
            "tool_instructions_file",
        },
        "recovery": set(defaults["recovery"]),
        "context": {"compact_after", "history_tail"},
        "perception": {"role", "geometry_tool", "instructions", "instructions_file"},
        "tool_names": set(TOOL_NAMES),
    }
    result = {}
    for section, default in defaults.items():
        supplied = values.get(section, {})
        if not isinstance(supplied, dict) or set(supplied) - fields[section]:
            raise ValueError(f"Unknown plan control {section} settings")
        result[section] = {**deepcopy(default), **supplied}
    for section in ("checks", "perception"):
        result[section] = instructions_from_file(result[section])
    if "tool_instructions_file" in result["checks"]:
        if "tool_instructions" in result["checks"]:
            raise ValueError("Choose tool_instructions or tool_instructions_file")
        result["checks"]["tool_instructions"] = read_prompt(
            result["checks"].pop("tool_instructions_file")
        )
    checks, plan, recovery = result["checks"], result["plan"], result["recovery"]
    if not isinstance(checks.get("verifier_role"), str) or not checks["verifier_role"]:
        raise ValueError("Plan control requires checks.verifier_role")
    for value in (plan["require_tool_read"], checks["before_action"], checks["during_execution"]):
        if type(value) is not bool:
            raise ValueError("Plan control switches must be boolean")
    for key, value in {
        **{k: plan[k] for k in ("max_steps",)},
        **{k: recovery[k] for k in ("max_depth", "replan_after")},
        "monitor_every_steps": checks["monitor_every_steps"],
    }.items():
        if type(value) is not int or value < 1:
            raise ValueError(f"{key} must be positive")
    if type(recovery["max_attempts"]) is not int or recovery["max_attempts"] < 0:
        raise ValueError("max_attempts must be nonnegative")
    if recovery["strategy"] not in ("branch", "retry"):
        raise ValueError("Recovery strategy must be branch or retry")
    if checks["unmonitored_tools"] not in ("reject", "boundary"):
        raise ValueError("unmonitored_tools must be reject or boundary")
    tolerance = checks["monitor_tolerance_rad"]
    if type(tolerance) not in (int, float) or not math.isfinite(tolerance) or tolerance <= 0:
        raise ValueError("monitor_tolerance_rad must be finite and positive")
    context = result["context"]
    if context:
        context = result["context"] = {"compact_after": 12, "history_tail": 2, **context}
        if any(type(v) is not int or v < 1 for v in context.values()):
            raise ValueError("Context bounds must be positive")
        if context["history_tail"] >= context["compact_after"]:
            raise ValueError("history_tail must be smaller than compact_after")
    perception = result["perception"]
    if perception and (not isinstance(perception.get("role"), str) or not perception["role"]):
        raise ValueError("Perception requires a role")
    names = result["tool_names"]
    if any(not isinstance(v, str) or not v for v in names.values()) or len(
        set(names.values())
    ) != len(names):
        raise ValueError("Control tool names must be distinct nonempty strings")
    if set(names.values()) & {
        "plan.read",
        "plan.push",
        "plan.revise",
        "plan.resolve",
        "memory.fact",
    }:
        raise ValueError("Control tool names collide with plan capabilities")
    record_name = values.get("record_name", "plan_control")
    if not isinstance(record_name, str) or not record_name.replace("_", "").isalnum():
        raise ValueError("record_name must be a simple name")
    result["record_name"] = record_name
    return result


def configured_control(config):
    """Translate the old EMERGE deployment without changing other method recipes."""
    value = config.get("method", {}).get("settings", {}).get("control")
    legacy = config.get("emerge", {})
    if value is not None:
        if "emerge" in config or "verification" in config:
            raise ValueError("Choose workflow control or legacy verification settings")
        return control_settings(value)
    if "orchestration" not in legacy:
        return None
    options = legacy["orchestration"]
    from robouse_rsi.evaluation.verification.prompts import VERIFICATION
    from robouse_rsi.orchestration.planning.prompts import PERCEPTION

    return control_settings(
        {
            "checks": {
                "verifier_role": legacy["verifier_role"],
                "instructions": VERIFICATION,
                "during_execution": True,
                "monitor_every_steps": options.get("monitor_every_steps", 1),
                "monitor_tolerance_rad": options.get("monitor_tolerance_rad", 0.01),
            },
            "recovery": {"max_attempts": legacy.get("max_recoveries", 2)},
            "context": {
                "compact_after": options.get("compact_after", 12),
                "history_tail": options.get("history_tail", 2),
            },
            "perception": {
                "role": options["perception_role"],
                "instructions": PERCEPTION,
                **(
                    {"geometry_tool": options["geometry_tool"]}
                    if options.get("geometry_tool")
                    else {}
                ),
            }
            if options.get("perception_role")
            else {},
            "tool_names": LEGACY_TOOL_NAMES,
            "record_name": "emerge",
        }
    )


def control_tools(settings):
    names = settings["tool_names"]
    result = [names[k] for k in ("create", "tool", "mode")]
    result += ["plan.read", "plan.push", "plan.revise", "plan.resolve", "memory.fact"]
    if settings["perception"]:
        result.append(names["perceive"])
    return result


def validate_control_runtime(config, settings):
    if "replay" in config or "code_session" in config:
        raise ValueError("Plan control requires an interactive tool agent without code_session")
    if config.get("planning", {}).get("imagination"):
        raise ValueError("Plan control does not bind imagination")
    if settings["context"]:
        from robouse_rsi.config.memory_selection import build_selector
        from robouse_rsi.context.selection.trajectory import FullTrajectoryView

        if config["agent"].get("kind") == "native_tools":
            raise ValueError("Native sessions own history; omit control.context")
        if not isinstance(build_selector(config.get("memory", {})), FullTrajectoryView):
            raise ValueError("Control context compaction requires full memory input")
    perception = settings["perception"]
    if perception:
        if "perception" not in config:
            raise ValueError("Perception delegation requires a segmentation service")
        if perception.get("geometry_tool") and not any(
            t["name"] == perception["geometry_tool"] and t["effect"] == "read"
            for t in config.get("service_tools", [])
        ):
            raise ValueError("Perception requires a configured read-only geometry tool")
    checks = settings["checks"]
    if (
        checks["during_execution"]
        and checks["unmonitored_tools"] == "reject"
        and (
            any(p.get("effect", "motion") == "motion" for p in config.get("primitives", []))
            or any(t["effect"] == "motion" for t in config.get("service_tools", []))
        )
    ):
        raise ValueError(
            "Remote motion tools cannot be monitored per step; select unmonitored_tools=boundary"
        )
