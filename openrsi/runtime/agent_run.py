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
from openrsi.config.agent import validate_config
from openrsi.config.documents import load_mapping
from openrsi.core.decisions import Capability, ToolOutcome
from openrsi.methods.registry import builtin_methods
from openrsi.runtime.agent_loop import AgentRunner
from openrsi.runtime.assembly.agent import decision_policy
from openrsi.runtime.assembly.policies import bind_policy
from openrsi.runtime.capability_execution import (
    RobotCapabilities,
    register_primitive,
)
from openrsi.runtime.policy_skill import register_policy_skill
from openrsi.runtime.recording import ExperimentRecorder
from openrsi.runtime.services import ServiceRuntime, builtin_registry
from openrsi.runtime.services.roles import ServiceEnvironment, ServiceEnvironmentCodec
from openrsi.utils.io.json import atomic_json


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
        policies[name] = bind_policy(services, definition, name, session=session)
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
        if settings.get("mode", "evaluate") == "explore" or settings.get("initialize_empty", False):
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
    verification_key = "emerge" if "emerge" in config else "verification"
    if verification_key in config:
        from openrsi.components.detection.subgoal import SubgoalVerifier
        from openrsi.components.memory.memory_in.skill_documents import SkillsLoader
        from openrsi.config.execution_features import EMERGE_PROMPTS

        if not callable(getattr(workflow, "configure_verification", None)):
            raise ValueError(
                "Workflow must implement configure_verification for verification settings"
            )
        settings = dict(config[verification_key])
        orchestration = settings.pop("orchestration", None)
        verifier = SubgoalVerifier(
            services.role(settings.pop("verifier_role")),
            decision_policy(config["agent"]["policy"]),
        )
        workspace = settings.pop("workspace", None)
        loader = SkillsLoader(
            Path(workspace) if workspace else None,
            EMERGE_PROMPTS if verification_key == "emerge" else None,
        )
        skills = loader.load_skills_for_context([s["name"] for s in loader.list_skills()])
        workflow.configure_verification(verifier, skills=skills, **settings)
    if "code_session" in config:
        from openrsi.runtime.assembly.code_session import code_session_options
        from openrsi.runtime.code_session import PersistentCodeSession, SessionAgent

        environment_service = config["bindings"][config.get("environment_role", "environment")][
            "service"
        ]
        same_scene_reset = (
            config["services"][environment_service]["adapter"] == "attached_benchmark"
        )
        code_session = PersistentCodeSession(
            robot,
            Path(directory) / "programs",
            reset_scene=(lambda: environment.reset()) if same_scene_reset else None,
            **code_session_options(config["code_session"]),
        )
        code_session.register(tools)
        agent = SessionAgent(agent, code_session)
    if config.get("emerge", {}).get("orchestration") is not None:
        from openrsi.runtime.emerge import attach_emerge

        agent, tools = attach_emerge(
            agent,
            tools,
            robot,
            workflow,
            services,
            directory,
            {**orchestration, "verifier_role": config["emerge"]["verifier_role"]},
            loader,
        )
    elif "planning" in config:
        from openrsi.runtime.planning import attach_planning

        agent = attach_planning(agent, tools, config["planning"], services, directory)
    runner = AgentRunner(
        workflow=workflow,
        recorder=getattr(services, "recorder", None),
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
    from openrsi.runtime.run_paths import configured_output

    output = configured_output(config, args)
    workflow = builtin_methods().build(config.get("method"), context_kind="agent")
    registry = builtin_registry()
    if args.dry_run and any(s.adapter == "attached_benchmark" for s in definitions.values()):
        from openrsi.runtime.hosts.robodojo_agent import preview_adapter

        registry.register("attached_benchmark", preview_adapter)
    with ServiceRuntime(definitions, bindings, registry) as services:
        if args.dry_run:
            print(
                json.dumps(
                    {
                        "bindings": services.describe(),
                        "agent": config["agent"],
                        "method": config.get("method", {"name": "agent"}),
                        "execution": "not_started",
                        "output": str(output),
                    },
                    indent=2,
                )
            )
            return 0
        print(f"Experiment output: {output}", flush=True)
        execute_agent(config, services, output, workflow=workflow)

    return 0


def execute_agent(config, services, output, *, workflow=None, reset=None, cancel=None):
    """Shared entry for standalone and simulator-hosted agent runs."""
    output = Path(output)
    output.mkdir(parents=True, exist_ok=True)
    recording = ExperimentRecorder(
        output, config, mode=config.get("recording", {}).get("mode", "standard")
    )
    episode = recording.episode()
    services.recorder = episode
    reason, verdict, result, runner = "error", None, None, None
    try:
        environment, runner = assemble(config, services, episode.directory, workflow=workflow)
        if cancel is not None:
            runner.cancel = cancel
        environment.reset(**(reset or {}))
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
        env_role = config.get("environment_role", "environment")
        if "result" in services.bindings[env_role].operations:
            verdict = environment.client.call(operation="result")
        save_environment_artifacts(environment, services, config, episode)
        reason = result.status
        return {
            "agent": asdict(result),
            "benchmark": asdict(verdict) if verdict is not None else None,
        }
    except BaseException as exc:
        reason = "interrupted" if isinstance(exc, KeyboardInterrupt) else "error"
        episode.event("runtime", "execution.failed", data={"error_type": type(exc).__name__})
        raise
    finally:
        try:
            if runner is not None:
                save_agent_artifacts(runner, episode.directory)
        finally:
            episode.finish(
                reason,
                verdict=verdict,
                source="benchmark.result" if verdict is not None else None,
                metrics={"decisions": result.decisions, "tool_calls": result.tool_calls}
                if result
                else {},
            )
            recording.finish(reason)
            # Finish native sessions before removing their temporary working files.
            try:
                services.close()
            finally:
                recording.close()


def save_environment_artifacts(environment, services, config, episode):
    env_role = config.get("environment_role", "environment")
    if "execution_trace" not in services.bindings[env_role].operations:
        # Canonical benchmark previews are finalized by ExperimentRecorder for all methods.
        return
    trajectory = environment.client.call(operation="execution_trace")
    from openrsi.analysis.episode_video import write_episode_video

    media = episode.experiment.root / "media" / episode.episode_id
    media.mkdir(parents=True, exist_ok=True)
    write_episode_video(trajectory, media / "trajectory.mp4")
    transitions = trajectory.get("transitions", [])
    atomic_json(
        media / "frames.json",
        {
            "fps": 20,
            "timebase": "recorded_control_steps_not_wall_clock",
            "frames": [{"frame": 0, "control_step": 0}]
            + [
                {"frame": i + 1, "control_step": t.get("step", i + 1)}
                for i, t in enumerate(transitions)
            ],
        },
    )
    episode.event(
        "runtime",
        "media.created",
        data={
            "video": str((media / "trajectory.mp4").relative_to(episode.experiment.root)),
            "frames": str((media / "frames.json").relative_to(episode.experiment.root)),
        },
    )


def save_agent_artifacts(runner, directory):
    """Save a final state only; per-decision and tool evidence is already incremental."""
    recorder = getattr(runner, "recorder", None)
    if recorder is None:
        return
    recorder.event(
        "runtime", "capabilities.registered", data={"capabilities": runner.tools.specifications()}
    )
    recorder.event(
        "runtime", "memory.finalized", data={"unit_ids": [u.id for u in runner.memory.units()]}
    )
    if getattr(runner, "experience", None) is not None:
        recorder.event(
            "runtime",
            "experience.snapshot",
            data={
                "before": runner.experience_snapshot,
                "after": runner.experience.corpus.snapshot(),
                "reads": runner.experience.reads,
            },
        )
        if runner.experience.mode == "evaluate":
            runner.experience.corpus.verify(runner.experience_snapshot)
