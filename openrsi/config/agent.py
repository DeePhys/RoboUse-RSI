"""Validate role and capability configuration before starting any services."""

from openrsi.agent.policies import DecisionPolicy
from openrsi.services.config import parse_services


def validate_config(config):
    allowed = {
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
    }
    if set(config) - allowed:
        raise ValueError(f"Unknown agent configuration fields: {sorted(set(config) - allowed)}")
    for key in ("max_policy_steps", "max_decisions", "max_tool_calls"):
        value = config.get(key, 100)
        if type(value) is not int or value < 1:
            raise ValueError(f"{key} must be positive")
    definitions, bindings = parse_services(config["services"], config["bindings"])
    DecisionPolicy(**config["agent"]["policy"])
    required = {config["agent"]["role"], config.get("environment_role", "environment")}
    required.update(p["role"] for p in config.get("policies", {}).values())
    required.update(p["role"] for p in config.get("primitives", []))
    if required - bindings.keys():
        raise ValueError(f"Unbound roles: {sorted(required - bindings.keys())}")
    for policy in config.get("policies", {}).values():
        if policy.get("observation_format", "canonical") not in ("canonical", "robodojo"):
            raise ValueError("Configure an implemented policy observation format")
    mode = config.get("memory", {}).get("strategy", "full")
    if mode not in ("full", "anchored"):
        raise ValueError("memory strategy must be full or anchored")
    known = {"memory.inspect"}
    if "actions" in config:
        known.add("robot.execute_chunk")
    if config.get("policies"):
        known.add("policy.run")
    known.update(p["name"] for p in config.get("primitives", []))
    if set(config["agent"]["policy"].get("allowed_tools", ())) - known:
        raise ValueError("Agent names a capability not configured for this run")
    required_ops = [
        (config["agent"]["role"], {"generate"}),
        (
            config.get("environment_role", "environment"),
            {"reset", "observe", "execute", "episode_done", "action_schema"},
        ),
    ]
    required_ops.extend(
        (p["role"], {"reset", "predict_actions"}) for p in config.get("policies", {}).values()
    )
    from openrsi.tools.registry import BY_OPERATION

    for p in config.get("primitives", []):
        op = p["operation"]
        if op not in BY_OPERATION or BY_OPERATION[op].capability != "motion":
            raise ValueError("Primitive configuration requires a public motion operation")
        required_ops.append((p["role"], {op}))
    for role, operations in required_ops:
        if operations - set(bindings[role].operations):
            raise ValueError(
                f"{role} is missing operations {sorted(operations - set(bindings[role].operations))}"
            )
    import jsonschema

    if "actions" in config:
        jsonschema.Draft202012Validator.check_schema(config["actions"]["parameters"])
    for p in config.get("primitives", []):
        jsonschema.Draft202012Validator.check_schema(p["parameters"])
    if mode == "anchored":
        from openrsi.memory.memory_out.trajectory import AnchoredTrajectoryView

        settings = config["memory"]
        AnchoredTrajectoryView(settings.get("count", 25), retain_latest=True).configure(
            settings.get("maximum")
        )
    return definitions, bindings
