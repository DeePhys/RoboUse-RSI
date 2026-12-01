"""Validate role and capability configuration before starting any services."""

from robouse_rsi.config.services import parse_services
from robouse_rsi.orchestration.agents.policies import validate_decision_policy


def policy_values(settings):
    """Load an optional UTF-8 prompt file without executing configuration text."""
    from robouse_rsi.config.prompt_sources import instructions_from_file

    return instructions_from_file(settings)


def validate_config(config):
    _validate_run_options(config)
    from robouse_rsi.config.execution_features import validate_execution_features

    validate_execution_features(config)
    from robouse_rsi.config.plan_control import configured_control, validate_control_runtime

    control = configured_control(config)
    if control is not None:
        validate_control_runtime(config, control)
    definitions, bindings = parse_services(config["services"], config["bindings"])
    if "planning" in config:
        from robouse_rsi.config.planning import validate_planning

        validate_planning(config["planning"], bindings)
    policy = policy_values(config["agent"]["policy"])
    if "factory" in config["agent"]:
        policy.setdefault("instructions", "")
    validate_decision_policy(policy)
    agent_kind = config["agent"].get("kind", "structured")
    if agent_kind not in ("structured", "native_tools"):
        raise ValueError("Agent kind must be structured or native_tools")
    if agent_kind == "native_tools" and config.get("memory", {}).get("strategy", "full") != "full":
        raise ValueError(
            "Native sessions own context; configure provider compaction instead of memory sampling"
        )
    custom_agent = "factory" in config["agent"]
    required = {config.get("environment_role", "environment")}
    if custom_agent:
        from robouse_rsi.config.extensions import validate_extension

        validate_extension(
            {k: config["agent"][k] for k in ("factory", "settings") if k in config["agent"]}
        )
    else:
        required.add(config["agent"]["role"])
    if "context_builder" in config:
        from robouse_rsi.config.extensions import validate_extension

        context_factory = validate_extension(config["context_builder"])
        from robouse_rsi.execution.tools.context import context_tool_names

        if context_tool_names(context_factory):
            from robouse_rsi.config.memory_selection import selector_spec

            if control is not None and control["context"]:
                raise ValueError("Editable context owns history; omit workflow control.context")
            settings = config["context_builder"].get("settings", {})
            maximum = settings.get("max_chars", 24000)
            if set(settings) - {"max_chars"} or type(maximum) is not int or maximum < 1:
                raise ValueError("Editable context accepts only a positive max_chars budget")
            if selector_spec(config.get("memory", {}))["factory"] != (
                "robouse_rsi.context.selection.trajectory:FullTrajectoryView"
            ):
                raise ValueError("Editable context owns history selection; use full archive memory")
        if agent_kind == "native_tools":
            raise ValueError(
                "Native sessions own context; a custom ContextBuilder is not supported"
            )
        role = config["context_builder"].get("settings", {}).get("role")
        if role:
            required.add(role)
    perception_role = config.get("emerge", {}).get("orchestration", {}).get("perception_role")
    if control is not None:
        required.add(control["checks"]["verifier_role"])
        perception_role = control["perception"].get("role")
    if perception_role:
        required.add(perception_role)
    for key in ("emerge", "verification"):
        if key in config and "evaluator" not in config[key]:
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
    from robouse_rsi.config.memory_selection import build_selector, selector_spec

    memory = config.get("memory", {})
    selection = build_selector(memory)
    if "orchestration" in config.get("emerge", {}):
        from robouse_rsi.context.selection.trajectory import FullTrajectoryView

        if not isinstance(selection, FullTrajectoryView):
            raise ValueError("EMERGE context consolidation requires full memory input")
    if agent_kind == "native_tools" and selector_spec(memory)["factory"] != (
        "robouse_rsi.context.selection.trajectory:FullTrajectoryView"
    ):
        raise ValueError("Native sessions own context; configure provider compaction instead")
    _validate_capability_names(config, bindings)
    _validate_service_operations(config, bindings, perception_role)
    import jsonschema

    if "actions" in config:
        jsonschema.Draft202012Validator.check_schema(config["actions"]["parameters"])
    for p in [*config.get("primitives", []), *config.get("service_tools", [])]:
        jsonschema.Draft202012Validator.check_schema(p["parameters"])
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
        "assembly",
        "knowledge",
        "context_builder",
        "delegates",
    }
    if set(config) - allowed:
        raise ValueError(f"Unknown agent configuration fields: {sorted(set(config) - allowed)}")
    if "assembly" in config:
        from robouse_rsi.config.assembly import validate_assembly

        validate_assembly(config["assembly"])
    if "knowledge" in config:
        from robouse_rsi.config.knowledge import knowledge_settings

        knowledge_settings(config)
    from robouse_rsi.config.recording import validate_recording

    validate_recording(config.get("recording", {}))
    from robouse_rsi.config.experiment import validate_experiment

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


def _validate_capability_names(config, bindings):
    known = {"memory.inspect"}
    if "context_builder" in config:
        from robouse_rsi.config.extensions import validate_extension
        from robouse_rsi.execution.tools.context import context_tool_names

        known.update(context_tool_names(validate_extension(config["context_builder"])))
    from robouse_rsi.config.plan_control import configured_control, control_tools

    control = configured_control(config)
    if control is not None:
        known.update(control_tools(control))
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
        known.add("python.execute")
    if "knowledge" in config or "code_session" in config:
        from robouse_rsi.config.knowledge import knowledge_settings

        knowledge = knowledge_settings(config)
        known.add("knowledge.read")
        if knowledge["access"] == "write":
            known.add("knowledge.write")
            if knowledge.get("publication", "agent") == "agent":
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
        from robouse_rsi.config.experience import validate_experience

        validate_experience(config["experience"])
        known.update(("read_text_file", "write_text_file", "list_dir"))
    from robouse_rsi.config.policy_skill import validate_skill

    for skill in config.get("skills", []):
        validate_skill(skill, config.get("policies", {}))
        if skill["name"] in known:
            raise ValueError("Duplicate skill name")
        known.add(skill["name"])
    from robouse_rsi.execution.tools.delegation import validate_delegates

    known.update(validate_delegates(config, bindings, known))
    if set(config["agent"]["policy"].get("allowed_tools", ())) - known:
        raise ValueError("Agent names a capability not configured for this run")


def _validate_service_operations(config, bindings, perception_role):
    agent_kind = config["agent"].get("kind", "structured")
    required_ops = [
        (
            config.get("environment_role", "environment"),
            {"reset", "observe", "execute", "episode_done", "action_schema"},
        ),
    ]
    if "factory" not in config["agent"]:
        required_ops.append(
            (
                config["agent"]["role"],
                {"next", "finish"} if agent_kind == "native_tools" else {"generate"},
            )
        )
    context_role = config.get("context_builder", {}).get("settings", {}).get("role")
    if context_role:
        required_ops.append((context_role, {"generate"}))
    from robouse_rsi.config.plan_control import configured_control

    control = configured_control(config)
    if control is not None:
        required_ops.append((control["checks"]["verifier_role"], {"generate"}))
    for key in ("emerge", "verification"):
        if key in config and "evaluator" not in config[key]:
            required_ops.append((config[key]["verifier_role"], {"generate"}))
    if perception_role:
        required_ops.append((perception_role, {"generate"}))
    required_ops.extend(
        (p["role"], {"reset", "predict_actions"}) for p in config.get("policies", {}).values()
    )
    from robouse_rsi.execution.tools.registry import BY_OPERATION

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
