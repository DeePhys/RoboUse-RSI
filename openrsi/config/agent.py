"""Validate role and capability configuration before starting any services."""

from openrsi.config.services import parse_services
from openrsi.orchestration.agents.policies import validate_decision_policy


def policy_values(settings):
    """Load an optional UTF-8 prompt file without executing configuration text."""
    from pathlib import Path

    values = dict(settings)
    if "instructions_file" in values:
        if "instructions" in values:
            raise ValueError("Choose instructions or instructions_file")
        values["instructions"] = Path(values.pop("instructions_file")).read_text(encoding="utf-8")
    return values


def validate_config(config):
    _validate_run_options(config)
    from openrsi.config.execution_features import validate_execution_features

    validate_execution_features(config)
    definitions, bindings = parse_services(config["services"], config["bindings"])
    if "planning" in config:
        from openrsi.config.planning import validate_planning

        validate_planning(config["planning"], bindings)
    validate_decision_policy(policy_values(config["agent"]["policy"]))
    agent_kind = config["agent"].get("kind", "structured")
    if agent_kind not in ("structured", "native_tools"):
        raise ValueError("Agent kind must be structured or native_tools")
    if agent_kind == "native_tools" and config.get("memory", {}).get("strategy", "full") != "full":
        raise ValueError(
            "Native sessions own context; configure provider compaction instead of memory sampling"
        )
    required = {config["agent"]["role"], config.get("environment_role", "environment")}
    perception_role = config.get("emerge", {}).get("orchestration", {}).get("perception_role")
    if perception_role:
        required.add(perception_role)
    for key in ("emerge", "verification"):
        if key in config:
            required.add(config[key]["verifier_role"])
    required.update(p["role"] for p in config.get("policies", {}).values())
    required.update(p["role"] for p in config.get("primitives", []))
    required.update(p["role"] for p in config.get("service_tools", []))
    if "perception" in config:
        p = config["perception"]
        if (
            set(p) - {"role", "cameras", "source_role"}
            or not {"role", "cameras"} <= set(p)
            or not isinstance(p["cameras"], dict)
            or not p["cameras"]
        ):
            raise ValueError("Perception needs a role and explicit camera mapping")
        required.add(p["role"])
        if p.get("source_role"):
            required.add(p["source_role"])
    if required - bindings.keys():
        raise ValueError(f"Unbound roles: {sorted(required - bindings.keys())}")
    for policy in config.get("policies", {}).values():
        horizon = policy.get("replan_steps")
        if horizon is not None and (type(horizon) is not int or horizon < 1):
            raise ValueError("replan_steps must be a positive integer")
        if policy.get("observation_format", "canonical") not in ("canonical", "robodojo", "libero"):
            raise ValueError("Configure an implemented policy observation format")
    mode = config.get("memory", {}).get("strategy", "full")
    if mode not in ("full", "anchored", "recent"):
        raise ValueError("memory strategy must be full, anchored or recent")
    if mode == "recent":
        from openrsi.memory.selection.recent import RecentInteractionView

        RecentInteractionView.validate_count(config["memory"].get("count", 20))
    _validate_capability_names(config)
    _validate_service_operations(config, bindings, perception_role)
    import jsonschema

    if "actions" in config:
        jsonschema.Draft202012Validator.check_schema(config["actions"]["parameters"])
    for p in [*config.get("primitives", []), *config.get("service_tools", [])]:
        jsonschema.Draft202012Validator.check_schema(p["parameters"])
    if mode == "anchored":
        from openrsi.memory.selection.trajectory import AnchoredTrajectoryView

        settings = config["memory"]
        AnchoredTrajectoryView.validate_options(settings.get("count", 25), retain_latest=True)
        AnchoredTrajectoryView.validate_maximum(settings.get("maximum"))
    return definitions, bindings


