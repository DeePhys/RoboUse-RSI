from threading import Event, Thread
from types import SimpleNamespace

import pytest
from external_assets import asset_file

from robouse_rsi.context.memory.tool_memory import ToolMemory
from robouse_rsi.core.decisions import Capability, Decision, DecisionInput, ToolCall, ToolOutcome
from robouse_rsi.core.types import Action, ActionChunk, ExecutionReceipt, Observation
from robouse_rsi.execution.actions.capabilities import (
    PolicyBinding,
    RobotCapabilities,
    register_primitive,
)
from robouse_rsi.execution.tools.capabilities import CapabilityRegistry
from robouse_rsi.integrations.registry import AdapterRegistry
from robouse_rsi.methods.robo_icl.memory import AnchoredTrajectoryView
from robouse_rsi.orchestration.agents import DecisionPolicy, ModelAgent
from robouse_rsi.runtime.runners.agent import AgentRunner
from robouse_rsi.runtime.services import RoleBinding, ServiceRuntime, ServiceSpec
from robouse_rsi.runtime.services.objects import ObjectAdapter

EMPTY = {"type": "object", "properties": {}, "additionalProperties": False}
ACTIONS = {
    "type": "object",
    "additionalProperties": False,
    "properties": {"count": {"type": "integer", "minimum": 1, "maximum": 5}},
    "required": ["count"],
}


def chunk(count):
    return ActionChunk(tuple(Action("robot", "move", {"dx": 1}) for _ in range(count)))


class World:
    def __init__(self, limit=20, reject_at=None):
        self.step = 0
        self.limit = limit
        self.reject_at = reject_at
        self.commands = []

    def get_obs(self):
        return Observation(
            "pick scissors",
            self.step,
            {},
            {"position": self.step},
        )

    def observe(self, env):
        return self.get_obs()

    def episode_done(self, env):
        return self.step >= self.limit

    def execute(self, env, action):
        if self.step == self.reject_at:
            return ExecutionReceipt(len(action.actions), 0, "interrupted", final_step=self.step)
        self.commands.extend(action.actions)
        self.step += len(action.actions)
        return ExecutionReceipt(
            len(action.actions), len(action.actions), "completed", final_step=self.step
        )


class Script:
    def __init__(self, decisions):
        self.decisions = iter(decisions)
        self.inputs = []

    def decide(self, request, **options):
        self.inputs.append(request)
        return next(self.decisions)


def build(world, script, *, cancel=None, memory=None, policies=None):
    registry = CapabilityRegistry()
    robot = RobotCapabilities(world, world, policies=policies)
    robot.register_actions(registry, parameters=ACTIONS, decode=lambda p, _: chunk(p["count"]))
    if policies:
        robot.register_policy(registry, max_steps=7)
    return AgentRunner(
        agent=script,
        tools=registry,
        observe=world.get_obs,
        episode_done=lambda: world.episode_done(world),
        cancel=cancel,
        memory=memory,
    ), registry


def test_primitive_policy_and_direct_action_share_feedback_and_memory():
    world = World()
    resets, observations = [], []

    def predict(obs, instruction):
        observations.append((obs.step, instruction))
        return chunk(4)

    script = Script(
        [
            Decision("call", (ToolCall("primitive", "robot.nudge", {"dx": 1}),)),
            Decision(
                "call",
                (
                    ToolCall(
                        "delegate",
                        "policy.run",
                        {"policy": "pi05", "instruction": "grasp scissors", "max_steps": 5},
                    ),
                ),
            ),
            Decision("call", (ToolCall("direct", "robot.execute_chunk", {"count": 2}),)),
            Decision("finish", result={"message": "delegation finished"}),
        ]
    )
    runner, tools = build(
        world, script, policies={"pi05": PolicyBinding(predict, lambda: resets.append(True))}
    )

    def nudge(dx):
        world.execute(world, chunk(1))
        return {"ok": True}

    register_primitive(
        tools,
        spec=Capability(
            "robot.nudge",
            "nudge",
            {
                "type": "object",
                "properties": {"dx": {"type": "number"}},
                "required": ["dx"],
                "additionalProperties": False,
            },
            "motion",
        ),
        invoke=nudge,
        observe=world.get_obs,
    )
    result = runner.run()
    assert result.status == "finish" and world.step == 8
    assert observations == [(1, "grasp scissors"), (5, "grasp scissors")]
    assert len(resets) == 2
    assert [(u.start, u.end) for u in runner.memory.units()] == [(0, 1), (1, 6), (6, 8)]
    assert len(runner.memory.trace("delegate")) == 5
    assert {x["parent_call_id"] for x in runner.memory.trace("delegate")} == {"delegate"}
    assert script.inputs[2].feedback[0].outcome.executed_steps == 5
    assert script.inputs[2].feedback[0].outcome.trace == ()
    assert script.inputs[2].feedback[0].outcome.data["stop_reason"] == "step_budget"
    assert "success" not in result.result


