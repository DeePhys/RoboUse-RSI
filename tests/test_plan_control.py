"""Shared plan control composes with native sessions, policies and layered memory."""

import json
from copy import deepcopy
from pathlib import Path

import pytest
from external_assets import asset_file

from robouse_rsi.config.agent import validate_config
from robouse_rsi.config.method import prepare_method
from robouse_rsi.config.plan_control import control_settings
from robouse_rsi.core.services import BaseAdapter
from robouse_rsi.orchestration.assembly.agent import assemble
from robouse_rsi.orchestration.planning.control import PlanController
from robouse_rsi.orchestration.planning.verified_plan import VerifiedPlan
from robouse_rsi.runtime.services import ServiceRuntime, builtin_registry


def test_custom_workflow_keeps_native_session_and_memory_through_recovery(tmp_path):
    from test_emerge_orchestration import passed, step
    from test_native_methods_recording import Scene

    from robouse_rsi.context.knowledge.corpus import ExperienceCorpus
    from robouse_rsi.integrations.benchmarks.libero_standard import StandardLiberoCodec
    from robouse_rsi.orchestration.agents.native_tools import NativeToolAgent

    cfg = prepare_method(asset_file("tests/fixtures/plan_control.json")).config
    original_policy = deepcopy(cfg["agent"]["policy"])
    memory = tmp_path / "memory"
    for scope, body in [
        ("global", "Keep the gripper clear."),
        ("task-specific", "Approach from the left."),
    ]:
        path = memory / scope / "fixture.md"
        path.parent.mkdir(parents=True)
        path.write_text(body)
    corpus = ExperienceCorpus(memory)
    snapshot = corpus.snapshot()
    cfg["experience"]["root"] = str(memory)
    scene, codec = Scene(), StandardLiberoCodec()
    stages = []
    requests = []
    finishes = []
    policy_calls = []
    calls = iter(
        [
            ("read_text_file", {"path": "memory/global/fixture.md"}),
            ("read_text_file", {"path": "memory/task-specific/fixture.md"}),
            ("plan.create", {"steps": [step("approach"), step("place")]}),
            ("plan.tool", {"name": "pi0_doubled"}),
            ("plan.tool", {"name": "move_to"}),
            ("plan.mode", {"mode": "execution"}),
            ("pi0_doubled", {"prompt": "approach from the left", "max_chunks": 1}),
            ("move_to", {"xyz": [0.1, 0, 0]}),
            ("read_text_file", {"path": "memory/global/fixture.md"}),
            ("move_to", {"xyz": [0.1, 0, 0]}),
            ("move_to", {"xyz": [0.1, 0, 0]}),
            (
                "write_text_file",
                {"path": "memory/global/fixture.md", "content": "cannot publish during test"},
            ),
        ]
    )

    class Environment(BaseAdapter):
        operations = frozenset(
            cfg["bindings"]["environment"]["operations"]
            + cfg["bindings"]["primitives"]["operations"]
        )

        def call(self, operation, payload, options, context):
            if operation == "reset":
                scene.reset()
            elif operation == "observe":
                from dataclasses import replace

                import numpy as np

                observation = codec.observe(scene)
                return replace(
                    observation, robot_state={**observation.robot_state, "states": np.zeros(8)}
                )
            elif operation == "episode_done":
                return False
            elif operation == "execute":
                return codec.execute(scene, payload)
            elif operation == "move_to":
                scene.step([0.01] * 7)
                scene.step([0.01] * 7)
                return {"reached": True}
            else:
                raise AssertionError(operation)

    class Policy(BaseAdapter):
        operations = frozenset({"reset", "predict_actions"})

        def call(self, operation, payload, options, context):
            if operation == "predict_actions":
                policy_calls.append(payload)
                return [{"value": [0.01, 0, 0, 0, 0, 0, 0]}]

    class Model(BaseAdapter):
        operations = frozenset({"next", "finish", "generate", "segment"})

        def call(self, operation, payload, options, context):
            if operation == "generate":
                evidence = json.loads(payload["prompt"].split("\n")[-1])
                stages.append(evidence["trigger"]["stage"])
                assert not evidence["history"] and not evidence["capabilities"]
                # The remote primitive succeeds as an API call but fails its goal.
                return {**passed(), "verdict": "failed" if len(stages) == 5 else "passed"}
            if operation == "finish":
                finishes.append(payload)
                return None
            requests.append(payload)
            action = next(calls, None)
            if action is None:
                return {"kind": "finish", "result": {"status": "done", "summary": "fixture"}}
            name, args = action
            return {"kind": "call", "id": f"call-{len(requests)}", "name": name, "arguments": args}

    registry = builtin_registry()
    registry.register("fixture_environment", lambda _: Environment())
    registry.register("fixture_policy", lambda _: Policy())
    registry.register("fixture_model", lambda _: Model())
    for name in cfg["services"]:
        adapter = (
            "fixture_environment"
            if name == "environment"
            else "fixture_policy"
            if name == "policy"
            else "fixture_model"
        )
        cfg["services"][name] = {"adapter": adapter}
    definitions, bindings = validate_config(cfg)
    output = tmp_path / "run"
    with ServiceRuntime(definitions, bindings, registry) as services:
        environment, runner = assemble(cfg, services, output)
        assert isinstance(runner.agent.agent, NativeToolAgent)
        environment.reset()
        result = runner.run()
        assert runner.experience.corpus.snapshot() == snapshot
        assert len(runner.experience.reads) == 3
        state = runner.workflow.controller.state.snapshot()
    assert result.status == "finish"
    assert scene.steps == 7 and len(policy_calls) == 1, (
        stages,
        [r["evidence"]["outcome"]["data"].get("error") for q in requests for r in q["feedback"]],
    )
    assert stages == ["pre", "during", "post"] + ["pre", "post"] * 3
    assert all(s["status"] == "completed" for s in state["steps"])
    assert not state["recovery_stack"]
    assert {"recovery.pushed", "recovery.popped"} <= {event["event"] for event in state["history"]}
    assert sum("start" in request for request in requests) == 1 and len(finishes) == 1
    assert (
        requests[0]["start"]["instructions"]
        == Path(original_policy["instructions_file"]).read_text()
    )
    feedback = [receipt["evidence"] for request in requests for receipt in request["feedback"]]
    assert feedback[0]["outcome"]["data"]["content"] == "Keep the gripper clear."
    assert feedback[1]["outcome"]["data"]["content"] == "Approach from the left."
    assert any(f["outcome"]["data"]["workflow"]["plan_control"]["recovery_stack"] for f in feedback)
    assert feedback[-1]["outcome"]["data"]["error_type"] == "PermissionError"
    assert corpus.snapshot() == snapshot


