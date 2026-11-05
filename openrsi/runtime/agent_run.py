"""Configuration assembly for the generic decision/tool runner."""

import json
from dataclasses import asdict
from pathlib import Path

from openrsi.agent import DecisionPolicy, ModelAgent
from openrsi.config.agent import validate_config
from openrsi.config.documents import load_mapping
from openrsi.core.decisions import Capability, ToolOutcome
from openrsi.memory.memory_out.trajectory import AnchoredTrajectoryView
from openrsi.memory.tool_memory import ToolMemory
from openrsi.robot.action_chunks import native_chunk
from openrsi.robot.models.observation import policy_observation
from openrsi.runtime.agent_loop import AgentRunner
from openrsi.runtime.capability_execution import (
    PolicyBinding,
    RobotCapabilities,
    register_primitive,
)
from openrsi.services import ServiceRuntime, builtin_registry
from openrsi.services.roles import ServiceEnvironment, ServiceEnvironmentCodec
from openrsi.tools import ModelAPI
from openrsi.tools.capabilities import CapabilityRegistry
from openrsi.utils.serialization import plain


def assemble(config, services, directory):
    """Use existing services; caller owns their lifecycle and environment reset."""
    environment = ServiceEnvironment(services.role(config.get("environment_role", "environment")))
    codec = ServiceEnvironmentCodec()
    policies = {}
    for name, definition in config.get("policies", {}).items():
        client = services.role(definition["role"])
        format = definition.get("observation_format", "canonical")

        def predict(obs, instruction, client=client, format=format, name=name):
            return native_chunk(
                client.call(
                    policy_observation(obs, instruction, format), operation="predict_actions"
                ),
                name,
            )

        policies[name] = PolicyBinding(
            predict, lambda client=client: client.call(operation="reset")
        )
    robot = RobotCapabilities(environment, codec, policies=policies)
    tools = CapabilityRegistry()
    if "actions" in config:
        robot.register_actions(
            tools,
            parameters=config["actions"]["parameters"],
            decode=lambda args, obs: native_chunk(args["actions"]),
        )
    if policies:
        robot.register_policy(tools, max_steps=config.get("max_policy_steps", 100))
    # Share the same execution session with the environment when roles share a service.
    for definition in config.get("primitives", []):
        client = services.role(definition["role"], session=environment.client.session)
        api = ModelAPI(service=client)
        operation = definition["operation"]
        from openrsi.tools.registry import BY_OPERATION

        if operation not in BY_OPERATION or BY_OPERATION[operation].capability != "motion":
            raise ValueError("Primitive configuration requires a public motion operation")
        register_primitive(
            tools,
            spec=Capability(
                definition["name"], definition["description"], definition["parameters"], "motion"
            ),
            invoke=lambda api=api, operation=operation, **args: api.invoke(operation, **args),
            observe=robot.observe,
        )
    settings = config.get("memory", {})
    memory = ToolMemory(
        AnchoredTrajectoryView(settings.get("count", 25), retain_latest=True)
        if settings.get("strategy") == "anchored"
        else None
    )
    memory.reset(maximum=settings.get("maximum"))
    tools.register(
        Capability(
            "memory.inspect",
            "Read child execution evidence for a previous call_id.",
            {
                "type": "object",
                "additionalProperties": False,
                "properties": {"call_id": {"type": "string"}},
                "required": ["call_id"],
            },
        ),
        lambda args, context: ToolOutcome(
            "completed", data={"trace": memory.trace(args["call_id"])}
        ),
    )
    agent = ModelAgent(
        services.role(config["agent"]["role"]), DecisionPolicy(**config["agent"]["policy"])
    )
    runner = AgentRunner(
        agent=agent,
        tools=tools,
        observe=robot.observe,
        episode_done=robot.done,
        memory=memory,
        max_decisions=config.get("max_decisions", 100),
        max_tool_calls=config.get("max_tool_calls", 100),
        call_options=lambda turn: {"directory": str(Path(directory) / f"decision-{turn:04d}")},
    )
    return environment, runner


def run_from_options(args):
    config = load_mapping(args.config)
    definitions, bindings = validate_config(config)
    with ServiceRuntime(definitions, bindings, builtin_registry()) as services:
        if args.dry_run:
            print(
                json.dumps(
                    {
                        "bindings": services.describe(),
                        "agent": config["agent"],
                        "execution": "not_started",
                    },
                    indent=2,
                )
            )
            return 0
        args.output.mkdir(parents=True, exist_ok=False)
        environment, runner = assemble(config, services, args.output)
        environment.reset()
        try:
            result = runner.run(
                trigger={"action_contract": environment.client.call(operation="action_schema")}
            )
            (args.output / "result.json").write_text(json.dumps(plain(asdict(result)), indent=2))
        finally:
            (args.output / "memory.json").write_text(
                json.dumps(plain([asdict(u) for u in runner.memory.units()]), indent=2)
            )
            observations = {}
            for unit in runner.memory.units():
                for reference in (unit.observation_before, unit.observation_after):
                    observations[reference.key] = runner.memory.store.observation(reference).data
            (args.output / "observations.json").write_text(json.dumps(plain(observations)))
            for unit in runner.memory.units():
                (args.output / f"trace-{unit.id}.json").write_text(
                    json.dumps(plain(runner.memory.trace(unit.id)), indent=2)
                )
    return 0