def _validate_run_options(config):
    allowed = {
        "recording",
        "experiment",
        "method",
        "services",
        "bindings",
        "agent",
        "environment_role",
        "policies",
        "primitives",
        "actions",
        "memory",
        "max_policy_steps",
        "max_decisions",
        "max_tool_calls",
        "experience",
        "skills",
        "service_tools",
        "replay",
        "perception",
        "planning",
        "emerge",
        "verification",
        "code_session",
    }
    if set(config) - allowed:
        raise ValueError(f"Unknown agent configuration fields: {sorted(set(config) - allowed)}")
    from openrsi.config.recording import validate_recording

    validate_recording(config.get("recording", {}))
    from openrsi.config.experiment import validate_experiment

    validate_experiment(config.get("experiment", {}))
    for key in ("max_policy_steps", "max_decisions", "max_tool_calls"):
        value = config.get(key, 100)
        if type(value) is not int or value < 1:
            raise ValueError(f"{key} must be positive")
    if "replay" in config:
        settings = config["replay"]
        if set(settings) != {"plan", "task"} or not isinstance(settings["plan"], dict):
            raise ValueError("Replay requires an inline plan and task identity")
        if settings["plan"].get("task") != settings["task"]:
            raise ValueError("Plan task identity mismatch")
        if config.get("experience", {}).get("mode") == "explore":
            raise ValueError("Frozen-plan replay is evaluation-only")


def _validate_capability_names(config):
    known = {"memory.inspect"}
    if "orchestration" in config.get("emerge", {}):
        known.update(
            (
                "emerge.plan",
                "emerge.tool",
                "emerge.mode",
                "plan.read",
                "plan.push",
                "plan.revise",
                "plan.resolve",
                "memory.fact",
            )
        )
    if "planning" in config:
        known.update(("plan.read", "plan.push", "plan.resolve"))
        if "imagination" in config["planning"]:
            known.add("plan.imagine")
    if "code_session" in config:
        known.update(("python.execute", "knowledge.read"))
        if config["code_session"]["phase"] == "playground":
            known.add("knowledge.write")
            if config["code_session"].get("publication", "agent") == "agent":
                known.add("knowledge.freeze")
    if "perception" in config:
        known.add("segment")
    perception_role = config.get("emerge", {}).get("orchestration", {}).get("perception_role")
    if perception_role:
        known.add("emerge.perceive")
    if "actions" in config:
        known.add("robot.execute_chunk")
    if config.get("policies"):
        known.add("policy.run")
    known.update(p["name"] for p in config.get("primitives", []))
    for tool in config.get("service_tools", []):
        if set(tool) - {"name", "role", "operation", "description", "parameters", "effect"}:
            raise ValueError("Unknown service tool fields")
        if tool.get("effect") not in ("read", "motion") or tool["name"] in known:
            raise ValueError("Invalid or duplicate service tool")
        known.add(tool["name"])
    if "experience" in config:
        from openrsi.config.experience import validate_experience

        validate_experience(config["experience"])
        known.update(("read_text_file", "write_text_file", "list_dir"))
    from openrsi.config.policy_skill import validate_skill

    for skill in config.get("skills", []):
        validate_skill(skill, config.get("policies", {}))
        if skill["name"] in known:
            raise ValueError("Duplicate skill name")
        known.add(skill["name"])
    if set(config["agent"]["policy"].get("allowed_tools", ())) - known:
        raise ValueError("Agent names a capability not configured for this run")


def _validate_service_operations(config, bindings, perception_role):
    agent_kind = config["agent"].get("kind", "structured")
    required_ops = [
        (
            config["agent"]["role"],
            {"next", "finish"} if agent_kind == "native_tools" else {"generate"},
        ),
        (
            config.get("environment_role", "environment"),
            {"reset", "observe", "execute", "episode_done", "action_schema"},
        ),
    ]
    for key in ("emerge", "verification"):
        if key in config:
            required_ops.append((config[key]["verifier_role"], {"generate"}))
    if perception_role:
        required_ops.append((perception_role, {"generate"}))
    required_ops.extend(
        (p["role"], {"reset", "predict_actions"}) for p in config.get("policies", {}).values()
    )
    from openrsi.execution.tools.registry import BY_OPERATION

    for p in config.get("primitives", []):
        op = p["operation"]
        if op not in BY_OPERATION or BY_OPERATION[op].capability not in ("motion", "observation"):
            raise ValueError(
                "Primitive configuration requires a public motion or observation operation"
            )
        required_ops.append((p["role"], {op}))
    required_ops.extend((t["role"], {t["operation"]}) for t in config.get("service_tools", []))
    if "perception" in config:
        required_ops.append((config["perception"]["role"], {"segment"}))
        if config["perception"].get("source_role"):
            required_ops.append(
                (config["perception"]["source_role"], {"camera_frame", "back_project_mask"})
            )
    for role, operations in required_ops:
        if operations - set(bindings[role].operations):
            raise ValueError(
                f"{role} is missing operations {sorted(operations - set(bindings[role].operations))}"
            )
