"""Configuration assembly for the generic decision/tool runner."""

import json
from dataclasses import asdict
from pathlib import Path

from openrsi.config.agent import validate_config
from openrsi.config.documents import load_mapping
from openrsi.core.decisions import Capability, ToolOutcome
from openrsi.execution.actions.capabilities import RobotCapabilities, register_primitive
from openrsi.execution.policies.bindings import bind_policy
from openrsi.execution.skills.policy import register_policy_skill
from openrsi.execution.tools import ModelAPI
from openrsi.execution.tools.capabilities import CapabilityRegistry
from openrsi.execution.tools.experience import register_experience_tools
from openrsi.memory.selection.recent import RecentInteractionView
from openrsi.memory.selection.trajectory import AnchoredTrajectoryView
from openrsi.memory.storage.corpus import CorpusAccess, ExperienceCorpus
from openrsi.memory.tool_memory import ToolMemory
from openrsi.orchestration.agents import ModelAgent
from openrsi.orchestration.agents.runner import AgentRunner
from openrsi.orchestration.assembly.decision import decision_policy
from openrsi.orchestration.registry import builtin_methods
from openrsi.robotics.representations.chunks import native_chunk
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
    validate_workflow_capabilities(config, workflow)
    environment = ServiceEnvironment(
        services.role(config.get("environment_role", "environment"), session=session)
    )
    codec = ServiceEnvironmentCodec()
    policies = {}
    for name, definition in config.get("policies", {}).items():
        policies[name] = bind_policy(services, definition, name, session=session)
    robot = RobotCapabilities(environment, codec, policies=policies)
    tools = _register_capabilities(config, services, robot, environment)
    memory, access, snapshot = _configure_memory(config, tools, directory)
    agent_type = ModelAgent
    if config["agent"].get("kind") == "native_tools":
        from openrsi.orchestration.agents.native_tools import NativeToolAgent

        agent_type = NativeToolAgent
    agent = agent_type(
        services.role(config["agent"]["role"]), decision_policy(config["agent"]["policy"])
    )
    if "replay" in config:
        from openrsi.orchestration.agents.grounded_plan import GroundedPlanAgent, validate_plan

        validate_plan(config["replay"]["plan"], tools.specifications())
        agent = GroundedPlanAgent(**config["replay"])
    orchestration, loader = _configure_verification(config, services, workflow)
    agent = _attach_code_session(config, agent, tools, robot, environment, directory)
    if config.get("emerge", {}).get("orchestration") is not None:
        from openrsi.orchestration.assembly.emerge import attach_emerge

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
        from openrsi.orchestration.planning.tools import attach_planning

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


def _register_capabilities(config, services, robot, environment):
    tools = CapabilityRegistry()
    if "perception" in config:
        from openrsi.execution.tools.perception import register_segmentation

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
    if config.get("policies"):
        robot.register_policy(tools, max_steps=config.get("max_policy_steps", 100))
    for definition in config.get("skills", []):
        register_policy_skill(tools, robot, definition)
    # Share the same execution session with the environment when roles share a service.
    for definition in config.get("primitives", []):
        client = services.role(definition["role"], session=environment.client.session)
        api = ModelAPI(service=client)
        operation = definition["operation"]
        from openrsi.execution.tools.registry import BY_OPERATION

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
    return tools


def _configure_memory(config, tools, directory):
    settings = config.get("memory", {})
    strategy = settings.get("strategy", "full")
    if strategy == "anchored":
        selection = AnchoredTrajectoryView(settings.get("count", 25), retain_latest=True)
    elif strategy == "recent":
        selection = RecentInteractionView(settings.get("count", 20))
    else:
        selection = None
    memory = ToolMemory(selection)
    memory.reset(maximum=settings.get("maximum"))
    access = None
    snapshot = None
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
    return memory, access, snapshot


def validate_workflow_capabilities(config, workflow):
    """Reject missing hooks before creating tools, code sessions or services."""
    verification = "emerge" in config or "verification" in config
    if getattr(workflow, "requires_verification", False) and not verification:
        raise ValueError("Selected workflow requires verification settings")
    required = {"configure_verification"} if verification else set()
    if "orchestration" in config.get("emerge", {}):
        required.update({"configure_orchestration", "before_tool", "after_step", "after_tool"})
    missing = sorted(name for name in required if not callable(getattr(workflow, name, None)))
    if missing:
        raise ValueError(
            f"Workflow must implement {', '.join(missing)} for the selected capabilities"
        )


def _configure_verification(config, services, workflow):
    verification_key = "emerge" if "emerge" in config else "verification"
    if verification_key not in config:
        return None, None
    from openrsi.config.execution_features import EMERGE_PROMPTS
    from openrsi.evaluation.verification.subgoal import SubgoalVerifier
    from openrsi.memory.knowledge.documents import SkillsLoader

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
    return orchestration, loader


def _attach_code_session(config, agent, tools, robot, environment, directory):
    if "code_session" not in config:
        return agent
    from openrsi.execution.code.configuration import code_session_options
    from openrsi.execution.code.session import PersistentCodeSession, SessionAgent

    environment_service = config["bindings"][config.get("environment_role", "environment")][
        "service"
    ]
    same_scene_reset = config["services"][environment_service]["adapter"] == "attached_benchmark"
    code_session = PersistentCodeSession(
        robot,
        Path(directory) / "programs",
        reset_scene=(lambda: environment.reset()) if same_scene_reset else None,
        **code_session_options(config["code_session"]),
    )
    code_session.register(tools)
    return SessionAgent(agent, code_session)


def run_from_options(args):
    config = load_mapping(args.config)
    definitions, bindings = validate_config(config)
    from openrsi.runtime.run_paths import configured_output

    output = configured_output(config, args)
    workflow = builtin_methods().build(config.get("method"), context_kind="agent")
    validate_workflow_capabilities(config, workflow)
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
    from openrsi.evaluation.records.episode_video import write_episode_video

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
