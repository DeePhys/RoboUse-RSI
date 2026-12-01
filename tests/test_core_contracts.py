"""Shared contracts exercised through native lifecycles, services and memory."""

import json
from dataclasses import asdict
from unittest.mock import Mock

import pytest

from robouse_rsi.context.assembly.strategies import ICLContextStrategy
from robouse_rsi.context.memory.definition.unit import TypedContent
from robouse_rsi.context.memory.episode import InteractionMemory
from robouse_rsi.context.protocols.interaction import restore_observation
from robouse_rsi.core.ports import Environment
from robouse_rsi.core.types import Action, ActionChunk, Observation
from robouse_rsi.execution.actions.capabilities import RobotCapabilities
from robouse_rsi.execution.actions.episode import EpisodeRunner
from robouse_rsi.integrations.benchmarks.protocol import BenchmarkSession
from robouse_rsi.runtime.services import AdapterRegistry, RoleBinding, ServiceRuntime, ServiceSpec
from robouse_rsi.runtime.services.objects import EnvironmentAdapter, ObjectAdapter

SECRET = "private-native-evidence"


class Casa:
    horizon = 3
    action_dim = 1

    def reset(self, *, seed=0):
        self.seed, self.steps = seed, 0
        return self.raw()

    def raw(self):
        return {"instruction": "move", "robot0_eef_pos": [self.steps, 0, 0], "oracle": SECRET}

    def step(self, action):
        self.steps += 1
        return self.raw(), 0, False, {}

    def _check_success(self):
        return self.steps == 3

    def close(self):
        pass


class Twin:
    step_lim = 3

    def setup_demo(self, *, seed=0):
        self.seed, self.take_action_cnt = seed, 0

    def get_obs(self):
        # A native payload's stale step must not override the actual counter.
        return {
            "instruction": "move",
            "step": 0,
            "joint_action": {"position": self.take_action_cnt},
            "oracle": SECRET,
        }

    def take_action(self, action, *, action_type):
        assert action_type == "qpos"
        self.take_action_cnt += 1

    def check_success(self):
        return self.take_action_cnt == 3

    def close(self):
        pass


class Dojo:
    step_lim = 3

    def reset(self, *, seed=0):
        self.seed, self.take_action_cnt, self.success = seed, [0], [False]

    def get_obs(self):
        return {
            "instruction": "move",
            "astra_meta": {"step": 0},
            "state": {},
            "vision": {},
            "oracle": SECRET,
        }

    def take_action(self, action):
        self.take_action_cnt[0] += 1
        self.success[0] = self.take_action_cnt[0] == 3

    def is_episode_end(self):
        return self.take_action_cnt[0] >= 3

    def close(self):
        pass


def pair(name):
    if name == "robocasa":
        from robouse_rsi.integrations.benchmarks.codecs.robocasa import RoboCasaCodec

        return Casa(), RoboCasaCodec()
    if name == "robotwin":
        from robouse_rsi.integrations.benchmarks.codecs.robotwin import RoboTwinCodec

        return Twin(), RoboTwinCodec(action_type="qpos")
    from robouse_rsi.integrations.benchmarks.codecs.robodojo import RoboDojoCodec

    return Dojo(), RoboDojoCodec()


def actions(context=None):
    return ActionChunk(tuple(Action("robot", "control", {"value": [0]}) for _ in range(2)))


@pytest.mark.parametrize("name", ["robocasa", "robotwin", "robodojo"])
@pytest.mark.parametrize("service", [False, True])
def test_episode_uses_native_lifecycle_and_authoritative_step_clock(name, service):
    env, codec = pair(name)
    memory = InteractionMemory()
    if service:
        registry = AdapterRegistry()
        registry.register("env", lambda spec: EnvironmentAdapter(env, codec))
        registry.register("model", lambda spec: ObjectAdapter({"generate": actions}))
        with ServiceRuntime(
            {"sim": ServiceSpec("env"), "model": ServiceSpec("model")},
            {
                "environment": RoleBinding(
                    "sim",
                    ("reset", "observe", "execute", "episode_done", "result", "action_schema"),
                ),
                "planner": RoleBinding("model", ("generate",)),
            },
            registry,
        ) as services:
            runner = EpisodeRunner.from_services(
                services=services, context=ICLContextStrategy(), memory=memory
            )
            result = runner.run(seed=17)
    else:
        policy = Mock()
        policy.predict_actions.side_effect = actions
        runner = EpisodeRunner(
            environment=env, codec=codec, policy=policy, context=ICLContextStrategy(), memory=memory
        )
        result = runner.run(seed=17)
        policy.decide.assert_not_called()
    assert env.seed == 17
    assert result.success and result.steps == 3
    assert [(u.start, u.end) for u in memory.units()] == [(0, 2), (2, 3)]
    assert [r.receipt.executed for r in memory.records()] == [2, 1]
    for record in memory.records():
        assert record.observation.episode_step_limit == 3
        serialized = json.dumps(asdict(record))
        assert SECRET not in serialized and "environment_state" not in serialized


