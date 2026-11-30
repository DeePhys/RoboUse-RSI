"""EMERGE's state/permission/verification contracts, without native-model claims."""

import json

import pytest
from external_assets import asset_file

from robouse_rsi.orchestration.planning.verified_plan import VerifiedPlan as EmergeState


def step(goal):
    return {
        "objects": ["fixture TCP"],
        "target_change": goal,
        "criteria": [goal],
        "preconditions": ["Robot state is observed"],
    }


def passed():
    return {
        "verdict": "passed",
        "reason": "fixture observation",
        "evidence": ["observed"],
        "changes": [],
    }


def test_completion_needs_verification_and_recovery_preserves_progress():
    state = EmergeState()
    state.plan([step("first"), step("second")])
    with pytest.raises(ValueError, match="verification"):
        state.resolve("completed", "tool returned success")
    state.checked("post", passed(), step=1, goal=state.active())
    state.resolve("completed", "first criterion observed")
    parent = state.active()
    state.push_recovery("object displaced")
    assert state.steps[0]["status"] == "completed" and state.active()["kind"] == "recovery"
    state.checked("post", passed(), step=2, goal=state.active())
    state.resolve("completed", "remedy observed")
    assert state.active()["id"] == parent["id"]
    state.plan([step("revised second")], revise=True)
    assert state.steps[0]["status"] == "completed"
    assert state.active()["target_change"] == "revised second"


def test_mode_requires_tool_detail_and_new_facts_reject_old_values():
    state = EmergeState()
    state.plan([step("fixture")])
    with pytest.raises(ValueError, match="documentation"):
        state.switch("execution")
    state.load_tool("move", {"parameters": {"type": "object"}})
    assert not state.can_execute("move")
    state.switch("execution")
    assert state.can_execute("move") and not state.can_execute("other")
    state.fact("object", "old", "camera", 1)
    state.fact("object", "new", "new camera", 2)
    with pytest.raises(ValueError, match="stale"):
        state.fact("object", "old", "archived camera", 1)
    assert state.facts["object"]["value"] == "new"
    state.reset()
    assert not state.steps and not state.facts and not state.loaded


def test_specialist_context_has_no_main_history_or_tools():
    from test_native_methods import Service

    from robouse_rsi.core.types import Observation
    from robouse_rsi.evaluation.verification.plan import PlanVerifier as EmergeVerifier

    service = Service(passed())
    verifier = EmergeVerifier(service)
    verifier.verify("pre", Observation("fixture", 0), step("goal"), proposed={"tool": "move"})
    prompt = service.requests[0]["prompt"]
    assert '"history": []' in prompt and '"capabilities": []' in prompt
    assert '"stage": "pre"' in prompt
    service.result = {**passed(), "repair_action": "must not be accepted"}
    with pytest.raises(Exception, match="Additional properties"):
        verifier.verify("during", Observation("fixture", 1), step("goal"))


def test_orchestration_rejects_unsupported_context_and_imagination_before_startup():
    from robouse_rsi.config.agent import validate_config

    config = json.loads(
        asset_file("robouse_rsi/config/emerge.orchestration.example.json").read_text()
    )
    config["memory"] = {"strategy": "recent", "count": 2}
    with pytest.raises(ValueError, match="full memory"):
        validate_config(config)
    config["memory"] = {"strategy": "full"}
    config["planning"]["imagination"] = {"predictor_role": "unconfigured"}
    with pytest.raises(ValueError, match="does not yet bind Cosmos"):
        validate_config(config)


