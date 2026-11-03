"""Configuration assembly for the generic decision/tool runner."""

import json
from dataclasses import asdict
from pathlib import Path

from openrsi.components.actions.chunks import native_chunk
from openrsi.components.agent import ModelAgent
from openrsi.components.memory.management.corpus import CorpusAccess, ExperienceCorpus
from openrsi.components.memory.memory_out.recent import RecentInteractionView
from openrsi.components.memory.memory_out.trajectory import AnchoredTrajectoryView
from openrsi.components.memory.tool_memory import ToolMemory
from openrsi.components.tools import ModelAPI
from openrsi.components.tools.capabilities import CapabilityRegistry
from openrsi.components.tools.experience import register_experience_tools
from openrsi.config.agent import decision_policy, validate_config
from openrsi.config.documents import load_mapping
from openrsi.core.decisions import Capability, ToolOutcome
from openrsi.integrations.models.observation import policy_observation
from openrsi.methods.registry import builtin_methods
from openrsi.runtime.agent_loop import AgentRunner
from openrsi.runtime.artifacts import ArtifactStore
from openrsi.runtime.capability_execution import (
    PolicyBinding,
    RobotCapabilities,
    register_primitive,
)
from openrsi.runtime.policy_skill import register_policy_skill
from openrsi.runtime.services import ServiceRuntime, builtin_registry
from openrsi.runtime.services.roles import ServiceEnvironment, ServiceEnvironmentCodec
from openrsi.utils.serialization import plain


def assemble(config, services, directory, *, workflow=None, session=None):
    """Use existing services; caller owns their lifecycle and environment reset."""
    workflow = (
        workflow
        if workflow is not None
        else builtin_methods().build(config.get("method"), context_kind="agent")
    )
    environment = ServiceEnvironment(
        services.role(config.get("environment_role", "environment"), session=session)
    )
    codec = ServiceEnvironmentCodec()
    policies = {}
    for name, definition in config.get("policies", {}).items():
        client = services.role(definition["role"], session=session)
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
    if "perception" in config:
        from openrsi.runtime.perception_tools import register_segmentation

        p = config["perception"]
        register_segmentation(
            tools,
            services.role(p["role"]),
            robot.observe,
            cameras=p["cameras"],
            source=services.role(p["source_role"]) if p.get("source_role") else None,
        )
    if "actions" in config:
        robot.register_actions(
            tools,
            parameters=config["actions"]["parameters"],
            decode=lambda args, obs: native_chunk(args["actions"]),
        )
    if policies:
        robot.register_policy(tools, max_steps=config.get("max_policy_steps", 100))
    for definition in config.get("skills", []):
        register_policy_skill(tools, robot, definition)
    # Share the same execution session with the environment when roles share a service.
    for definition in config.get("primitives", []):
        client = services.role(definition["role"], session=environment.client.session)
        api = ModelAPI(service=client)
        operation = definition["operation"]
        from openrsi.components.tools.registry import BY_OPERATION

        if operation not in BY_OPERATION or BY_OPERATION[operation].capability not in (
            "motion",
            "observation",
        ):
            raise ValueError(
                "Primitive configuration requires a public motion or observation operation"
            )
        effect = "motion" if BY_OPERATION[operation].capability == "motion" else "read"
        register_primitive(
            tools,
            spec=Capability(
                definition["name"], definition["description"], definition["parameters"], effect
            ),
            invoke=lambda api=api, operation=operation, **args: api.invoke(operation, **args),
            observe=robot.observe,
        )
    for definition in config.get("service_tools", []):
        client = services.role(definition["role"], session=environment.client.session)
        operation = definition["operation"]
        register_primitive(
            tools,
            spec=Capability(
                definition["name"],
                definition["description"],
                definition["parameters"],
                definition["effect"],
            ),
            invoke=lambda client=client, operation=operation, **args: client.call(
                args, operation=operation
            ),
            observe=robot.observe,
        )
    settings = config.get("memory", {})
    memory = ToolMemory(
        AnchoredTrajectoryView(settings.get("count", 25), retain_latest=True)
        if settings.get("strategy") == "anchored"
        else RecentInteractionView(settings.get("count", 20))
        if settings.get("strategy") == "recent"
        else None
    )
    memory.reset(maximum=settings.get("maximum"))
    access = None
    if "experience" in config:
        settings = config["experience"]
        corpus = ExperienceCorpus(settings["root"])
        if settings.get("mode", "evaluate") == "explore":
            corpus.root.mkdir(parents=True, exist_ok=True)
        snapshot = corpus.snapshot()
        if settings.get("snapshot") is not None:
            corpus.verify(settings["snapshot"])
        access = CorpusAccess(
            corpus, directory, mode=settings.get("mode", "evaluate"), cell=settings.get("cell")
        )
        register_experience_tools(tools, access)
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
    agent_type = ModelAgent
    if config["agent"].get("kind") == "native_tools":
        from openrsi.components.agent.native_tools import NativeToolAgent

        agent_type = NativeToolAgent
    agent = agent_type(
        services.role(config["agent"]["role"]), decision_policy(config["agent"]["policy"])
    )
    if "replay" in config:
        from openrsi.components.agent.grounded_plan import GroundedPlanAgent, validate_plan

        validate_plan(config["replay"]["plan"], tools.specifications())
        agent = GroundedPlanAgent(**config["replay"])
    runner = AgentRunner(
        workflow=workflow,
        agent=agent,
        tools=tools,
        observe=robot.observe,
        episode_done=robot.done,
        memory=memory,
        max_decisions=config.get("max_decisions", 100),
        max_tool_calls=config.get("max_tool_calls", 100),
        call_options=lambda turn: {"directory": str(Path(directory) / f"decision-{turn:04d}")},
    )
    runner.experience = access
    runner.experience_snapshot = snapshot if access is not None else None
    return environment, runner


