"""Assemble EMERGE algorithms and persist episode state through existing records."""

import json
from pathlib import Path

from openrsi.core.decisions import Capability, ToolOutcome
from openrsi.evaluation.verification.emerge import EmergeVerifier
from openrsi.orchestration.agents.emerge import EmergeAgent
from openrsi.orchestration.planning.emerge import EmergeState
from openrsi.utils.io.json import atomic_json
from openrsi.utils.serialization import plain


def attach_emerge(agent, tools, robot, workflow, services, directory, settings, loader):
    root = Path(directory) / "method-state" / "emerge"

    def persist(state):
        root.mkdir(parents=True, exist_ok=True)
        state = plain(state)
        atomic_json(root / "state.json", state)
        atomic_json(root / "view.json", {k: v for k, v in state.items() if k != "history"})
        lines = ["# PLAN", f"Mode: {state['mode']}", f"Revision: {state['revision']}"]
        for step in state["steps"]:
            lines += [
                f"\n## {step['id']} [{step['status']}] {step['target_change']}",
                "Objects: " + ", ".join(step["objects"]),
                "Preconditions: " + "; ".join(step["preconditions"]),
                "Completion criteria: " + "; ".join(step["criteria"]),
                "Evidence: " + str(step["evidence"]),
            ]
        lines += ["\n## Recovery stack", json.dumps(state["recovery_stack"], ensure_ascii=False)]
        (root / "PLAN.md").write_text("\n".join(lines), encoding="utf-8")
        (root / "MEMORY.md").write_text(
            "# Current scene facts\n" + json.dumps(state["facts"], ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
        (root / "HISTORY.md").write_text(
            "# Episode history\n"
            + "\n".join(json.dumps(e, ensure_ascii=False) for e in state["history"]),
            encoding="utf-8",
        )
        if services.recorder is not None:
            services.recorder.event("runtime", "emerge.state", data=state)

    state = EmergeState(
        persist=persist,
        compact_after=settings.get("compact_after", 12),
        history_tail=settings.get("history_tail", 2),
    )
    delegate = EmergeVerifier(services.role(settings["verifier_role"]))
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
        monitor_every_steps=settings.get("monitor_every_steps", 1),
        monitor_tolerance_rad=settings.get("monitor_tolerance_rad", 0.01),
    )
    robot.execution_observer = workflow.after_step
    if settings.get("perception_role"):
        from openrsi.orchestration.assembly.perception import register_perception

        register_perception(tools, services, robot, state, root, settings)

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
    steps = {"type": "array", "minItems": 1, "maxItems": 32, "items": step}
    register(
        "emerge.plan",
        "Create an observed, explicit multi-step plan.",
        {"steps": steps},
        ["steps"],
        lambda a, c: state.plan(a["steps"]),
    )
    register(
        "plan.revise",
        "Revise unfinished work while retaining completed steps.",
        {"steps": steps},
        ["steps"],
        lambda a, c: state.plan(a["steps"], revise=True),
    )
    register(
        "plan.read",
        "Read the plan, current step and recovery stack.",
        {},
        [],
        lambda a, c: state.view(),
    )
    register(
        "plan.push",
        "Enter a new local recovery branch.",
        {"goal": {"type": "string"}, "kind": {"enum": ["recovery"]}},
        ["goal", "kind"],
        lambda a, c: state.push_recovery(a["goal"]),
    )
    register(
        "plan.resolve",
        "Resolve only with a matching passed verification.",
        {
            "status": {"enum": ["completed", "failed", "abandoned"]},
            "evidence": {"type": "string", "minLength": 1},
        },
        ["status", "evidence"],
        lambda a, c: state.resolve(**a),
    )
    register(
        "emerge.mode",
        "Switch planning/execution permissions.",
        {"mode": {"enum": ["planning", "execution"]}},
        ["mode"],
        lambda a, c: state.switch(a["mode"]),
    )

    def documentation(a, context):
        spec = next((s for s in tools.specifications() if s.name == a["name"]), None)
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
            "skill_document": loader.load_skill("operational") or "",
        }
        state.load_tool(spec.name, detail)
        return detail

    register(
        "emerge.tool",
        "Read a selected tool's full parameters, preconditions and expected result.",
        {"name": {"type": "string"}},
        ["name"],
        documentation,
    )

    def update_fact(a, context):
        if a["source_step"] > context.observation.step:
            raise ValueError("A fact cannot cite a future observation")
        return state.fact(**a)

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

    class GuardedTools:
        def specifications(self):
            return tools.specifications()

        def resolve(self, call):
            spec, handler = tools.resolve(call)
            if spec.effect not in ("motion", "policy"):
                return spec, handler

            def execute(arguments, context):
                blocked = workflow.before_tool(spec.name, arguments, context)
                if blocked is not None:
                    return blocked
                before = robot.observe().step
                try:
                    result = handler(arguments, context)
                except Exception as exc:
                    result = ToolOutcome(
                        "error",
                        robot.observe().step - before,
                        {"error_type": type(exc).__name__, "error": str(exc)},
                    )
                return workflow.after_tool(result)

            return spec, execute

    return EmergeAgent(agent, state), GuardedTools()
