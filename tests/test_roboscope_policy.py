"""Real Kit socket tests with a small stochastic model; no checkpoint or simulator."""

# Optional dependencies must be checked before importing the tested policy.
# ruff: noqa: E402

import random
import threading

import numpy as np
import pytest

pytest.importorskip("roboscope_kit")
torch = pytest.importorskip("torch")

from roboscope_kit import PolicyClient, SessionContext
from roboscope_kit.benchmark_specs import get_benchmark_spec
from roboscope_kit.server import PolicyServer

from robouse_rsi.core.services import ServiceSpec
from robouse_rsi.integrations.roboscope.codec import encode_actions
from robouse_rsi.integrations.roboscope.policy import RoboUseRSIPolicy
from robouse_rsi.integrations.roboscope.service import RoboScopePolicyAdapter, RoboScopePolicyModel
from robouse_rsi.integrations.transport.http_rpc import HttpRpcServer
from robouse_rsi.integrations.transport.policy import PolicyClient as HttpPolicyClient
from robouse_rsi.integrations.transport.policy import dispatch_for


def observation(value=0):
    return {
        "instruction": "pick up the block",
        "state": {
            **{
                f"{side}_arm_joint_state": np.arange(6, dtype=np.float32) + value
                for side in ("left", "right")
            },
            **{
                f"{side}_ee_joint_state": np.asarray([value], dtype=np.float32)
                for side in ("left", "right")
            },
            **{
                f"{side}_ee_pose": np.array([0, 0, 0, 1, 0, 0, 0], dtype=np.float32)
                for side in ("left", "right")
            },
        },
        "vision": {
            name: {"color": np.full((8, 8, 3), value, dtype=np.uint8)}
            for name in ("cam_head", "cam_left_wrist", "cam_right_wrist")
        },
    }


class StochasticReferenceModel:
    def __init__(self):
        self.observation = None
        self.closed = False

    def reset(self):
        self.observation = None

    def update_obs(self, value):
        self.observation = value

    def get_action(self):
        value = float(self.observation["state"]["left_arm_joint_state"][0])
        noise = random.random() + np.random.random() + float(torch.rand(()))
        if torch.cuda.is_available():
            noise += float(torch.rand((), device="cuda").cpu())
        row = np.arange(14, dtype=np.float32) + value + noise
        return [
            {
                "left_arm_joint_state": row[:6],
                "left_ee_joint_state": row[6:7],
                "right_arm_joint_state": row[7:13],
                "right_ee_joint_state": row[13:14],
            }
            for _ in range(3)
        ]

    def close(self):
        self.closed = True


@pytest.fixture
def kit_server(tmp_path, monkeypatch):
    from robouse_rsi.integrations.models import loading

    model = StochasticReferenceModel()
    loads = []

    def load(name, settings, **kwargs):
        loads.append((name, settings, kwargs))
        return model

    monkeypatch.setattr(loading, "load_model", load)
    policy = RoboUseRSIPolicy({"model": "pi05_rlinf", "settings": {"weights": "/test/weights"}})
    path = tmp_path / "policy.sock"
    server = PolicyServer(policy, path)
    thread = threading.Thread(target=server.serve, daemon=True)
    thread.start()
    client = PolicyClient(path, timeout_s=10, encoding="msgpack")
    try:
        assert client.wait_until_ready(10)["state"] == "created"
        client.load(
            SessionContext("socket-test", "/test/weights", get_benchmark_spec("robodojo", "arx_x5"))
        )
        assert client.encoding == "msgpack"
        yield path, policy, model, loads
    finally:
        client.unload()
        client.close()
        thread.join(timeout=5)
        assert not thread.is_alive()
        assert model.closed


def test_shared_socket_preserves_episode_rng_observations_and_chunks(kit_server):
    path, policy, model, loads = kit_server
    clients = [RoboScopePolicyModel(path, seed=17, client_id=str(i)) for i in range(3)]
    a, b, isolated = clients
    try:
        a_first = encode_actions(a.predict_actions(observation(1)))
        b.predict_actions(observation(90))
        a_second = encode_actions(a.predict_actions(observation(2)))
        b.reset()
        b.predict_actions(observation(91))
        expected_first = encode_actions(isolated.predict_actions(observation(1)))
        expected_second = encode_actions(isolated.predict_actions(observation(2)))
        np.testing.assert_array_equal(a_first, expected_first)
        np.testing.assert_array_equal(a_second, expected_second)
        assert a_first.shape == (3, 14)
        assert a.client.encoding == "msgpack"
        assert len(loads) == 1
        assert model.observation is None
        a.reset()
        np.testing.assert_array_equal(encode_actions(a.predict_actions(observation(1))), a_first)
    finally:
        for client in clients:
            client.close()
    assert policy.episodes == {}


def test_http_bridge_matches_direct_msgpack_adapter(kit_server):
    path, policy, _, _ = kit_server
    model = RoboScopePolicyModel(path, seed=42)
    server = HttpRpcServer(("127.0.0.1", 0), dispatch_for(model))
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    adapter = RoboScopePolicyAdapter(
        ServiceSpec(
            "roboscope_policy",
            {
                "socket_path": str(path),
                "seed": 42,
            },
        )
    )
    try:
        remote = HttpPolicyClient(f"http://127.0.0.1:{server.server_port}")
        assert remote.health()["ready"]
        remote.reset()
        adapter.start()
        assert adapter.ready()
        adapter.call("reset", {}, {}, None)
        actual = encode_actions(remote.predict_actions(observation(3)))
        expected = encode_actions(adapter.call("predict_actions", observation(3), {}, None))
        np.testing.assert_array_equal(actual, expected)
        remote.update_obs(observation(4))
        adapter.call("update_obs", observation(4), {}, None)
        np.testing.assert_array_equal(
            encode_actions(remote.get_action()),
            encode_actions(adapter.call("get_action", {}, {}, None)),
        )
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=5)
        model.close()
        adapter.close()
    assert policy.episodes == {}


def test_unsupported_stateful_models_are_not_silently_shared():
    with pytest.raises(ValueError, match="pi05_rlinf only"):
        RoboUseRSIPolicy({"model": "openwam"})


def test_standalone_load_failure_terminates_server(tmp_path, monkeypatch):
    from robouse_rsi.integrations.models import loading
    from robouse_rsi.integrations.roboscope.policy import serve_policy

    def fail(*args, **kwargs):
        raise RuntimeError("checkpoint load failed")

    monkeypatch.setattr(loading, "load_model", fail)
    path = tmp_path / "failure.sock"
    with pytest.raises(RuntimeError, match="initialization failed"):
        serve_policy({"settings": {"weights": "/test/weights"}}, path, preload=True)
    assert not path.exists()