def run_from_options(args):
    config = load_mapping(args.config)
    definitions, bindings = validate_config(config)
    workflow = builtin_methods().build(config.get("method"), context_kind="agent")
    with ServiceRuntime(definitions, bindings, builtin_registry()) as services:
        if args.dry_run:
            print(
                json.dumps(
                    {
                        "bindings": services.describe(),
                        "agent": config["agent"],
                        "method": config.get("method", {"name": "agent"}),
                        "execution": "not_started",
                    },
                    indent=2,
                )
            )
            return 0
        args.output.mkdir(parents=True, exist_ok=False)
        environment, runner = assemble(config, services, args.output, workflow=workflow)
        environment.reset()
        try:
            result = runner.run(
                trigger={
                    "action_contract": environment.client.call(operation="action_schema"),
                    "experience": {
                        "root": "memory/",
                        "output": "output/",
                        "mode": config.get("experience", {}).get("mode", "evaluate"),
                    },
                }
            )
            (args.output / "result.json").write_text(json.dumps(plain(asdict(result)), indent=2))
        finally:
            save_agent_artifacts(runner, args.output)
            env_role = config.get("environment_role", "environment")
            if "execution_trace" in bindings[env_role].operations:
                trajectory = environment.client.call(operation="execution_trace")
                ArtifactStore(args.output).write("environment-trace.json", trajectory)
                ArtifactStore(args.output).write("benchmark-result.json", trajectory["result"])
                from openrsi.analysis.episode_video import write_episode_video

                write_episode_video(trajectory, args.output / "trajectory.mp4")
    return 0


def save_agent_artifacts(runner, directory):
    directory = Path(directory)
    (directory / "capabilities.json").write_text(
        json.dumps(plain([asdict(c) for c in runner.tools.specifications()]), indent=2)
    )
    artifacts = ArtifactStore(directory)
    artifacts.write("memory.json", runner.memory.units())
    observations = {}
    for unit in runner.memory.units():
        for reference in (unit.observation_before, unit.observation_after):
            observations[reference.key] = runner.memory.store.observation(reference).data
    artifacts.write("observations.json", observations)
    for unit in runner.memory.units():
        artifacts.write(f"trace-{unit.id}.json", runner.memory.trace(unit.id))
    if getattr(runner, "experience", None) is not None:
        (directory / "experience.json").write_text(
            json.dumps(
                {
                    "before": runner.experience_snapshot,
                    "after": runner.experience.corpus.snapshot(),
                    "reads": runner.experience.reads,
                },
                indent=2,
            )
        )
        if runner.experience.mode == "evaluate":
            runner.experience.corpus.verify(runner.experience_snapshot)