def test_terminal_discards_unexecuted_suffix_and_records_partial_chunk():
    world = World(limit=2)
    script = Script([Decision("call", (ToolCall("a", "robot.execute_chunk", {"count": 5}),))])
    runner, _ = build(world, script)
    assert runner.run().status == "environment_terminal"
    unit = runner.memory.units()[0]
    assert unit.execution.executed_steps == 2
    assert unit.execution.status == "interrupted"
    assert len(world.commands) == 2


def test_ik_rejection_is_zero_step_memory_then_replanning():
    world = World(reject_at=0)
    script = Script(
        [
            Decision("call", (ToolCall("a", "robot.execute_chunk", {"count": 2}),)),
            Decision("result", result={"message": "choose another approach"}),
        ]
    )
    runner, _ = build(world, script)
    runner.run()
    assert world.step == 0
    assert runner.memory.units()[0].execution.executed_steps == 0
    assert script.inputs[1].feedback[0].outcome.status == "interrupted"
    assert any(x.get("kind") == "feedback" for x in script.inputs[1].history)


def test_cancellation_during_policy_stops_at_control_boundary():
    world, cancel = World(), Event()
    resets = []

    def predict(obs, instruction):
        cancel.set()
        return chunk(4)

    script = Script(
        [
            Decision(
                "call",
                (
                    ToolCall(
                        "a", "policy.run", {"policy": "vla", "instruction": "grasp", "max_steps": 5}
                    ),
                ),
            )
        ]
    )
    runner, _ = build(
        world,
        script,
        cancel=cancel,
        policies={"vla": PolicyBinding(predict, lambda: resets.append(1))},
    )
    assert runner.run().status == "cancelled"
    assert world.step == 0 and len(resets) == 2
    assert runner.memory.units()[0].execution.status == "cancelled"


def test_error_after_partial_motion_records_real_steps_without_replay():
    world = World()
    script = Script(
        [
            Decision("call", (ToolCall("a", "fault", {}),)),
            Decision("result", result={"message": "stop"}),
        ]
    )
    runner, tools = build(world, script)

    def fault(arguments, context):
        world.execute(world, chunk(1))
        raise RuntimeError("controller transport lost")

    tools.register(Capability("fault", "fault", EMPTY, "motion"), fault)
    runner.run()
    assert world.step == 1 and runner.memory.units()[0].execution.status == "error"
    assert script.inputs[1].feedback[0].outcome.executed_steps == 1


@pytest.mark.parametrize(
    "calls",
    [
        (
            ToolCall("a", "robot.execute_chunk", {"count": 1}),
            ToolCall("a", "robot.execute_chunk", {"count": 1}),
        ),
        (ToolCall("a", "robot.execute_chunk", {"count": 1}), ToolCall("b", "unknown", {})),
        (
            ToolCall("a", "robot.execute_chunk", {"count": 1}),
            ToolCall("b", "robot.execute_chunk", {"count": 0}),
        ),
    ],
)
def test_preflight_batch_prevents_partial_execution_for_invalid_proposals(calls):
    world = World()
    runner, _ = build(world, Script([Decision("call", calls)]))
    with pytest.raises(Exception):
        runner.run()
    assert world.step == 0


def test_duplicate_call_id_never_reexecutes():
    world = World()
    decision = Decision("call", (ToolCall("same", "robot.execute_chunk", {"count": 1}),))
    runner, _ = build(world, Script([decision, decision]))
    with pytest.raises(ValueError, match="Duplicate"):
        runner.run()
    assert world.step == 1


def test_read_tools_and_decision_limits_need_no_simulator_progress():
    world = World()
    script = Script(
        [
            Decision("call", (ToolCall("a", "read", {}),)),
            Decision("call", (ToolCall("b", "read", {}),)),
        ]
    )
    runner, tools = build(world, script)
    runner.max_decisions = 2
    tools.register(
        Capability("read", "read", EMPTY), lambda a, c: ToolOutcome("completed", data={"value": 3})
    )
    assert runner.run().status == "decision_budget"
    assert len(runner.memory.units()) == 2 and world.step == 0


