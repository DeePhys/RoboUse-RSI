"""Bind delegate tools to fresh child agents on the parent's robot."""

from contextvars import ContextVar
from functools import partial

from robouse_rsi.config.method.sections import lower
from robouse_rsi.core.decisions import ToolOutcome
from robouse_rsi.execution.tools.access import ToolView
from robouse_rsi.execution.tools.delegation import register_delegate_tool
from robouse_rsi.orchestration.assembly.agent import build_agent
from robouse_rsi.runtime.runners.agent import AgentRunner
from robouse_rsi.utils.serialization import plain

_depth = ContextVar("robouse_rsi_delegation_depth", default=(0, None))


def register_delegates(config, services, tools, robot):
    for definition in config.get("delegates", []):
        handler = partial(_run_delegate, definition, services, tools, robot)
        register_delegate_tool(tools, definition, handler)


def _run_delegate(definition, services, tools, robot, arguments, execution):
    depth, inherited_limit = _depth.get()
    limit = definition.get("max_depth", 2)
    if inherited_limit is not None:
        limit = min(limit, inherited_limit)
    if depth >= limit:
        raise RuntimeError("Delegation depth budget exhausted")

    token = _depth.set((depth + 1, limit))
    try:
        before = robot.observe()
        child = _build_runner(definition, services, tools, robot, execution)
        try:
            result = child.run(
                trigger={"task": arguments["task"], "parent_call_id": execution.call_id}
            )
        finally:
            _record_interactions(execution, definition["name"], child.memory)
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


def _build_runner(definition, services, tools, robot, execution):
    config = lower({"schema_version": 2, "agent": definition["agent"]}, base=None)
    agent = build_agent({"agent": config["agent"]}, services, tools)
    access = ToolView(tools, agent.policy.allowed_tools)
    if definition.get("effect", "motion") == "read" and any(
        capability.effect != "read" for capability in access.specifications()
    ):
        raise ValueError("A read-only delegate cannot call motion or policy tools")

    class ParentCancellation:
        def is_set(self):
            return execution.cancelled()

    return AgentRunner(
        agent=agent,
        tools=access,
        observe=robot.observe,
        episode_done=robot.done,
        max_decisions=definition.get("max_decisions", 5),
        max_tool_calls=definition.get("max_tool_calls", 5),
        cancel=ParentCancellation(),
    )


def _record_interactions(execution, name, memory):
    for unit in memory.units():
        execution.record(
            {
                "kind": "delegation.interaction",
                "delegate": name,
                "interaction": plain(unit),
                "observation_before": memory.store.observation(unit.observation_before),
                "observation_after": memory.store.observation(unit.observation_after),
                "trace": memory.trace(unit.id),
            }
        )