@pytest.mark.parametrize("shared_recipe", [False, True])
def test_runtime_plan_advances_only_after_checks_and_returns_from_recovery(
    tmp_path, monkeypatch, shared_recipe
):
    from test_native_methods_recording import Scene, call, finish

    from robouse_rsi.config.agent import validate_config
    from robouse_rsi.core.recording import record_evidence
    from robouse_rsi.core.services import BaseAdapter
    from robouse_rsi.integrations.benchmarks.libero_standard import StandardLiberoCodec
    from robouse_rsi.integrations.benchmarks.protocol import BenchmarkSession
    from robouse_rsi.orchestration.assembly.agent import execute_agent
    from robouse_rsi.runtime.services import ServiceRuntime, builtin_registry

    scene = Scene()
    monkeypatch.setattr(
        "robouse_rsi.integrations.benchmarks.loading.load_benchmark",
        lambda *a, **k: BenchmarkSession("libero", scene, StandardLiberoCodec()),
    )
    cfg = json.loads(asset_file("robouse_rsi/config/emerge.example.json").read_text())
    cfg["emerge"].update(orchestration={"compact_after": 3, "history_tail": 1}, max_recoveries=3)
    if shared_recipe:
        from robouse_rsi.config.method import prepare_method

        cfg.pop("emerge")
        cfg["method"] = prepare_method("robouse_rsi/methods/emerge_policy/settings.yaml").config[
            "method"
        ]
        cfg["method"]["settings"]["control"]["context"] = {"compact_after": 3, "history_tail": 1}
    cfg["services"]["model"] = {"adapter": "fixture_model"}
    cfg["recording"] = {"dataset_root": str(tmp_path / "datasets")}
    cfg["max_decisions"] = cfg["max_tool_calls"] = 20
    cfg["agent"]["policy"]["allowed_tools"] += [
        "emerge.plan",
        "emerge.tool",
        "emerge.mode",
        "plan.revise",
    ]

    def action(x):
        return call("robot.execute_chunk", {"actions": [{"value": [x, 0, 0, 0, 0, 0, 0]}]})

    responses = iter(
        [
            call("emerge.plan", {"steps": [step("first movement"), step("second movement")]}),
            call("emerge.tool", {"name": "robot.execute_chunk"}),
            call("emerge.mode", {"mode": "execution"}),
            action(0.1),
            action(0.1),
            action(-0.1),
            action(0.2),
            finish(),
        ]
    )
    checks, operator_inputs = [], []

    class Model(BaseAdapter):
        operations = frozenset({"generate"})

        def call(self, operation, payload, options, context):
            record_evidence("llm", "request.submitted", **payload)
            if context.role == "verifier":
                evidence = json.loads(payload["prompt"].split("\n")[-1])
                stage = evidence["trigger"]["stage"]
                checks.append(stage)
                answer = passed()
                if len(checks) == 6:
                    answer = {
                        **answer,
                        "verdict": "failed",
                        "reason": "fixture target not attained",
                    }
            else:
                operator_inputs.append(payload)
                answer = next(responses)
            record_evidence("llm", "response.received", body={"raw_text": json.dumps(answer)})
            return answer

    registry = builtin_registry()
    registry.register("fixture_model", lambda _: Model())
    definitions, bindings = validate_config(cfg)
    root = tmp_path / "run"
    with ServiceRuntime(definitions, bindings, registry) as services:
        result = execute_agent(cfg, services, root)
    assert result["benchmark"]["steps"] == 4
    assert checks == ["pre", "during", "post"] * 4
    state_root = root / "episodes/episode_000/method-state/emerge"
    state = json.loads((state_root / "state.json").read_text())
    assert all(s["status"] == "completed" for s in state["steps"])
    assert not state["recovery_stack"]
    events = [h["event"] for h in state["history"]]
    assert "recovery.pushed" in events and "recovery.popped" in events
    assert "context.compacted" in events and (state_root / "HISTORY.md").stat().st_size
    assert "Completion criteria" in (state_root / "PLAN.md").read_text()
    assert "robot_state" in (state_root / "MEMORY.md").read_text()
    permitted = [
        a["properties"]["name"]["enum"][0]
        for a in operator_inputs[0]["schema"]["properties"]["calls"]["items"]["anyOf"]
    ]
    assert "robot.execute_chunk" not in permitted
    recovery_input = json.loads(operator_inputs[5]["prompt"].split("\n")[-1])["trigger"]["emerge"]
    assert recovery_input["steps"][0]["status"] == "completed"
    assert recovery_input["recovery_stack"]
    resumed = json.loads(operator_inputs[6]["prompt"].split("\n")[-1])["trigger"]["emerge"]
    assert not resumed["recovery_stack"] and resumed["active_goal"]["kind"] == "task"


def test_failed_precondition_blocks_execution_and_monitor_stops_remaining_controls():
    from test_native_methods import context
    from test_native_methods_recording import Scene

    from robouse_rsi.config.plan_control import control_settings
    from robouse_rsi.execution.actions.capabilities import RobotCapabilities
    from robouse_rsi.integrations.benchmarks.libero_standard import StandardLiberoCodec
    from robouse_rsi.orchestration.planning.control import PlanController
    from robouse_rsi.robotics.representations.chunks import native_chunk

    scene = Scene()
    scene.reset()
    robot = RobotCapabilities(scene, StandardLiberoCodec())
    state = EmergeState()
    state.plan([step("fixture move")])
    state.load_tool("move", {})
    state.switch("execution")
    workflow = PlanController(control_settings({"checks": {"verifier_role": "verifier"}}))

    def verify(stage, observation, goal, **kwargs):
        return {**passed(), "verdict": "failed", "reason": "fixture visible deviation"}

    workflow.configure_orchestration(state, verify, robot.observe)
    blocked = workflow.before_tool("move", {}, context(robot))
    assert blocked.executed_steps == 0 and scene.steps == 0
    state.recovery.clear()
    workflow.goal, workflow.blocked = state.active(), False
    robot.execution_observer = workflow.after_step
    result = robot._execute(native_chunk([{"value": [0.1, 0, 0, 0, 0, 0, 0]}] * 3), context(robot))
    assert result.executed_steps == 1 and scene.steps == 1
    assert result.status == "interrupted" and state.recovery
