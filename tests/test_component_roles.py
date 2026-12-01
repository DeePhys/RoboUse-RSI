"""Behavior across generic components, workflow policy and runtime enforcement."""

import json
from dataclasses import replace
from threading import Event
from types import SimpleNamespace

import numpy as np
import pytest
from external_assets import asset_file

from robouse_rsi.config.joint_motion import JointMotionSettings
from robouse_rsi.core.decisions import (
    Capability,
    Decision,
    DecisionInput,
    ToolCall,
    ToolOutcome,
    ToolResult,
)
from robouse_rsi.core.types import Observation
from robouse_rsi.evaluation.verification.subgoal import SubgoalVerifier
from robouse_rsi.execution.tools.capabilities import CapabilityRegistry
from robouse_rsi.orchestration.agents.planning import PlanningAgent
from robouse_rsi.orchestration.agents.policies import DecisionPolicy
from robouse_rsi.orchestration.agents.runner import AgentRunner
from robouse_rsi.orchestration.workflows.verified_agent import VerifiedAgentWorkflow


def request(effect="motion"):
    before, after = Observation("move", 0), Observation("move", 1)
    receipt = ToolResult(ToolCall("old", "move"), ToolOutcome("completed", 1), before, after)
    return DecisionInput(
        after, capabilities=(Capability("move", "", {}, effect),), feedback=(receipt,)
    )


class Evidence:
    def __init__(self, verdicts):
        self.verdicts, self.requests, self.options = iter(verdicts), [], []

    def call(self, payload, **options):
        self.requests.append(payload)
        self.options.append(options)
        return {"verdict": next(self.verdicts), "reason": "visible evidence"}


def test_verification_component_has_no_recovery_policy(tmp_path):
    service = Evidence(["failed", "failed", "passed"])
    verifier = SubgoalVerifier(service, DecisionPolicy("coordinate", ("move",)))
    for verdict in ("failed", "failed", "passed"):
        assert verifier.verify(request(), directory=str(tmp_path / "turn"))["verdict"] == verdict
    assert len(service.requests) == 3
    assert all(o["directory"].endswith("turn-verification") for o in service.options)


def test_workflow_owns_timing_recovery_reset_and_short_circuit():
    evidence = Evidence(["unknown", "passed", "failed", "failed"])
    workflow = VerifiedAgentWorkflow()
    workflow.configure_verification(
        SubgoalVerifier(evidence, DecisionPolicy("coordinate", ("move",))), max_recoveries=1
    )
    original = request()
    assert isinstance(workflow.prepare_decision(request("read"), {}), DecisionInput)
    assert not evidence.requests
    for failures in (1, 0, 1):
        prepared = workflow.prepare_decision(original, {})
        assert prepared.trigger["verification"]["consecutive_recoveries"] == failures
    assert workflow.prepare_decision(original, {}).kind == "finish"
    assert not original.trigger


def test_reusing_workflow_starts_fresh_recovery_state():
    state = [0]
    tools = CapabilityRegistry()

    def move(arguments, context):
        state[0] += 1
        return ToolOutcome("completed", 1)

    tools.register(Capability("move", "", {"type": "object"}, "motion"), move)
    planned = []

    class Planner:
        def decide(self, req, **options):
            planned.append(req)
            return Decision("call", (ToolCall(str(len(planned)), "move"),))

    workflow = VerifiedAgentWorkflow()
    workflow.configure_verification(
        SubgoalVerifier(Evidence(["failed", "failed"]), DecisionPolicy("coordinate", ("move",))),
        max_recoveries=0,
    )
    runner = AgentRunner(
        agent=Planner(),
        tools=tools,
        observe=lambda: Observation("move", state[0]),
        workflow=workflow,
    )
    for _ in range(2):
        result = runner.run()
        assert result.status == "finish" and result.tool_calls == 1
        assert len(workflow.verifications) == 1
    assert len(planned) == 2
    assert all(p.trigger["verification"]["result"] is None for p in planned)
    assert all(p.trigger["verification"]["consecutive_recoveries"] == 0 for p in planned)


@pytest.mark.parametrize("stop", ["cancel", "terminal"])
def test_prepare_cannot_start_planner_after_execution_stops(stop):
    cancelled, terminal = Event(), [False]
    calls = []

    class Workflow:
        context_kind = "agent"

        def run(self, context):
            def prepare(req, options):
                if stop == "cancel":
                    cancelled.set()
                else:
                    terminal[0] = True
                return req

            return context.decide(prepare=prepare)

    runner = AgentRunner(
        agent=SimpleNamespace(decide=lambda *a, **k: calls.append(a)),
        tools=CapabilityRegistry(),
        observe=lambda: Observation("move", 0),
        cancel=cancelled,
        episode_done=lambda: terminal[0],
        workflow=Workflow(),
    )
    assert runner.run().status == ("cancelled" if stop == "cancel" else "environment_terminal")
    assert not calls