def test_plan_checks_and_retry_are_settings_not_method_code():
    from types import SimpleNamespace

    from test_emerge_orchestration import passed, step

    from robouse_rsi.core.decisions import ToolOutcome
    from robouse_rsi.core.types import Observation

    settings = control_settings(
        {
            "plan": {"require_tool_read": False},
            "checks": {"verifier_role": "judge", "before_action": False},
            "recovery": {"strategy": "retry", "replan_after": 1},
        }
    )
    controller, state = PlanController(settings), VerifiedPlan(require_tool_read=False)
    state.plan([step("move")])
    state.switch("execution")
    stages = []

    def verify(stage, *args, **kwargs):
        stages.append(stage)
        return {**passed(), "verdict": "failed"}

    controller.configure_orchestration(state, verify, lambda: Observation("move", 1))
    controller.before_tool("move", {}, SimpleNamespace(observation=Observation("move", 0)))
    controller.after_tool(ToolOutcome("completed", 1))
    assert stages == ["post"] and not state.recovery
    assert state.active()["status"] == "active" and state.mode == "planning"


def test_custom_workflow_preserves_base_method_and_learning_stages(tmp_path):
    base = prepare_method("robouse_rsi/methods/harness_vla/settings.yaml")
    planned = prepare_method(asset_file("tests/fixtures/plan_control.json"))
    assert "control" not in base.config["method"]["settings"]
    for key in ("experience", "memory", "agent", "skills", "policies", "service_tools"):
        assert base.config[key] == planned.config[key]
    recipe = tmp_path / "settings.yaml"
    recipe.write_text(
        json.dumps(
            {
                "extends": str(asset_file("tests/fixtures/plan_control.json").absolute()),
                "components": {
                    "learning": {
                        "settings": {"explore_before_execute": True, "summarize_experience": True}
                    }
                },
            }
        )
    )
    campaign = prepare_method(recipe)
    exploration, _, evaluation = campaign.config["stages"]
    assert (
        exploration["config"]["run"]["method"]
        == evaluation["config"]["method"]
        == planned.config["method"]
    )
    assert exploration["config"]["run"]["experience"]["mode"] == "explore"
    assert evaluation["config"]["experience"]["mode"] == "evaluate"


def test_unobservable_step_monitoring_and_native_compaction_are_rejected():
    cfg = prepare_method(asset_file("tests/fixtures/plan_control.json")).config
    control = cfg["method"]["settings"]["control"]
    control["checks"]["unmonitored_tools"] = "reject"
    with pytest.raises(ValueError, match="cannot be monitored per step"):
        validate_config(cfg)
    control["checks"]["unmonitored_tools"] = "boundary"
    control["context"] = {"compact_after": 12, "history_tail": 2}
    with pytest.raises(ValueError, match="Native sessions own history"):
        validate_config(cfg)
