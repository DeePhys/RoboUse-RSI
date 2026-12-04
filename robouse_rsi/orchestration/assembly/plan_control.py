from dataclasses import replace
from pathlib import Path

from robouse_rsi.config.orchestration.plan_control import control_tools
from robouse_rsi.core.decisions import Capability, ToolOutcome
from robouse_rsi.evaluation.verification.plan import PlanVerifier
from robouse_rsi.execution.tools.guards import GuardedTools
from robouse_rsi.orchestration.agents.native_tools import NativeToolAgent
from robouse_rsi.orchestration.agents.planned import PlannedAgent
from robouse_rsi.orchestration.planning.verified_plan import VerifiedPlan
from robouse_rsi.runtime.recording.plan import PlanRecorder


def attach_plan_control(agent, tools, robot, workflow, services, directory, settings, loader):
    root = Path(directory) / "method-state" / settings["record_name"]
    persist = PlanRecorder(root, services, settings["record_name"] + ".state")
    checks = settings["checks"]
    names = settings["tool_names"]

    state = VerifiedPlan(
        persist=persist,
        **settings["context"],
        **settings["plan"],
        max_depth=settings["recovery"]["max_depth"],
    )
    delegate = PlanVerifier(
        services.role(checks["verifier_role"]),
        **({"instructions": checks["instructions"]} if "instructions" in checks else {}),
    )
    count = 0

    def verify(stage, observation, goal, **kwargs):
        nonlocal count
        count += 1
        return delegate.verify(
            stage,
            observation,
            goal,
            **kwargs,
            directory=str(root / f"delegate-{count:05d}-{stage}"),
        )

    workflow.configure_orchestration(
        state,
        verify,
        robot.observe,
        monitor_every_steps=checks["monitor_every_steps"],
        monitor_tolerance_rad=checks["monitor_tolerance_rad"],
    )
    if checks["during_execution"]:
        robot.execution_observer = workflow.after_step
    if settings["perception"]:
        from robouse_rsi.orchestration.assembly.perception import register_perception

        register_perception(
            tools,
            services,
            robot,
            state,
            root,
            {**settings["perception"], "tool_name": names["perceive"]},
        )

    def register(name, description, properties, required, call):
        schema = {
            "type": "object",
            "additionalProperties": False,
            "properties": properties,
            "required": required,
        }

        def invoke(arguments, context):
            value = call(arguments, context)
            return ToolOutcome("completed", data={"value": value})

        tools.register(Capability(name, description, schema), invoke)

    strings = {"type": "array", "items": {"type": "string"}}
    step = {
        "type": "object",
        "additionalProperties": False,
        "properties": {
            "objects": strings,
            "target_change": {"type": "string"},
            "criteria": {**strings, "minItems": 1},
            "preconditions": strings,
        },
        "required": ["objects", "target_change", "criteria", "preconditions"],
    }
    steps = {"type": "array", "minItems": 1, "maxItems": state.max_steps, "items": step}
    register(
        names["create"],
        "Create an observed, explicit multi-step plan.",
        {"steps": steps},
        ["steps"],
        lambda arguments, context: state.plan(arguments["steps"]),
    )
    register(
        "plan.revise",
        "Revise unfinished work while retaining completed steps.",
        {"steps": steps},
        ["steps"],
        lambda arguments, context: state.plan(arguments["steps"], revise=True),
    )
    register(
        "plan.read",
        "Read the plan, current step and recovery stack.",
        {},
        [],
        lambda arguments, context: state.view(),
    )
    register(
        "plan.push",
        "Enter a new local recovery branch.",
        {"goal": {"type": "string"}, "kind": {"enum": ["recovery"]}},
        ["goal", "kind"],
        lambda arguments, context: state.push_recovery(arguments["goal"]),
    )
    register(
        "plan.resolve",
        "Resolve only with a matching passed verification.",
        {
            "status": {"enum": ["completed", "failed", "abandoned"]},
            "evidence": {"type": "string", "minLength": 1},
        },
        ["status", "evidence"],
        lambda arguments, context: state.resolve(**arguments),
    )
    register(
        names["mode"],
        "Switch planning/execution permissions.",
        {"mode": {"enum": ["planning", "execution"]}},
        ["mode"],
        lambda arguments, context: state.switch(arguments["mode"]),
    )

    def documentation(arguments, context):
        spec = next((s for s in tools.specifications() if s.name == arguments["name"]), None)
        if spec is None:
            raise ValueError("Unknown tool")
        goal = state.active() or {}
        detail = {
            "name": spec.name,
            "parameters": dict(spec.parameters),
            "effect": spec.effect,
            "description": spec.description,
            "preconditions": goal.get("preconditions", []),
            "expected_results": goal.get("criteria", []),
            "skill_document": checks.get(
                "tool_instructions", (loader.load_skill("operational") or "") if loader else ""
            ),
        }
        state.load_tool(spec.name, detail)
        return detail

    register(
        names["tool"],
        "Read a selected tool's full parameters, preconditions and expected result.",
        {"name": {"type": "string"}},
        ["name"],
        documentation,
    )

    def update_fact(arguments, context):
        if arguments["source_step"] > context.observation.step:
            raise ValueError("A fact cannot cite a future observation")
        return state.fact(**arguments)

    register(
        "memory.fact",
        "Update a current scene fact from cited observations; reject stale values.",
        {
            "key": {"type": "string"},
            "value": {},
            "evidence": {"type": "string", "minLength": 1},
            "source_step": {"type": "integer", "minimum": 0},
        },
        ["key", "value", "evidence", "source_step"],
        update_fact,
    )

    # Enabling control grants only its own management tools. Keep the method's
    # existing action and memory permissions, instructions and session type.
    agent.policy = replace(
        agent.policy,
        allowed_tools=tuple(dict.fromkeys((*agent.policy.allowed_tools, *control_tools(settings)))),
    )
    planned = PlannedAgent(agent, state, settings, tools)
    guarded = GuardedTools(
        tools,
        workflow,
        robot.observe,
        context=(lambda: {settings["record_name"]: planned.context()})
        if isinstance(agent, NativeToolAgent)
        else None,
    )
    return planned, guarded
