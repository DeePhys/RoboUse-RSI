"""Plan branches and imagined evidence cannot silently become robot execution."""

import json
from types import SimpleNamespace

import pytest
from external_assets import asset_file

from robouse_rsi.core.decisions import Decision, DecisionInput, ToolCall, ToolExecutionContext
from robouse_rsi.core.types import Observation
from robouse_rsi.execution.tools.capabilities import CapabilityRegistry
from robouse_rsi.execution.tools.planning import register_planning
from robouse_rsi.orchestration.agents.planning import PlanningAgent
from robouse_rsi.orchestration.planning.state import PlanStack


def test_nested_recovery_returns_to_parent_and_roundtrips():
    history = []
    plans = PlanStack(persist=history.append)
    plans.push("Move cup")
    plans.push("Grasp cup")
    plans.push("Re-localize cup after slip", kind="recovery")
    plans.resolve("completed", "Cup visible at new position")
    assert plans.snapshot()["active"] == [1, 2]
    restored = PlanStack.from_snapshot(json.loads(json.dumps(plans.snapshot())))
    restored.resolve("completed", "Gripper closed and cup lifted")
    assert restored.snapshot()["active"] == [1]
    assert plans.snapshot()["active"] == [1, 2]
    assert len(history) == 4
    assert history[0]["active"] == [1]


def test_plan_claim_does_not_finish_agent():
    plans = PlanStack()
    plans.push("Task")
    plans.resolve("completed", "Model believes done")
    requests = []

    class Agent:
        def decide(self, request, **options):
            requests.append(request)
            return Decision("call")

    wrapper = PlanningAgent(Agent(), plans)
    assert wrapper.decide(DecisionInput(Observation("Task", 0))).kind == "call"
    assert requests[0].trigger["plan"]["nodes"][0]["status"] == "completed"


def test_invalid_state_and_depth():
    plans = PlanStack(max_depth=1)
    with pytest.raises(ValueError):
        plans.push("Fix", kind="recovery")
    plans.push("Task")
    with pytest.raises(ValueError):
        plans.push("Too deep")
    state = plans.snapshot()
    state["active"] = []
    with pytest.raises(ValueError):
        PlanStack.from_snapshot(state)
    with pytest.raises(ValueError):
        plans.resolve("completed", "")


def test_imagination_scores_candidates_without_control():
    calls = []
    tools = CapabilityRegistry()
    plans = PlanStack()

    def imagine(observation, candidate):
        calls.append(candidate)
        return {"predicted_frame": candidate["goal"]}

    register_planning(
        tools,
        plans,
        imagine=imagine,
        score=lambda obs, candidate, predicted: {"score": candidate["score"]},
    )
    call = ToolCall(
        "1",
        "plan.imagine",
        {"candidates": [{"goal": "left", "score": 0.1}, {"goal": "right", "score": 0.8}]},
    )
    capability, handler = tools.resolve(call)
    result = handler(
        call.arguments,
        ToolExecutionContext("1", Observation("Task", 0), lambda: False, lambda _: None),
    )
    assert capability.effect == "read" and result.executed_steps == 0
    assert result.data["predicted"] and result.data["selected_index"] == 1
    assert len(calls) == 2 and plans.snapshot()["nodes"] == []


def test_imagination_cancellation_and_invalid_scores():
    for cancelled, score in ((True, 0), (False, float("nan"))):
        tools = CapabilityRegistry()
        register_planning(
            tools, PlanStack(), imagine=lambda *a: {}, score=lambda *a: {"score": score}
        )
        call = ToolCall("1", "plan.imagine", {"candidates": [{}]})
        _, handler = tools.resolve(call)
        context = ToolExecutionContext(
            "1", Observation("Task", 0), lambda: cancelled, lambda _: None
        )
        if cancelled:
            assert handler(call.arguments, context).status == "cancelled"
        else:
            with pytest.raises(ValueError, match="finite"):
                handler(call.arguments, context)


def test_assembly_exposes_plans_to_emerge_and_persists_them(tmp_path):
    from robouse_rsi.config.agent import validate_config
    from robouse_rsi.orchestration.assembly.agent import assemble
    from robouse_rsi.runtime.services import ServiceRuntime, builtin_registry

    cfg = json.loads(asset_file("robouse_rsi/config/emerge.example.json").read_text())
    cfg["planning"] = {"max_depth": 8}
    definitions, bindings = validate_config(cfg)
    with ServiceRuntime(definitions, bindings, builtin_registry()) as services:
        _, runner = assemble(cfg, services, tmp_path)
        _, handler = runner.tools.resolve(
            ToolCall("1", "plan.push", {"goal": "Pick object", "kind": "task"})
        )
        handler({"goal": "Pick object", "kind": "task"}, SimpleNamespace())
        saved = json.loads((tmp_path / "method-state/plan.json").read_text())
        assert saved["active"] == [1]
        assert isinstance(runner.agent, PlanningAgent)
