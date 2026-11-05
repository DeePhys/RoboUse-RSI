"""Exercise monitoring decisions across memory, execution and optional plan rules."""

import ast
import json
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from openrsi.config.intervention import PlanRules
from openrsi.context.strategies import ICLContextStrategy
from openrsi.core.types import Action, ActionChunk, EpisodeResult, ExecutionReceipt, Observation
from openrsi.detection.pipeline import (
    DetectorMonitor,
    MonitorPipeline,
    monitor_result,
    risk_finding,
)
from openrsi.detection.types import DetectionInput, DetectionOutput
from openrsi.detection.vlm import detect as diagnose
from openrsi.intervention.pipeline import InterventionDecision, InterventionPipeline
from openrsi.memory.episode import InteractionMemory
from openrsi.runtime.episode import EpisodeRunner
from openrsi.runtime.recovery.robodojo import RoboDojoExecutionMixin
from openrsi.runtime.recovery.robotwin import RoboTwinExecutionMixin


class Codec:
    def reset(self, env):
        env.step = 0
        env.executed = []

    def observe(self, env):
        return Observation("pick", env.step, episode_step_limit=2)

    def episode_done(self, env):
        return env.step >= 2

    def action_schema(self, env):
        return {"control": {}}

    def result(self, env):
        return EpisodeResult(False, env.step, "finished")

    def execute(self, env, chunk):
        env.executed.append(chunk)
        env.step += 1
        return ExecutionReceipt(1, 1, "completed", final_step=env.step)


def episode(recommendation="recover", strategy=None, *, phase="before_execution", mode="active"):
    env, codec, memory = SimpleNamespace(), Codec(), InteractionMemory()
    policy = Mock()
    policy.predict_actions.return_value = ActionChunk((Action("robot", "control", {"value": 1}),))
    detector = DetectorMonitor(
        lambda request: DetectionOutput(request.metadata["phase"] == phase, None, "grasp stalled"),
        on_detected=recommendation,
    )
    runner = EpisodeRunner(
        environment=env,
        codec=codec,
        policy=policy,
        context=ICLContextStrategy(),
        memory=memory,
        monitor=MonitorPipeline(mode, (detector,)),
        intervention=InterventionPipeline((strategy,) if strategy else ()),
        max_replans=3,
    )
    return runner, env, memory, policy


@pytest.mark.parametrize("recommendation", ["interrupt", "recover", "replan", "terminate"])
def test_unhandled_active_event_stops_before_original_action(recommendation):
    runner, env, memory, _ = episode(recommendation)
    result = runner.run()
    assert result.status == "intervention_unhandled"
    assert env.executed == [] and result.steps == 0
    records = memory.records()
    assert len(records) == 1 and records[0].receipt.executed == 0
    assert records[0].intervention_events[0].details["recommendation"] == recommendation


def test_replan_has_memory_feedback_and_a_bound():
    strategy = Mock()
    strategy.intervene.return_value = InterventionDecision("replan", replan=True)
    runner, env, memory, policy = episode(strategy=strategy)
    result = runner.run()
    assert result.status == "intervention_replan_budget" and env.executed == []
    assert policy.predict_actions.call_count == 3 and len(memory.records()) == 3
    second_input = policy.predict_actions.call_args_list[1].args[0]
    assert second_input.interactions[0].monitor_events[0].reason == "grasp stalled"
    assert second_input.interactions[0].intervention_events[0].status == "replan"
    assert "grasp stalled" in str(second_input.trajectory)


def test_passive_monitor_does_not_take_over_and_explicit_continue_can_run():
    runner, env, _, _ = episode(mode="passive")
    runner.run()
    assert len(env.executed) == 2
    strategy = Mock()
    strategy.intervene.return_value = InterventionDecision("continue")
    runner, env, memory, _ = episode(strategy=strategy)
    runner.run()
    assert len(env.executed) == 2
    assert any(r.intervention_events for r in memory.records())


def test_after_execution_failure_stops_before_next_action():
    runner, env, memory, _ = episode(phase="after_execution")
    result = runner.run()
    assert result.status == "intervention_unhandled" and len(env.executed) == 1
    assert memory.records()[-1].intervention_events


def test_replacement_executes_instead_of_original_action():
    strategy = Mock()
    replacement = ActionChunk((Action("robot", "control", {"value": 2}),), source="repair")
    strategy.intervene.return_value = InterventionDecision("replace", action=replacement)
    runner, env, _, _ = episode(strategy=strategy)
    runner.run()
    assert env.executed == [replacement, replacement]
    with pytest.raises(ValueError):
        InterventionDecision("invalid", action=replacement, terminate=True)
    with pytest.raises(ValueError):
        InterventionDecision("ignored")


@pytest.mark.parametrize("status", ["unknown", "error"])
def test_unavailable_findings_request_interrupt_without_claiming_failure(status):
    finding = DetectionOutput(None, None, "no evidence", status=status)
    result = monitor_result(finding)
    assert result.recommended_action == "interrupt"
    assert result.evidence["detected"] is None and result.confidence is None


def test_risk_is_separate_from_confidence():
    finding = risk_finding(8, "stalled", threshold=7)
    assert finding.detected and finding.risk == 8 and finding.confidence is None
    assert monitor_result(finding).recommended_action == "recover"
    assert monitor_result(risk_finding(2, "moving", threshold=7)).recommended_action == "continue"


