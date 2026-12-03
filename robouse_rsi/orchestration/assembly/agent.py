from pathlib import Path

from robouse_rsi.config.orchestration.extensions import validate_extension
from robouse_rsi.config.orchestration.plan_control import configured_control, control_settings
from robouse_rsi.context.knowledge.corpus import CorpusAccess, ExperienceCorpus
from robouse_rsi.context.memory.tool_memory import ToolMemory
from robouse_rsi.core.decisions import Capability, ToolOutcome
from robouse_rsi.execution.actions.capabilities import RobotCapabilities, register_primitive
from robouse_rsi.execution.policies.bindings import bind_policy
from robouse_rsi.execution.skills.policy import register_policy_skill
from robouse_rsi.execution.tools import ModelAPI
from robouse_rsi.execution.tools.capabilities import CapabilityRegistry
from robouse_rsi.execution.tools.experience import register_experience_tools
from robouse_rsi.orchestration.agents import ModelAgent
from robouse_rsi.orchestration.assembly.components import AgentComponents
from robouse_rsi.orchestration.assembly.decision import agent_policy
from robouse_rsi.orchestration.registry import builtin_workflows
from robouse_rsi.robotics.representations.chunks import native_chunk
from robouse_rsi.runtime.services.roles import ServiceEnvironment, ServiceEnvironmentCodec
from robouse_rsi.utils.plugins import instantiate_extension, load_factory


def assemble(config, services, directory, *, workflow=None, session=None):
    """Select an assembly recipe, then run it through the shared decision runtime."""
    if workflow is None:
        workflow = builtin_workflows().build(config.get("method"), context_kind="agent")
    validate_workflow_capabilities(config, workflow)
    spec = config.get("assembly")
    if spec is None:
        builder = build_components
        settings = {}
    else:
        builder = load_factory(spec["factory"])
        settings = spec.get("settings", {})
    components = builder(
        config, services, directory, workflow=workflow, session=session, **settings
    )
    if not isinstance(components, AgentComponents):
        raise TypeError("Assembly factory must return AgentComponents")
    runner = components.runner(
        recorder=getattr(services, "recorder", None),
        max_decisions=config.get("max_decisions", 100),
        max_tool_calls=config.get("max_tool_calls", 100),
        call_options=lambda turn: {"directory": str(Path(directory) / f"decision-{turn:04d}")},
    )
    return components.environment, runner


def build_components(config, services, directory, *, workflow, session=None):
    """Default Python recipe. Builders can reuse each function independently."""
    environment, robot = build_robot(config, services, session=session)
    tools = register_capabilities(config, services, robot, environment)
    memory, access, snapshot = build_memory(config, tools, directory)
    from robouse_rsi.orchestration.assembly.delegation import register_delegates

    register_delegates(config, services, tools, robot)
    context = build_context(config, services, memory)
    from robouse_rsi.execution.tools.context import register_context_tools

    register_context_tools(tools, context)
    agent = build_agent(config, services, tools)
    agent = attach_code_session(config, agent, tools, robot, environment, directory)
    agent, tools = bind_workflow(config, agent, tools, robot, workflow, services, directory)
    return AgentComponents(
        environment=environment,
        agent=agent,
        tools=tools,
        memory=memory,
        workflow=workflow,
        observe=robot.observe,
        episode_done=robot.done,
        experience=access,
        experience_snapshot=snapshot,
        context_builder=context,
    )


def build_robot(config, services, *, session=None):
    environment = ServiceEnvironment(
        services.role(config.get("environment_role", "environment"), session=session)
    )
    policies = {
        name: bind_policy(services, definition, name, session=session)
        for name, definition in config.get("policies", {}).items()
    }
    return environment, RobotCapabilities(environment, ServiceEnvironmentCodec(), policies=policies)


def build_agent(config, services, tools):
    if "factory" in config["agent"]:
        from robouse_rsi.orchestration.agents.configured import ConfiguredAgent

        spec = {
            key: config["agent"][key] for key in ("factory", "settings") if key in config["agent"]
        }
        policy = agent_policy(config["agent"])
        agent = instantiate_extension(
            validate_extension(spec),
            spec.get("settings", {}),
            requires=("decide",),
            services=services,
            tools=tools,
            policy=policy,
        )
        return ConfiguredAgent(agent, policy)
    agent_type = ModelAgent
    if config["agent"].get("kind") == "native_tools":
        from robouse_rsi.orchestration.agents.native_tools import NativeToolAgent

        agent_type = NativeToolAgent
    agent = agent_type(services.role(config["agent"]["role"]), agent_policy(config["agent"]))
    if "replay" in config:
        from robouse_rsi.orchestration.agents.grounded_plan import GroundedPlanAgent, validate_plan

        validate_plan(config["replay"]["plan"], tools.specifications())
        agent = GroundedPlanAgent(**config["replay"])
    return agent


def build_context(config, services, memory):
    from robouse_rsi.context.assembly.builder import MemoryContext

    spec = config.get("context_builder")
    if spec is None:
        return MemoryContext(memory)
    return instantiate_extension(
        validate_extension(spec),
        spec.get("settings", {}),
        requires=("build",),
        memory=memory,
        services=services,
    )