@pytest.mark.parametrize("name", ["robocasa", "robotwin", "robodojo"])
def test_native_payload_is_explicit_and_invalidated_after_actions(name):
    env, codec = pair(name)
    session = BenchmarkSession(name, env, codec)
    assert isinstance(session, Environment)
    with pytest.raises(RuntimeError, match="Observe"):
        session.native_observation()
    before = session.reset(seed=3)
    assert session.native_observation()["oracle"] == SECRET
    assert SECRET not in json.dumps(asdict(before))
    session.execute(actions())
    with pytest.raises(RuntimeError, match="Observe"):
        session.native_observation()
    after = session.observe()
    assert before.step == 0 and after.step == 2
    assert session.native_observation()["oracle"] == SECRET
    session.close()
    with pytest.raises(RuntimeError, match="closed"):
        session.native_observation()


def test_capability_execution_observes_through_codec_without_native_get_obs():
    env, codec = pair("robocasa")
    codec.reset(env)
    robot = RobotCapabilities(env, codec)
    context = Mock()
    context.cancelled.return_value = False
    result = robot._execute(actions(), context)
    assert result.executed_steps == 2 and robot.observe().step == 2
    assert context.record.call_count == 2


def test_old_memory_observation_does_not_restore_raw_environment_data():
    resource = TypedContent(
        "observation/v1",
        {
            "instruction": "task",
            "step": 4,
            "images": {},
            "robot_state": {"measured": 1},
            "environment_state": {"oracle": SECRET, "max_episode_steps": 10},
        },
    )
    restored = restore_observation(resource)
    assert restored.robot_state == {"measured": 1}
    assert not hasattr(restored, "environment_state")
    assert SECRET not in json.dumps(asdict(restored))
    with pytest.raises(ValueError, match="episode_step_limit"):
        Observation("task", 0, {}, {}, {"oracle": SECRET})


def test_terminal_reset_skips_action_policy():
    env, codec = pair("robocasa")
    env._check_success = lambda: True
    policy = Mock()
    memory = InteractionMemory()
    result = EpisodeRunner(
        environment=env, codec=codec, policy=policy, context=ICLContextStrategy(), memory=memory
    ).run()
    assert result.success and result.steps == 0
    policy.predict_actions.assert_not_called()
    assert not memory.units()


def test_native_policy_evaluation_retains_explicit_raw_input(monkeypatch):
    from types import SimpleNamespace

    from robouse_rsi.evaluation.runners import policy
    from robouse_rsi.integrations.benchmarks.observations import robocasa

    env, codec = pair("robocasa")
    session = BenchmarkSession("robocasa", env, codec)
    client = Mock()
    client.predict_actions.return_value = [[0]]
    monkeypatch.setattr(policy, "load_benchmark", lambda *args, **kwargs: session)
    monkeypatch.setattr(
        policy, "definition", lambda model: SimpleNamespace(benchmarks=("robocasa",))
    )
    monkeypatch.setattr(policy, "PolicyClient", lambda endpoint: client)
    captured = []

    def prepare(raw, flip):
        captured.append(raw)
        return {"measured": raw["robot0_eef_pos"]}

    monkeypatch.setattr(robocasa, "prepare_observation", prepare)
    result = policy.run({"benchmark": "robocasa", "model": "test", "endpoint": "unused"})
    assert result["success"] and result["steps"] == 3
    assert len(captured) == 3 and all(raw["oracle"] == SECRET for raw in captured)
    assert SECRET not in str(client.predict_actions.call_args_list)
    client.close.assert_called_once()