def reply(value):
    return {"choices": [{"message": {"content": json.dumps(value)}}]}


def test_diagnosis_requires_failure_and_does_not_invent_detection_confidence():
    service = Mock()
    result = diagnose(DetectionInput("pick", {}), service=service)
    service.call.assert_not_called()
    assert result.status == "unknown" and result.detected is None
    service.call.return_value = reply(
        {"failure_type": "missed", "object_in_gripper": False, "correction": "regrasp"}
    )
    result = diagnose(
        DetectionInput("pick", {}, metadata={"failure_confirmed": True}), service=service
    )
    assert result.status == "ok" and result.label == "missed"
    assert result.detected is None and result.confidence is None
    service.call.return_value = reply([])
    result = diagnose(
        DetectionInput("pick", {}, metadata={"failure_confirmed": True}), service=service
    )
    assert result.status == "unknown" and result.details["attempts"] == 2
    service.call.side_effect = ConnectionError("offline")
    result = diagnose(
        DetectionInput("pick", {}, metadata={"failure_confirmed": True}), service=service
    )
    assert result.status == "error" and result.detected is None


@pytest.mark.parametrize("cls", [RoboDojoExecutionMixin, RoboTwinExecutionMixin])
def test_generic_plan_rules_allow_policy_or_direct_grasp_and_keep_fault_guards(cls):
    host = cls()
    host._init_intervention_state()
    host.plan_rules = PlanRules()
    assert host._plan_gate([{"op": "policy"}, {"op": "policy"}]) is None
    assert host._plan_gate([{"op": "gripper", "state": "close"}]) is None
    host.plan_rules = PlanRules.profile("policy_recovery")
    assert host._plan_gate([{"op": "policy"}]) is not None
    assert host._plan_gate([{"op": "gripper", "state": "close"}]) is not None
    host.plan_rules = PlanRules()
    host._cartesian_blocked = True
    assert host._plan_gate([{"op": "nudge", "dxyz": [0, 0, 0.01]}]) is not None


def test_robocasa_rules_are_explicit_and_keep_motion_limits():
    from openrsi.intervention.robocasa_rules import RoboCasaPlanRules, _repair_gate_check

    host = RoboCasaPlanRules()
    assert host._policy_step_gate([{"op": "policy"}]) is None
    plan = [{"op": "gripper", "state": "close"}]
    assert _repair_gate_check("PnP", plan, 0, 0) is None
    host.plan_rules = PlanRules.profile("policy_recovery")
    assert host._policy_step_gate([{"op": "policy"}]) is not None
    assert _repair_gate_check("PnP", plan, 0, 0, rules=host.plan_rules) is not None
    assert _repair_gate_check("PnP", [{"op": "nudge"}], 0, 1) is not None


def test_automatic_rewrite_is_opt_in_and_reports_original_even_on_rejection():
    host = RoboTwinExecutionMixin()
    host._init_intervention_state()
    host.plan_rules = PlanRules()
    original = [{"op": "gripper", "state": "close", "arm": "right"}]
    revised, notes = host._plan_fix(original)
    assert revised == original and not notes and revised is not original
    host.plan_rules = PlanRules.profile("automatic_recovery")
    host._active_arm = lambda: "right"
    host._grip_norm = lambda side: 0.1
    host._require_env = Mock()
    host._plan_gate = Mock(return_value=(0, "test rejection"))
    host._proprio_state = lambda: {}
    result = host.execute_plan(original)
    revision = result["plan_revision"]
    assert revision["original"] == original and revision["reasons"]
    assert [s["op"] for s in revision["revised"]] == ["gripper", "gripper", "lift"]
    assert original == [{"op": "gripper", "state": "close", "arm": "right"}]
    assert result["stop_reason"] == "error"


def test_config_file_controls_rules_and_screening(tmp_path):
    from openrsi.config.detection import ScreeningSettings

    path = tmp_path / "intervention.yaml"
    path.write_text("require_lift_after_close: true\n")
    rules = PlanRules.from_environment({"OPENRSI_INTERVENTION_CONFIG": str(path)})
    assert rules.require_lift_after_close and not rules.require_policy_before_close
    path = tmp_path / "detection.yaml"
    path.write_text("threshold: 8\nports: [8301]\n")
    settings = ScreeningSettings.from_environment({"OPENRSI_DETECTION_CONFIG": str(path)})
    assert settings.threshold == 8 and settings.ports == (8301,)


def test_detection_and_intervention_do_not_own_transport_execution_or_memory():
    root = Path(__file__).resolve().parents[1] / "openrsi"
    forbidden = (
        "openrsi.services",
        "openrsi.runtime",
        "openrsi.benchmark",
        "openrsi.robot",
        "openrsi.memory",
    )
    for package in ("detection", "intervention"):
        for path in (root / package).rglob("*.py"):
            for node in ast.walk(ast.parse(path.read_text())):
                imports = (
                    [node.module or ""]
                    if isinstance(node, ast.ImportFrom)
                    else [alias.name for alias in node.names]
                    if isinstance(node, ast.Import)
                    else []
                )
                assert not any(name.startswith(forbidden) for name in imports), path
