"""Validate names, permissions and budgets for configured delegates."""


def validate_delegates(config, bindings, known_tools):
    from robouse_rsi.config.agent import policy_values
    from robouse_rsi.config.extensions import validate_extension
    from robouse_rsi.config.method.sections import lower
    from robouse_rsi.orchestration.agents.policies import validate_decision_policy

    definitions = config.get("delegates", [])
    if not isinstance(definitions, list):
        raise ValueError("delegates must be a list")
    names = set()
    for spec in definitions:
        if not isinstance(spec, dict) or set(spec) - {
            "name",
            "description",
            "agent",
            "max_decisions",
            "max_tool_calls",
            "max_depth",
            "effect",
        }:
            raise ValueError("Unknown delegate settings")
        name = spec.get("name")
        if not isinstance(name, str) or not name or name in names or name in known_tools:
            raise ValueError("Delegate names must be unique capabilities")
        if not isinstance(spec.get("description"), str) or not spec["description"]:
            raise ValueError("Delegates require a description")
        if spec.get("effect", "motion") not in ("read", "motion"):
            raise ValueError("Delegate effect must be read or motion")
        for key in ("max_decisions", "max_tool_calls", "max_depth"):
            if type(spec.get(key, 2)) is not int or spec.get(key, 2) < 1:
                raise ValueError(f"Delegate {key} must be positive")
        names.add(name)
    for spec in definitions:
        agent = lower({"schema_version": 2, "agent": spec["agent"]}, base=None)["agent"]
        if agent.get("kind", "structured") != "structured":
            raise ValueError("Delegates currently require the structured decision protocol")
        policy = policy_values(agent.get("policy", {}))
        if "factory" in agent:
            policy.setdefault("instructions", "")
        validate_decision_policy(policy)
        if set(policy.get("allowed_tools", ())) - (known_tools | names):
            raise ValueError("Delegate names an unbound tool")
        if "factory" in agent:
            validate_extension({key: agent[key] for key in ("factory", "settings") if key in agent})
        elif (
            agent.get("role") not in bindings
            or "generate" not in bindings[agent["role"]].operations
        ):
            raise ValueError("Delegate needs a generation role or a code-agent factory")
    return names