def test_anchor_changes_export_not_original_records():
    world = World()
    memory = ToolMemory(AnchoredTrajectoryView(3, retain_latest=True))
    memory.reset(maximum=20)
    script = Script(
        [
            Decision("call", (ToolCall(str(i), "robot.execute_chunk", {"count": 2}),))
            for i in range(5)
        ]
        + [Decision("result", result={"message": "done"})]
    )
    runner, _ = build(world, script, memory=memory)
    runner.run()
    assert len(memory.units()) == 5
    assert "TRAJECTORY_GAP" in str(script.inputs[-1].history)
    assert len(memory.trace("1")) == 2


def test_two_model_roles_have_separate_context_and_shared_service_is_allowed():
    seen = []
    registry = AdapterRegistry()
    registry.register(
        "model",
        lambda spec: ObjectAdapter(
            {
                "generate": lambda p: (
                    seen.append(p)
                    or {"kind": "result", "calls": [], "result": {"message": "ok"}, "note": ""}
                )
            }
        ),
    )
    with ServiceRuntime(
        {"qwen": ServiceSpec("model"), "gpt": ServiceSpec("model")},
        {
            "detector": RoleBinding("qwen", ("generate",)),
            "operator": RoleBinding("gpt", ("generate",)),
            "verifier": RoleBinding("gpt", ("generate",)),
        },
        registry,
    ) as services:
        for role in ("detector", "operator", "verifier"):
            agent = ModelAgent(services.role(role), DecisionPolicy(role))
            result = agent.decide(DecisionInput(World().get_obs()))
            assert result.result == {"message": "ok"}
    assert [p["prompt"].splitlines()[0] for p in seen] == ["detector", "operator", "verifier"]


def test_model_agent_only_sees_allowed_tools_and_validates_before_execution():
    spec = Capability("robot.move", "move", ACTIONS, "motion")
    seen = []
    response = {
        "kind": "call",
        "calls": [{"name": "robot.move", "arguments": {"count": 1}}],
        "result": None,
        "note": "",
    }
    service = SimpleNamespace(call=lambda payload, **opts: seen.append(payload) or response)
    agent = ModelAgent(service, DecisionPolicy("operate", ("robot.move",)))
    decision = agent.decide(
        DecisionInput(
            World().get_obs(), capabilities=(spec, Capability("secret", "private", EMPTY))
        )
    )
    assert decision.calls[0].name == "robot.move" and "secret" not in seen[0]["prompt"]
    response["calls"][0]["name"] = "secret"
    with pytest.raises(Exception):
        agent.decide(DecisionInput(World().get_obs(), capabilities=(spec,)))


def test_runner_requires_owner_thread():
    runner, _ = build(World(), Script([]))
    errors = []

    def run_from_other_thread():
        try:
            runner.run()
        except RuntimeError as exc:
            errors.append(str(exc))

    worker_thread = Thread(target=run_from_other_thread)
    worker_thread.start()
    worker_thread.join()
    assert errors == ["AgentRunner requires its idle owning thread"]


