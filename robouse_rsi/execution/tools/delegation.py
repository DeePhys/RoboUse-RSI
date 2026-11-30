"""Bounded task delegation using the same tools, scene and execution receipts."""

from contextvars import ContextVar

from robouse_rsi.core.decisions import Capability, ToolOutcome
from robouse_rsi.execution.tools.access import ToolView

_depth = ContextVar("robouse_rsi_delegation_depth", default=(0, None))


def register_delegates(config, services, tools, robot):
    from robouse_rsi.config.method_experiment import lower
    from robouse_rsi.orchestration.agents.runner import AgentRunner
    from robouse_rsi.orchestration.assembly.agent import build_agent

    for definition in config.get("delegates", []):

        def invoke(arguments, execution, spec=definition):
            depth, inherited_limit = _depth.get()
            limit = (
                min(spec.get("max_depth", 2), inherited_limit)
                if inherited_limit is not None
                else spec.get("max_depth", 2)
            )
            if depth >= limit:
                raise RuntimeError("Delegation depth budget exhausted")
            token = _depth.set((depth + 1, limit))
            try:
                before = robot.observe()
                agent_config = lower({"schema_version": 2, "agent": spec["agent"]}, base=None)[
                    "agent"
                ]
                agent = build_agent({"agent": agent_config}, services, tools)
                access = ToolView(tools, agent.policy.allowed_tools)
                if spec.get("effect", "motion") == "read" and any(
                    capability.effect != "read" for capability in access.specifications()
                ):
                    raise ValueError("A read-only delegate cannot call motion or policy tools")

                class Cancellation:
                    def is_set(self):
                        return execution.cancelled()

                child = AgentRunner(
                    agent=agent,
                    tools=access,
                    observe=robot.observe,
                    episode_done=robot.done,
                    max_decisions=spec.get("max_decisions", 5),
                    max_tool_calls=spec.get("max_tool_calls", 5),
                    cancel=Cancellation(),
                )
                try:
                    result = child.run(
                        trigger={"task": arguments["task"], "parent_call_id": execution.call_id}
                    )
                finally:
                    from robouse_rsi.utils.serialization import plain

                    for unit in child.memory.units():
                        execution.record(
                            {
                                "kind": "delegation.interaction",
                                "delegate": spec["name"],
                                "interaction": plain(unit),
                                "observation_before": child.memory.store.observation(
                                    unit.observation_before
                                ),
                                "observation_after": child.memory.store.observation(
                                    unit.observation_after
                                ),
                                "trace": child.memory.trace(unit.id),
                            }
                        )
                return ToolOutcome(
                    "cancelled" if result.status == "cancelled" else "completed",
                    robot.observe().step - before.step,
                    {
                        "status": result.status,
                        "result": result.result,
                        "decisions": result.decisions,
                        "tool_calls": result.tool_calls,
                    },
                )
            finally:
                _depth.reset(token)

        tools.register(
            Capability(
                definition["name"],
                definition["description"],
                {
                    "type": "object",
                    "properties": {"task": {"type": "string", "minLength": 1}},
                    "required": ["task"],
                    "additionalProperties": False,
                },
                definition.get("effect", "motion"),
            ),
            invoke,
        )


def validate_delegates(config, bindings, known_tools):
    from robouse_rsi.config.agent import policy_values
    from robouse_rsi.config.extensions import validate_extension
    from robouse_rsi.config.method_experiment import lower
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