def bind_workflow(config, agent, tools, robot, workflow, services, directory):
    """Bind optional checks and planning before the workflow starts."""
    loader = _configure_verification(config, services, workflow)
    control = configured_control(config)
    if control is None and getattr(workflow, "control_settings", None) is not None:
        control = control_settings(workflow.control_settings)
    if control is not None:
        from robouse_rsi.orchestration.assembly.plan_control import attach_plan_control
        from robouse_rsi.orchestration.planning.control import PlanController

        controller = PlanController(control)
        agent, tools = attach_plan_control(
            agent, tools, robot, controller, services, directory, control, loader
        )
        workflow.bind_controller(controller)
    elif "planning" in config:
        from robouse_rsi.orchestration.planning.tools import attach_planning

        agent = attach_planning(agent, tools, config["planning"], services, directory)
    return agent, tools


def register_capabilities(config, services, robot, environment):
    tools = CapabilityRegistry()
    if "perception" in config:
        from robouse_rsi.execution.tools.perception import register_segmentation

        perception = config["perception"]
        register_segmentation(
            tools,
            services.role(perception["role"]),
            robot.observe,
            cameras=perception["cameras"],
            source=services.role(perception["source_role"])
            if perception.get("source_role")
            else None,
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
        from robouse_rsi.execution.tools.registry import BY_OPERATION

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


def build_memory(config, tools, directory):
    from robouse_rsi.context.selection.factory import build_selector

    memory_settings = config.get("memory", {})
    control = configured_control(config)
    selection = build_selector(memory_settings, full_history=bool(control and control["context"]))
    memory = ToolMemory(selection)
    memory.reset(maximum=memory_settings.get("maximum"))
    access = None
    snapshot = None
    if "experience" in config:
        experience_settings = config["experience"]
        corpus = ExperienceCorpus(experience_settings["root"])
        if experience_settings.get("mode", "evaluate") == "explore" or experience_settings.get(
            "initialize_empty", False
        ):
            corpus.root.mkdir(parents=True, exist_ok=True)
        snapshot = corpus.snapshot()
        if experience_settings.get("snapshot") is not None:
            corpus.verify(experience_settings["snapshot"])
        access = CorpusAccess(
            corpus,
            directory,
            mode=experience_settings.get("mode", "evaluate"),
            cell=experience_settings.get("cell"),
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
    if "knowledge" in config and "code_session" not in config:
        from robouse_rsi.context.knowledge.workspace import WorkspaceKnowledge
        from robouse_rsi.execution.tools.knowledge import register_knowledge_tools

        knowledge = dict(config["knowledge"])
        publication = knowledge.pop("publication", "agent")
        register_knowledge_tools(tools, WorkspaceKnowledge(**knowledge), publication=publication)
    return memory, access, snapshot


def validate_workflow_capabilities(config, workflow):
    """Reject missing hooks before creating tools, code sessions or services."""
    verification = "emerge" in config or "verification" in config
    if getattr(workflow, "requires_verification", False) and not verification:
        raise ValueError("Selected workflow requires verification settings")
    required = {"configure_verification"} if verification else set()
    control = configured_control(config)
    if control is not None:
        required.add("bind_controller")
        configured = getattr(workflow, "control_settings", None)
        configured = control_settings(configured) if configured is not None else None
        if "emerge" not in config and configured != control:
            raise ValueError("Selected workflow does not expose the configured plan control")
    missing = sorted(name for name in required if not callable(getattr(workflow, name, None)))
    if missing:
        raise ValueError(
            f"Workflow must implement {', '.join(missing)} for the selected capabilities"
        )


def _configure_verification(config, services, workflow):
    verification_key = "emerge" if "emerge" in config else "verification"
    if verification_key not in config:
        return None
    from robouse_rsi.context.knowledge.documents import SkillsLoader
    from robouse_rsi.evaluation.verification.subgoal import SubgoalVerifier

    settings = dict(config[verification_key])
    extension = settings.pop("evaluator", None)
    policy = agent_policy(config["agent"])
    role = settings.pop("verifier_role", None)
    if extension is None:
        verifier = SubgoalVerifier(services.role(role), policy)
    else:
        verifier = instantiate_extension(
            validate_extension(extension),
            extension.get("settings", {}),
            requires=("verify",),
            services=services,
            policy=policy,
        )
    workspace = settings.pop("workspace", None)
    loader = SkillsLoader(
        Path(workspace) if workspace else None,
        getattr(workflow, "verification_documents", None),
    )
    skills = loader.load_skills_for_context([s["name"] for s in loader.list_skills()])
    workflow.configure_verification(verifier, skills=skills, **settings)
    return loader


def attach_code_session(config, agent, tools, robot, environment, directory):
    if "code_session" not in config:
        return agent
    from robouse_rsi.config.context.knowledge import knowledge_settings
    from robouse_rsi.context.knowledge.workspace import WorkspaceKnowledge
    from robouse_rsi.execution.code.configuration import code_session_options
    from robouse_rsi.execution.code.session import PersistentCodeSession, SessionAgent
    from robouse_rsi.execution.tools.knowledge import register_knowledge_tools

    environment_service = config["bindings"][config.get("environment_role", "environment")][
        "service"
    ]
    same_scene_reset = config["services"][environment_service]["adapter"] == "attached_benchmark"
    options = code_session_options(config["code_session"])
    spec = knowledge_settings(config)
    publication = spec.pop("publication", "agent")
    knowledge = WorkspaceKnowledge(**spec)
    for key in ("knowledge_root", "frozen_root", "knowledge_access"):
        options.pop(key, None)
    options["publication"] = publication
    register_knowledge_tools(tools, knowledge, publication=publication)
    code_session = PersistentCodeSession(
        robot,
        Path(directory) / "programs",
        knowledge=knowledge,
        reset_scene=(lambda: environment.reset()) if same_scene_reset else None,
        **options,
    )
    code_session.register(tools, include_knowledge=False)
    return SessionAgent(agent, code_session)