@pytest.mark.parametrize("empty_experience", [False, True])
def test_configured_services_execute_vla_and_keep_instruction_local(tmp_path, empty_experience):
    from robouse_rsi.config.orchestration.agent import validate_config
    from robouse_rsi.orchestration.assembly.agent import assemble

    world = World()
    inputs, resets = [], []
    values = iter(
        [
            {
                "kind": "call",
                "calls": [
                    {
                        "name": "policy.run",
                        "arguments": {
                            "policy": "pi05",
                            "instruction": "pick target",
                            "max_steps": 3,
                        },
                    }
                ],
                "result": None,
                "note": "",
            },
            {"kind": "finish", "calls": [], "result": {"message": "return control"}, "note": ""},
        ]
    )
    registry = AdapterRegistry()
    registry.register(
        "model", lambda spec: ObjectAdapter({"generate": lambda payload, **opts: next(values)})
    )
    registry.register(
        "environment",
        lambda spec: ObjectAdapter(
            {
                "reset": lambda _: None,
                "observe": lambda _: world.get_obs(),
                "execute": lambda action: world.execute(world, action),
                "episode_done": lambda _: world.episode_done(world),
                "action_schema": lambda _: {},
            },
            exclusive=True,
            read_operations=("observe", "episode_done", "action_schema"),
            thread_bound=True,
        ),
    )
    registry.register(
        "policy",
        lambda spec: ObjectAdapter(
            {
                "reset": lambda _: resets.append(True),
                "predict_actions": lambda obs: inputs.append(obs) or [{"dx": 1}] * 2,
            },
            exclusive=True,
        ),
    )
    config = {
        "services": {
            "llm": {"adapter": "model"},
            "env": {"adapter": "environment"},
            "vla": {"adapter": "policy"},
        },
        "bindings": {
            "planner": {"service": "llm", "operation": "generate"},
            "environment": {
                "service": "env",
                "operations": ["reset", "observe", "execute", "episode_done", "action_schema"],
            },
            "vla": {"service": "vla", "operations": ["reset", "predict_actions"]},
        },
        "agent": {
            "role": "planner",
            "policy": {"instructions": "delegate", "allowed_tools": ["policy.run"]},
        },
        "policies": {"pi05": {"role": "vla", "observation_format": "robodojo"}},
    }
    if empty_experience:
        config["experience"] = {
            "root": str(tmp_path / "new-corpus"),
            "initialize_empty": True,
            "mode": "evaluate",
        }
        assert not (tmp_path / "new-corpus").exists()
    definitions, bindings = validate_config(config)
    with ServiceRuntime(definitions, bindings, registry) as services:
        environment, runner = assemble(config, services, tmp_path / "run")
        if empty_experience:
            assert runner.experience_snapshot["files"] == {}
            assert runner.experience.corpus.entries() == ()
        environment.reset()
        result = runner.run()
    assert result.status == "finish" and world.step == 3
    assert len(resets) == 2
    assert [x["astra_meta"]["step"] for x in inputs] == [0, 2]
    assert all(x["instruction"] == "pick target" for x in inputs)
    assert world.get_obs().instruction == "pick scissors"


def test_bad_receipt_is_recorded_then_stops_execution():
    world = World()
    runner, tools = build(world, Script([Decision("call", (ToolCall("a", "bad", {}),))]))

    def bad(args, context):
        world.execute(world, chunk(1))
        return ToolOutcome("completed", 9)

    tools.register(Capability("bad", "bad", EMPTY, "motion"), bad)
    with pytest.raises(ValueError, match="receipt"):
        runner.run()
    assert world.step == runner.memory.units()[0].execution.executed_steps == 1
    assert runner.memory.units()[0].execution.status == "error"


def test_model_images_are_attachments_and_environment_truth_is_omitted():
    import numpy as np

    from robouse_rsi.context.assembly.decision import decision_payload
    from robouse_rsi.integrations.benchmarks.codecs.robocasa import RoboCasaCodec

    obs = RoboCasaCodec().observation(
        {
            "instruction": "task",
            "camera_image": np.zeros((2, 3, 3), dtype=np.uint8),
            "oracle": True,
        }
    )
    value = decision_payload(DecisionInput(obs), DecisionPolicy("decide"))
    assert len(value["images"]) == 1 and value["images"][0].startswith("data:image/jpeg;base64,")
    assert '"attachment_index": 1' in value["prompt"]
    assert '"oracle"' not in value["prompt"]


def test_cli_dry_run_does_not_start_models_or_simulator(monkeypatch, capsys):
    from robouse_rsi.cli.main import main
    from robouse_rsi.integrations.benchmarks.service import BenchmarkAdapter
    from robouse_rsi.integrations.providers.codex_structured import CodexStructuredAdapter

    def forbidden(*args):
        raise AssertionError("started external dependency")

    monkeypatch.setattr(BenchmarkAdapter, "start", forbidden)
    monkeypatch.setattr(CodexStructuredAdapter, "start", forbidden)
    path = asset_file("robouse_rsi/config/agent.example.json")
    assert main(["agent", "--config", str(path), "--dry-run"]) == 0
    assert '"execution": "not_started"' in capsys.readouterr().out