def test_workflow_preparation_sees_current_plan():
    seen = []

    class Workflow:
        context_kind = "agent"

        def run(self, context):
            def prepare(req, options):
                seen.append(req.trigger["plan"])
                return replace(req, trigger={**req.trigger, "verified": True})

            return context.execute(context.decide(prepare=prepare))

    class Planner:
        def decide(self, req, **options):
            assert req.trigger["verified"]
            return Decision("finish", result={})

    plans = SimpleNamespace(snapshot=lambda: {"active": "recover grip"})
    runner = AgentRunner(
        agent=PlanningAgent(Planner(), plans),
        tools=CapabilityRegistry(),
        observe=lambda: Observation("move", 0),
        workflow=Workflow(),
    )
    runner.run()
    assert seen == [{"active": "recover grip"}]


def test_generic_verification_configuration_without_reference_prompts(tmp_path):
    from robouse_rsi.config.agent import validate_config
    from robouse_rsi.orchestration.assembly.agent import assemble
    from robouse_rsi.runtime.services import ServiceRuntime, builtin_registry

    config = json.loads(asset_file("robouse_rsi/config/emerge.example.json").read_text())
    config["method"] = {"name": "verified_agent"}
    config["verification"] = config.pop("emerge")
    definitions, bindings = validate_config(config)
    with ServiceRuntime(definitions, bindings, builtin_registry()) as services:
        _, runner = assemble(config, services, tmp_path)
        assert type(runner.workflow) is VerifiedAgentWorkflow
        assert runner.workflow.skills == ""
        assert isinstance(runner.workflow.verifier, SubgoalVerifier)
    config["bindings"].pop(config["verification"]["verifier_role"])
    with pytest.raises(ValueError, match="Unbound"):
        validate_config(config)


def test_phase_permissions_are_method_policy():
    from robouse_rsi.execution.code.configuration import code_session_options

    settings = {"phase": "playground", "timeout": 3}
    assert code_session_options(settings) == {
        "knowledge_access": "write",
        "allow_reset": True,
        "timeout": 3,
    }
    assert settings["phase"] == "playground"
    assert code_session_options({"phase": "test"}) == {
        "knowledge_access": "read",
        "allow_reset": False,
    }
    with pytest.raises(ValueError):
        code_session_options({"phase": "unknown"})


def test_joint_timing_uses_instance_limits(monkeypatch):
    from robouse_rsi.robotics.motion.shell_motion.motion import time_path

    path = np.array([[0.0] * 6, [1.0] * 6])
    default = time_path(path)
    monkeypatch.setenv("HEXASHELL_JOINT_SPEED", "0.0001")
    slow = time_path(path, settings=JointMotionSettings(joint_speed=0.5))
    assert len(slow) > len(default)
    np.testing.assert_array_equal(time_path(path), default)
    np.testing.assert_array_equal(slow[-1], path[-1])


@pytest.mark.parametrize(
    "setting",
    [
        {"joint_speed": float("nan")},
        {"joint_acceleration": 0},
        {"settle_max_steps": -1},
        {"gripper_steps": True},
    ],
)
def test_motion_rejects_invalid_limits(setting):
    with pytest.raises(ValueError):
        JointMotionSettings(**setting)


@pytest.mark.parametrize(
    "metadata", ['{"Emerge":{"requires":{"bins":["missing"]}}}', '{"robouse_rsi": []}', "invalid"]
)
def test_skill_metadata_cannot_silently_drop_requirements(tmp_path, metadata):
    from robouse_rsi.context.knowledge.documents import SkillsLoader

    path = tmp_path / "skills/checked/SKILL.md"
    path.parent.mkdir(parents=True)
    path.write_text("---\nmetadata: " + metadata + "\n---\nGuidance")
    with pytest.raises(ValueError, match="metadata"):
        SkillsLoader(tmp_path).list_skills()


def test_external_tool_packs_reject_conflicting_instance_timing(tmp_path):
    from robouse_rsi.config.hexashell import HexaShellConfig

    with pytest.raises(ValueError, match="fixed default motion"):
        HexaShellConfig(source_root=tmp_path, motion={"joint_speed": 1.0})
    assert HexaShellConfig(motion={"joint_speed": 1.0}).motion["joint_speed"] == 1.0


def test_verification_survives_plan_operations_without_reverification():
    evidence = Evidence(["passed", "failed"])
    workflow = VerifiedAgentWorkflow()
    workflow.configure_verification(
        SubgoalVerifier(evidence, DecisionPolicy("coordinate", ("move",)))
    )
    initial = workflow.prepare_decision(request(), {}).trigger["verification"]
    assert initial["fresh"] and initial["verified_call_ids"] == ["old"]
    assert initial["verified_step"] == 1
    for operation in ("plan.resolve", "memory.inspect", "plan.push"):
        obs = Observation("move", 1)
        read = DecisionInput(
            obs,
            capabilities=(Capability(operation, "", {}, "read"),),
            feedback=(
                ToolResult(ToolCall(operation, operation), ToolOutcome("completed"), obs, obs),
            ),
        )
        retained = workflow.prepare_decision(read, {}).trigger["verification"]
        assert retained["result"] == initial["result"]
        assert retained["verified_call_ids"] == ["old"] and not retained["fresh"]
        assert retained["consecutive_recoveries"] == 0
    assert len(evidence.requests) == 1
    updated = workflow.prepare_decision(request(), {}).trigger["verification"]
    assert updated["fresh"] and updated["result"]["verdict"] == "failed"
    assert updated["consecutive_recoveries"] == 1 and len(evidence.requests) == 2