def test_structured_qwen_service_preserves_multiple_images_and_validates_result(
    monkeypatch, tmp_path
):
    import requests

    from robouse_rsi.core.services import CallContext
    from robouse_rsi.evaluation.detection.window_review import SCREEN_SCHEMA
    from robouse_rsi.integrations.providers.structured_chat import StructuredChatAdapter

    recorded = []
    image = tmp_path / "frame.jpg"
    image.write_bytes(b"image-bytes")
    choice = {
        "finish_reason": "stop",
        "message": {"content": '{"risk": 8, "reason": "wrong object"}'},
    }

    def post(url, **kwargs):
        recorded.append((url, kwargs))
        return SimpleNamespace(raise_for_status=lambda: None, json=lambda: {"choices": [choice]})

    monkeypatch.setattr(requests, "post", post)
    adapter = StructuredChatAdapter(
        ServiceSpec(
            "structured_chat",
            {"endpoint": "http://localhost:8301/v1/chat/completions", "model": "qwen"},
        )
    )
    adapter.start()
    payload = {
        "prompt": "review",
        "images": [str(image), "data:image/jpeg;base64,aA=="],
        "schema": SCREEN_SCHEMA,
    }
    assert (
        adapter.call("generate", payload, {}, CallContext("screen", "session", "request"))["risk"]
        == 8
    )
    content = recorded[0][1]["json"]["messages"][0]["content"]
    assert len(content) == 3 and content[-1]["image_url"]["url"].endswith("aA==")
    choice["message"]["content"] = '{"risk": 99, "reason": "bad"}'
    with pytest.raises(Exception):
        adapter.call("generate", payload, {}, CallContext("screen", "s", "r"))
    choice["finish_reason"] = "length"
    with pytest.raises(RuntimeError):
        adapter.call("generate", payload, {}, CallContext("screen", "s", "r"))
    adapter.close()


def test_native_benchmark_step_is_available_outside_icl_rollout():
    from robouse_rsi.integrations.benchmarks.codecs.robodojo import RoboDojoCodec
    from robouse_rsi.integrations.benchmarks.protocol import BenchmarkSession

    env = SimpleNamespace(
        take_action_cnt=[7], get_obs=lambda: {"instruction": "task", "state": {}, "vision": {}}
    )
    session = BenchmarkSession("robodojo", env, RoboDojoCodec())
    assert session.observe().step == 7


@pytest.mark.parametrize("anchored", [False, True])
def test_agent_can_take_over_an_existing_episode_without_reset(anchored):
    world = World(limit=200)
    world.step = 100
    memory = ToolMemory(AnchoredTrajectoryView(3, retain_latest=True) if anchored else None)
    memory.reset(maximum=200)
    script = Script(
        [
            Decision("call", (ToolCall("takeover", "robot.execute_chunk", {"count": 2}),)),
            Decision("result", result={"message": "hand back"}),
        ]
    )
    runner, _ = build(world, script, memory=memory)
    assert runner.run().status == "result"
    assert (memory.units()[0].start, memory.units()[0].end) == (100, 102)
    assert script.inputs[0].history[0]["observation"].step == 100


def test_custom_workflow_uses_runtime_accounting_and_cannot_replay_decision():
    from robouse_rsi.orchestration.registry import builtin_workflows

    class OneDecision:
        context_kind = "agent"

        def run(self, context):
            decision = context.decide()
            assert context.execute(decision) is None
            with pytest.raises(ValueError, match="current decision once"):
                context.execute(decision)
            return context.finish("single_decision")

    registry = builtin_workflows()
    registry.register("one_decision", OneDecision)
    world = World()
    runner, _ = build(
        world, Script([Decision("call", (ToolCall("move", "robot.execute_chunk", {"count": 2}),))])
    )
    runner.workflow = registry.build({"name": "one_decision"}, context_kind="agent")
    result = runner.run()
    assert (result.status, result.decisions, result.tool_calls, world.step) == (
        "single_decision",
        1,
        1,
        2,
    )
    assert len(runner.memory.units()) == 1
    with pytest.raises(RuntimeError, match="active owning thread"):
        runner.decide()


def test_custom_workflow_cannot_exceed_runtime_tool_budget():
    from robouse_rsi.core.workflows import AgentRunResult

    class Batch:
        context_kind = "agent"

        def run(self, context):
            decision = context.decide()
            assert not isinstance(decision, AgentRunResult)
            return context.execute(decision)

    world = World()
    runner, _ = build(
        world,
        Script(
            [
                Decision(
                    "call",
                    (
                        ToolCall("a", "robot.execute_chunk", {"count": 1}),
                        ToolCall("b", "robot.execute_chunk", {"count": 1}),
                    ),
                )
            ]
        ),
    )
    runner.workflow = Batch()
    runner.max_tool_calls = 1
    result = runner.run()
    assert (result.status, result.tool_calls, world.step) == ("tool_budget", 0, 0)
    assert not runner.memory.units()
