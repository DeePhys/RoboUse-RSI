"""RoboProbe component regression tests migrated with their algorithms."""

from __future__ import annotations

import base64
import io
import json
import os
from types import SimpleNamespace

import numpy as np
import pytest
from PIL import Image

from robouse_rsi.config.motion_planning import client_config_from_env
from robouse_rsi.config.robots.robodojo_x5 import JOINT_CHANNELS
from robouse_rsi.context.assembly.motion_images import encode_jpeg_data_uri
from robouse_rsi.core.motion import (
    ActionSpec,
    CapabilityFailure,
    InfrastructureFailure,
    Observation,
)
from robouse_rsi.integrations.providers.tool_client import (
    AzureAgentClient,
    _retry_delay_seconds,
    classify_openai_error,
)
from robouse_rsi.methods.robo_probe.policy.joint import JointAgentPolicy
from robouse_rsi.utils.redaction import redact

DEFAULT_ENDPOINT = "https://api.openai.com/v1"


DEFAULT_API_VERSION = "2024-03-01-preview"


DEFAULT_MODEL = "gpt-6-astra"


DEFAULT_KEY_ENV = "OPENAI_API_KEY"


DEFAULT_KEY_ENVS = "OPENAI_API_KEY,OPENAI_API_KEY_BACKUP"


def _env(overrides=None):
    """A complete client env: the host is required, so tests must name one."""
    env = {"L3_INSPECT_BASE_URL": DEFAULT_ENDPOINT}
    if overrides:
        env.update(overrides)
    return env


@pytest.fixture(autouse=True)
def _l3_inspect_base_url_for_eval_loop(monkeypatch):
    """eval_one_episode copies os.environ; refuse-to-start tests pass a dict."""
    monkeypatch.setenv("L3_INSPECT_BASE_URL", DEFAULT_ENDPOINT)


def _decode_jpeg_data_uri_for_test(data_uri: str) -> np.ndarray:
    """Round-trip helper for production encode-only JPEG transport."""
    prefix = "data:image/jpeg;base64,"
    if not data_uri.startswith(prefix):
        raise ValueError("expected a JPEG data URI")
    raw = base64.b64decode(data_uri[len(prefix) :])
    with Image.open(io.BytesIO(raw)) as image:
        return np.asarray(image.convert("RGB"), dtype=np.uint8)


def _observation(
    step: int = 0, *, extra: dict | None = None, remaining_steps: int | None = None
) -> Observation:
    return Observation(
        images={"head": np.zeros((4, 4, 3), dtype=np.uint8)},
        robot_state={
            "left_arm_joint_state": np.zeros(6, dtype=np.float32),
            "left_ee_joint_state": np.ones(1, dtype=np.float32),
            "right_arm_joint_state": np.zeros(6, dtype=np.float32),
            "right_ee_joint_state": np.ones(1, dtype=np.float32),
        },
        instruction="pick up the block",
        step=step,
        episode_step_limit=None if remaining_steps is None else step + remaining_steps,
        metadata=dict(extra or {}),
    )


def _spec(control_hz: float = 25.0) -> ActionSpec:
    labels = tuple(
        [f"left_joint{i}" for i in range(1, 7)]
        + ["left_gripper"]
        + [f"right_joint{i}" for i in range(1, 7)]
        + ["right_gripper"]
    )
    return ActionSpec(
        channels=JOINT_CHANNELS,
        labels=labels,
        low=np.array([-10.0] * 6 + [0.0] + [-10.0] * 6 + [0.0]),
        high=np.array([10.0] * 5 + [3.14, 1.0] + [10.0] * 5 + [3.14, 1.0]),
        control_hz=control_hz,
        docs="dual ARX X5",
        max_step=(0.2,) * 6 + (1.0,) + (0.2,) * 6 + (1.0,),
    )


def _move(targets=None, *, note="at rest; move one joint", text=None, call_id="call-move"):
    return {
        "choices": [
            {
                "message": {
                    "content": text,
                    "tool_calls": [
                        {
                            "id": call_id,
                            "type": "function",
                            "function": {
                                "name": "move_joints",
                                "arguments": json.dumps(
                                    {
                                        "targets": targets or {"left_joint1": 0.0},
                                        "note": note,
                                    }
                                ),
                            },
                        }
                    ],
                }
            }
        ]
    }


def _stop(name, *, summary="", reason="", hindsight="none"):
    arguments = {"hindsight": hindsight}
    if name == "done":
        arguments["summary"] = summary or "finished"
    else:
        arguments["reason"] = reason or "stuck"
    return {
        "choices": [
            {
                "message": {
                    "content": None,
                    "tool_calls": [
                        {
                            "id": "call-stop",
                            "type": "function",
                            "function": {
                                "name": name,
                                "arguments": json.dumps(arguments),
                            },
                        }
                    ],
                }
            }
        ]
    }


def _unknown_tool(call_id="call-unknown", *, text="trying something"):
    return {
        "choices": [
            {
                "message": {
                    "content": text,
                    "tool_calls": [
                        {
                            "id": call_id,
                            "type": "function",
                            "function": {"name": "teleport", "arguments": "{}"},
                        }
                    ],
                }
            }
        ]
    }


def _assert_tool_calls_are_answered(messages):
    """Every assistant tool call is followed by its matching tool results."""
    pending: list[str] = []
    for message in messages:
        role = message.get("role")
        if role == "assistant" and message.get("tool_calls"):
            assert not pending, f"assistant tool calls left unanswered: {pending}"
            pending = [str(call["id"]) for call in message["tool_calls"]]
            continue
        if role == "tool":
            assert pending, "tool result without a preceding assistant tool call"
            assert message["tool_call_id"] == pending.pop(0)
            continue
        assert not pending, f"assistant tool calls left unanswered: {pending}"
    assert not pending, f"assistant tool calls left unanswered: {pending}"


class _RecordingClient:
    """Minimal stand-in for AzureAgentClient.complete()."""

    def __init__(self, payloads: list[dict], *, seen: list[dict] | None = None):
        self._queue = list(payloads)
        self.seen = [] if seen is None else seen

    def complete(self, messages, tools):
        # A snapshot, because the policy keeps appending to the same list.
        self.seen.append({"messages": list(messages), "tools": tools})
        if not self._queue:
            raise RuntimeError("no more mocked completions")
        return self._queue.pop(0)


def _policy(payloads, *, env=None, seen=None):
    # The model and the api_version are deliberately not pinned here: they come
    # from whichever planner the env names, and pinning them would make a test
    # that selects a planner silently keep the default model.
    config = {
        "L3_INSPECT_BASE_URL": DEFAULT_ENDPOINT,
        "L3_INSPECT_API_KEY_ENV": DEFAULT_KEY_ENV,
        DEFAULT_KEY_ENV: "secret",
    }
    if env:
        config.update(env)
    client = _RecordingClient(payloads, seen=seen)
    return JointAgentPolicy(action_spec=_spec(), env=config, client=client)


def test_client_config_treats_empty_overrides_as_unset():
    config = client_config_from_env(
        _env(
            {
                "L3_INSPECT_MODEL": "",
                "L3_INSPECT_API_VERSION": "",
                "L3_INSPECT_API_KEY_ENV": "",
            }
        )
    )

    assert config["model"] == DEFAULT_MODEL
    assert config["azure_endpoint"] == DEFAULT_ENDPOINT
    assert config["api_version"] == DEFAULT_API_VERSION
    assert config["api_key_env"] == DEFAULT_KEY_ENVS


def test_client_config_refuses_to_start_without_a_base_url():
    """A missing host used to fall through to api.openai.com and time out."""
    with pytest.raises(InfrastructureFailure, match="L3_INSPECT_BASE_URL"):
        client_config_from_env({})
    with pytest.raises(InfrastructureFailure, match="L3_INSPECT_BASE_URL"):
        client_config_from_env({"L3_INSPECT_BASE_URL": "  "})
    with pytest.raises(InfrastructureFailure, match="moonshot"):
        client_config_from_env({"L3_INSPECT_PLANNER": "kimi"})


def test_rgb_jpeg_encoding_preserves_red_and_blue_pixels():
    red = np.zeros((2, 2, 3), dtype=np.uint8)
    red[:, :, 0] = 255
    blue = np.zeros((2, 2, 3), dtype=np.uint8)
    blue[:, :, 2] = 255

    decoded_red = _decode_jpeg_data_uri_for_test(encode_jpeg_data_uri(red))
    decoded_blue = _decode_jpeg_data_uri_for_test(encode_jpeg_data_uri(blue))

    assert decoded_red[0, 0, 0] == pytest.approx(255, abs=1)
    assert decoded_red[0, 0, 2] == pytest.approx(0, abs=1)
    assert decoded_blue[0, 0, 2] == pytest.approx(255, abs=1)
    assert decoded_blue[0, 0, 0] == pytest.approx(0, abs=1)


def test_client_config_uses_named_defaults_once_the_host_is_set():
    config = client_config_from_env(_env())

    assert config["model"] == DEFAULT_MODEL
    assert config["azure_endpoint"] == DEFAULT_ENDPOINT
    assert config["api_version"] == DEFAULT_API_VERSION
    assert config["api_key_env"] == DEFAULT_KEY_ENVS


def test_client_config_reads_ark_api_key_from_configured_env(monkeypatch):
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    config = client_config_from_env(
        _env(
            {
                "L3_INSPECT_API_KEY_ENV": "CUSTOM_KEY",
                "CUSTOM_KEY": "from-env",
            }
        )
    )

    assert config["api_key_env"] == "CUSTOM_KEY"
    client = AzureAgentClient.from_env(
        _env(
            {
                "L3_INSPECT_API_KEY_ENV": "CUSTOM_KEY",
                "CUSTOM_KEY": "from-env",
            }
        )
    )
    assert client.api_key == "from-env"


def test_missing_api_key_raises_infrastructure_failure():
    with pytest.raises(InfrastructureFailure, match="API key"):
        AzureAgentClient.from_env(
            _env(
                {
                    "L3_INSPECT_API_KEY_ENV": "MISSING_KEY",
                }
            )
        )


def test_azure_client_retries_transient_failures_with_exponential_backoff(monkeypatch):
    sleeps: list[float] = []
    statuses = [429, 500, 200]

    def handler(*args, **kwargs):
        status = statuses.pop(0)
        if status == 200:
            return _move()
        raise InfrastructureFailure(f"HTTP {status}", retryable=True)

    monkeypatch.setattr(
        "robouse_rsi.integrations.providers.tool_client.time.sleep",
        sleeps.append,
    )
    client = AzureAgentClient.from_env(
        _env(
            {
                DEFAULT_KEY_ENV: "secret",
                "L3_INSPECT_MAX_RETRIES": "3",
            }
        ),
        complete_fn=handler,
    )

    result = client.complete([], [])

    assert result["choices"]
    # Each step is jittered across its own backoff window, so the sequence is
    # asserted as widening bounds rather than as two exact numbers.
    assert [1.0 <= sleeps[0] < 2.0, 2.0 <= sleeps[1] < 4.0] == [True, True]


def test_authentication_errors_fail_immediately_without_retry():
    def handler(*args, **kwargs):
        raise InfrastructureFailure("HTTP 401 unauthorized", retryable=False)

    client = AzureAgentClient.from_env(
        _env({DEFAULT_KEY_ENV: "secret"}),
        complete_fn=handler,
    )

    with pytest.raises(InfrastructureFailure, match="401"):
        client.complete([], [])


def test_the_production_worker_executes_a_chat_request(monkeypatch, tmp_path):
    fake_root = tmp_path / "fake_packages"
    openai_package = fake_root / "openai"
    openai_package.mkdir(parents=True)
    openai_package.joinpath("__init__.py").write_text(
        """
import os


class _Response:
    def model_dump_json(self):
        return os.environ["L3_INSPECT_TEST_RESPONSE"]


class _Completions:
    def create(self, **request):
        return _Response()


class _Chat:
    completions = _Completions()


class AzureOpenAI:
    def __init__(self, **config):
        self.chat = _Chat()
"""
    )
    old_pythonpath = os.environ.get("PYTHONPATH", "")
    monkeypatch.setenv(
        "PYTHONPATH",
        f"{fake_root}{os.pathsep}{old_pythonpath}" if old_pythonpath else str(fake_root),
    )
    monkeypatch.setenv("L3_INSPECT_TEST_RESPONSE", json.dumps(_move()))
    client = AzureAgentClient.from_env(
        _env(
            {
                DEFAULT_KEY_ENV: "secret",
                "L3_INSPECT_API_STYLE": "chat",
                "L3_INSPECT_HARD_TIMEOUT_S": "5",
            }
        )
    )

    result = client.complete([], [])

    assert result["choices"][0]["message"]["tool_calls"][0]["function"]["name"] == ("move_joints")


def test_the_production_worker_returns_responses_reasoning(monkeypatch, tmp_path):
    fake_root = tmp_path / "fake_packages"
    openai_package = fake_root / "openai"
    openai_package.mkdir(parents=True)
    openai_package.joinpath("__init__.py").write_text(
        """
import os


class _Response:
    def model_dump_json(self):
        return os.environ["L3_INSPECT_TEST_RESPONSE"]


class _Responses:
    def create(self, **request):
        return _Response()


class OpenAI:
    def __init__(self, **config):
        self.responses = _Responses()
"""
    )
    old_pythonpath = os.environ.get("PYTHONPATH", "")
    monkeypatch.setenv(
        "PYTHONPATH",
        f"{fake_root}{os.pathsep}{old_pythonpath}" if old_pythonpath else str(fake_root),
    )
    monkeypatch.setenv(
        "L3_INSPECT_TEST_RESPONSE",
        json.dumps(
            {
                "id": "resp-isolated",
                "status": "completed",
                "output": [
                    {
                        "type": "reasoning",
                        "id": "reasoning-1",
                        "encrypted_content": "opaque-state",
                    },
                    {
                        "type": "function_call",
                        "call_id": "call-isolated",
                        "name": "move_joints",
                        "arguments": '{"targets":{"left_joint1":0.0},"note":"move"}',
                    },
                ],
                "usage": {},
            }
        ),
    )
    client = AzureAgentClient.from_env(
        _env(
            {
                DEFAULT_KEY_ENV: "secret",
                "L3_INSPECT_HARD_TIMEOUT_S": "5",
            }
        )
    )

    result = client.complete([], [])

    assert result["id"] == "resp-isolated"
    assert result["choices"][0]["message"]["tool_calls"][0]["id"] == "call-isolated"
    assert client.reasoning_store.items_for("call-isolated") == [
        {
            "type": "reasoning",
            "id": "reasoning-1",
            "encrypted_content": "opaque-state",
        }
    ]


@pytest.mark.parametrize("value", ["-1", "nan", "inf"])
def test_a_hard_deadline_must_be_finite_and_nonnegative(value):
    with pytest.raises(InfrastructureFailure, match="L3_INSPECT_HARD_TIMEOUT_S"):
        AzureAgentClient.from_env(
            _env(
                {
                    DEFAULT_KEY_ENV: "secret",
                    "L3_INSPECT_HARD_TIMEOUT_S": value,
                }
            )
        )


def test_a_spare_key_is_picked_up_without_being_named_at_launch():
    """A rate limit belongs to the account, so a second key is spare capacity.

    Reading both by default is what makes the switch painless: the run finds
    out mid-episode that it is throttled, which is far too late for a decision
    an operator would have had to make at launch. A machine that has only the
    first key is unaffected -- an unset variable contributes nothing.
    """
    client = AzureAgentClient.from_env(
        _env({"OPENAI_API_KEY": "primary", "OPENAI_API_KEY_BACKUP": "spare"})
    )

    assert client.api_key_envs == ["OPENAI_API_KEY", "OPENAI_API_KEY_BACKUP"]
    assert client.api_key == "primary"


def test_the_same_key_under_two_names_counts_once():
    from robouse_rsi.integrations.providers.tool_client import api_key_pool

    pool = api_key_pool(
        {"OPENAI_API_KEY": "same", "OPENAI_API_KEY_BACKUP": "same"}, DEFAULT_KEY_ENVS
    )

    # One account, so rotating between the two names would only look like relief.
    assert pool == [("OPENAI_API_KEY", "same")]


def test_a_throttled_key_moves_the_call_on_instead_of_waiting(monkeypatch):
    """The switch has to happen inside the call, not between runs.

    Sleeping through a 429 while a second account sits idle is the throughput
    loss the second key exists to avoid, so a rate limit routes the same call
    to the next key and no time passes.
    """
    seen: list[str] = []
    sleeps: list[float] = []

    def fake_azure(self, messages, tools):
        seen.append(self.api_key_env)
        if len(seen) == 1:
            raise _HTTPError(429)
        return _move()

    monkeypatch.setattr(AzureAgentClient, "_azure_complete", fake_azure)
    monkeypatch.setattr("robouse_rsi.integrations.providers.tool_client.time.sleep", sleeps.append)
    client = AzureAgentClient.from_env(
        _env({"OPENAI_API_KEY": "primary", "OPENAI_API_KEY_BACKUP": "spare"})
    )

    client.complete([], [])

    assert seen == ["OPENAI_API_KEY", "OPENAI_API_KEY_BACKUP"]
    assert sleeps == []


def test_moving_to_another_account_drops_the_reasoning_items_it_cannot_read(
    monkeypatch,
):
    """Reasoning items belong to the account that produced them.

    The Responses API hands back provider-encrypted reasoning state bound to
    the resource that created it, so replaying it under the spare key's account
    is rejected with a -4003 naming the offending input item -- which is how a
    plain 429 rotation turned into a dead episode.
    """
    seen: list[str] = []
    replayed: list[list[dict]] = []

    def fake_azure(self, messages, tools):
        seen.append(self.api_key_env)
        replayed.append(self.reasoning_store.items_for("call_1"))
        if len(seen) == 1:
            raise _HTTPError(429)
        return _move()

    monkeypatch.setattr(AzureAgentClient, "_azure_complete", fake_azure)
    client = AzureAgentClient.from_env(
        _env({"OPENAI_API_KEY": "primary", "OPENAI_API_KEY_BACKUP": "spare"})
    )
    client.reasoning_store.record("call_1", [{"type": "reasoning", "id": "rs_1"}])
    pinned_to_the_first_account = client.session_id

    client.complete([], [])

    assert seen == ["OPENAI_API_KEY", "OPENAI_API_KEY_BACKUP"]
    assert replayed[0] and replayed[1] == []
    # The sticky session pins a resource on the account that is gone, so it is
    # reissued rather than carried across.
    assert client.session_id != pinned_to_the_first_account


def test_retiring_a_key_also_drops_the_reasoning_items_bound_to_it(monkeypatch):
    """Retirement changes account too, so it cannot keep the replay state."""
    replayed: list[list[dict]] = []

    def fake_azure(self, messages, tools):
        replayed.append(self.reasoning_store.items_for("call_1"))
        if self.api_key == "ungranted":
            raise _HTTPError(401)
        return _move()

    monkeypatch.setattr(AzureAgentClient, "_azure_complete", fake_azure)
    client = AzureAgentClient.from_env(
        _env({"OPENAI_API_KEY": "ungranted", "OPENAI_API_KEY_BACKUP": "granted"})
    )
    client.reasoning_store.record("call_1", [{"type": "reasoning", "id": "rs_1"}])

    client.complete([], [])

    assert replayed[0] and replayed[1] == []


def test_when_every_key_is_throttled_the_call_waits_rather_than_ping_ponging(monkeypatch):
    seen: list[str] = []
    sleeps: list[float] = []

    def fake_azure(self, messages, tools):
        seen.append(self.api_key_env)
        if len(seen) < 3:
            raise _HTTPError(429)
        return _move()

    monkeypatch.setattr(AzureAgentClient, "_azure_complete", fake_azure)
    monkeypatch.setattr("robouse_rsi.integrations.providers.tool_client.time.sleep", sleeps.append)
    client = AzureAgentClient.from_env(
        _env({"OPENAI_API_KEY": "primary", "OPENAI_API_KEY_BACKUP": "spare"})
    )

    client.complete([], [])

    # Each key is moved off once, then the ordinary backoff takes over; cycling
    # between two exhausted accounts would spend the retry budget on nothing.
    assert seen == ["OPENAI_API_KEY", "OPENAI_API_KEY_BACKUP", "OPENAI_API_KEY_BACKUP"]
    assert len(sleeps) == 1 and 1.0 <= sleeps[0] < 2.0


def test_the_provider_statuses_are_tallied_against_the_key_that_drew_them(monkeypatch):
    """Which key saw which status, so a rotation can be read off the run.

    A sweep that spent its slots on provider errors leaves nothing behind
    saying what the provider actually said: the messages are dropped on purpose
    -- they sometimes quote the key back -- and the status only reaches stderr
    of a log that may not survive. Without this, "the backup key answered 400
    after the primary was throttled" is a guess.
    """

    def fake_azure(self, messages, tools):
        if self.api_key == "primary":
            raise _HTTPError(429)
        if len(self.provider_status().get("key1", {})) == 0:
            raise _HTTPError(400)
        return _move()

    monkeypatch.setattr(AzureAgentClient, "_azure_complete", fake_azure)
    monkeypatch.setattr("robouse_rsi.integrations.providers.tool_client.time.sleep", lambda _: None)
    client = AzureAgentClient.from_env(
        _env({"OPENAI_API_KEY": "primary", "OPENAI_API_KEY_BACKUP": "spare"})
    )

    with pytest.raises(InfrastructureFailure, match="400"):
        client.complete([], [])

    assert client.provider_status() == {"key0": {"429": 1}, "key1": {"400": 1}}


def test_the_status_tally_survives_a_key_being_retired(monkeypatch):
    """Retiring a key shortens the pool, so the slot cannot be its position in it.

    Reading the slot from the live list would renumber the survivors and
    reattribute every status recorded before the retirement.
    """

    def fake_azure(self, messages, tools):
        if self.api_key == "ungranted":
            raise _HTTPError(401)
        return _move()

    monkeypatch.setattr(AzureAgentClient, "_azure_complete", fake_azure)
    client = AzureAgentClient.from_env(
        _env({"OPENAI_API_KEY": "ungranted", "OPENAI_API_KEY_BACKUP": "granted"})
    )

    client.complete([], [])

    assert client.api_key_envs == ["OPENAI_API_KEY_BACKUP"]
    assert client.provider_status() == {"key0": {"401": 1}}


def test_a_failure_the_provider_gave_no_status_for_is_still_counted(monkeypatch):
    """A timeout is the other way a slot is lost, and it has no status code."""

    def fake_azure(self, messages, tools):
        raise InfrastructureFailure("connection reset", retryable=False)

    monkeypatch.setattr(AzureAgentClient, "_azure_complete", fake_azure)
    client = AzureAgentClient.from_env(_env({DEFAULT_KEY_ENV: "secret"}))

    with pytest.raises(InfrastructureFailure):
        client.complete([], [])

    assert client.provider_status() == {"key0": {"no_status": 1}}


def test_the_status_tally_is_named_so_the_transcript_does_not_redact_it(monkeypatch):
    """The redaction is by field name, and it is blunt on purpose.

    Any field whose name contains `api_key` is blanked, and the key variables'
    own names are treated as secrets too, so neither the field nor the per-key
    slots inside it can be named after the key they belong to.
    """

    def fake_azure(self, messages, tools):
        raise _HTTPError(429)

    monkeypatch.setattr(AzureAgentClient, "_azure_complete", fake_azure)
    monkeypatch.setattr("robouse_rsi.integrations.providers.tool_client.time.sleep", lambda _: None)
    client = AzureAgentClient.from_env(
        _env({DEFAULT_KEY_ENV: "secret", "L3_INSPECT_MAX_RETRIES": "0"})
    )
    with pytest.raises(InfrastructureFailure):
        client.complete([], [])

    audited = {"provider_status": client.provider_status()}
    sanitized = redact(audited)

    assert sanitized == audited


def test_the_audit_config_carries_the_provider_statuses(monkeypatch):
    policy = _policy([])

    audited = policy.audit_config()

    assert audited["provider_status"] == {}


def test_a_key_the_provider_will_not_serve_is_dropped_not_run_into_again(monkeypatch):
    """gpt-5.5 is granted to one of our accounts and not the other.

    A key without the grant answers 401 forever, so it is retired rather than
    retried: leaving it in the pool costs a wasted call every time rotation
    reaches it, and failing the episode on it would put one account's missing
    permission into the results as a model failure.
    """
    seen: list[str] = []

    def fake_azure(self, messages, tools):
        seen.append(self.api_key_env)
        if self.api_key == "ungranted":
            raise _HTTPError(401)
        return _move()

    monkeypatch.setattr(AzureAgentClient, "_azure_complete", fake_azure)
    client = AzureAgentClient.from_env(
        _env({"OPENAI_API_KEY": "ungranted", "OPENAI_API_KEY_BACKUP": "granted"})
    )

    client.complete([], [])
    client.complete([], [])

    assert seen == ["OPENAI_API_KEY", "OPENAI_API_KEY_BACKUP", "OPENAI_API_KEY_BACKUP"]
    assert client.api_key_envs == ["OPENAI_API_KEY_BACKUP"]


def test_the_last_key_failing_authentication_still_ends_the_run(monkeypatch):
    """Retirement must not turn a wrong endpoint into a silent no-op.

    Every key answering 401 means the run cannot reach the provider at all,
    which has to surface as a provider failure rather than as an episode that
    quietly did nothing.
    """
    monkeypatch.setattr(
        AzureAgentClient,
        "_azure_complete",
        lambda self, messages, tools: (_ for _ in ()).throw(_HTTPError(401)),
    )
    client = AzureAgentClient.from_env(
        _env({"OPENAI_API_KEY": "primary", "OPENAI_API_KEY_BACKUP": "spare"})
    )

    with pytest.raises(InfrastructureFailure, match="401"):
        client.complete([], [])


def test_azure_complete_401_traceback_suppresses_provider_secret(monkeypatch):
    import traceback

    secret = "sk-leaked-key-material-abc123"
    provider_message = f"Incorrect API key provided: {secret}"

    class _FakeCompletions:
        @staticmethod
        def create(**kwargs):
            raise _HTTPError(401, message=provider_message)

    class _FakeChat:
        completions = _FakeCompletions()

    class _FakeClient:
        chat = _FakeChat()

    import openai

    monkeypatch.setattr(openai, "AzureOpenAI", lambda **kwargs: _FakeClient())
    client = AzureAgentClient.from_env(
        _env({DEFAULT_KEY_ENV: "also-secret-key", "L3_INSPECT_API_STYLE": "chat"})
    )

    try:
        client.complete([], [])
    except InfrastructureFailure:
        formatted = traceback.format_exc()
    else:
        raise AssertionError("expected InfrastructureFailure")

    assert secret not in formatted
    assert provider_message not in formatted
    assert "InfrastructureFailure: HTTP 401 client error" in formatted
    assert "The above exception was the direct cause" not in formatted


def _fake_azure_that_records_create(monkeypatch, captured: list[dict]):
    class _FakeCompletions:
        @staticmethod
        def create(**kwargs):
            captured.append(kwargs)

            class _Response:
                def model_dump_json(self):
                    return json.dumps(_move())

            return _Response()

    class _FakeChat:
        completions = _FakeCompletions()

    class _FakeClient:
        chat = _FakeChat()

    import openai

    monkeypatch.setattr(openai, "AzureOpenAI", lambda **kwargs: _FakeClient())


def _fake_responses_that_records_create(monkeypatch, captured: list[dict]):
    class _FakeResponses:
        @staticmethod
        def create(**kwargs):
            captured.append(kwargs)
            return SimpleNamespace(
                model_dump_json=lambda: json.dumps(
                    {
                        "id": "resp_1",
                        "status": "completed",
                        "output": [],
                        "usage": {"input_tokens": 10, "output_tokens": 2},
                    }
                ),
                id="resp_1",
                status="completed",
                output=[
                    SimpleNamespace(
                        type="function_call",
                        call_id="call_1",
                        name="move_joints",
                        model_dump=lambda **_: {
                            "type": "function_call",
                            "id": "fc_server_side",
                            "call_id": "call_1",
                            "name": "move_joints",
                            "arguments": "{}",
                        },
                    )
                ],
                usage=SimpleNamespace(model_dump=lambda: {"input_tokens": 10, "output_tokens": 2}),
            )

    class _FakeClient:
        responses = _FakeResponses()

        def __init__(self, **kwargs):
            captured.append({"__client__": kwargs})

    import openai

    monkeypatch.setattr(openai, "OpenAI", _FakeClient)


def test_azure_complete_sends_stateful_session_headers_when_keep_all_images_is_on(
    monkeypatch,
):
    captured: list[dict] = []
    _fake_azure_that_records_create(monkeypatch, captured)
    client = AzureAgentClient.from_env(
        _env(
            {
                DEFAULT_KEY_ENV: "secret",
                "L3_INSPECT_KEEP_ALL_IMAGES": "1",
                "L3_INSPECT_API_STYLE": "chat",
            }
        )
    )
    client.complete([], [])

    headers = captured[0]["extra_headers"]
    extra = json.loads(headers["extra"])
    assert extra["session_id"]
    assert headers["azureai-stateful-session-enabled"] == "true"
    assert headers["azureai-model-sessionid"] == extra["session_id"]
    assert client.session_id == extra["session_id"]


def test_azure_complete_omits_session_headers_when_keep_all_images_is_off(monkeypatch):
    captured: list[dict] = []
    _fake_azure_that_records_create(monkeypatch, captured)
    client = AzureAgentClient.from_env(
        _env(
            {
                DEFAULT_KEY_ENV: "secret",
                "L3_INSPECT_KEEP_ALL_IMAGES": "0",
                "L3_INSPECT_API_STYLE": "chat",
            }
        )
    )
    client.complete([], [])

    assert "extra_headers" not in captured[0]
    assert client.session_id is None


def test_the_default_api_style_is_responses_with_reasoning_enabled(monkeypatch):
    captured: list[dict] = []
    _fake_responses_that_records_create(monkeypatch, captured)
    client = AzureAgentClient.from_env(_env({DEFAULT_KEY_ENV: "secret"}))
    assert client.uses_responses_api()

    result = client.complete(
        [{"role": "user", "content": "go"}],
        [{"type": "function", "function": {"name": "done", "parameters": {}}}],
    )

    request = captured[-1]
    assert request["reasoning"] == {"effort": "medium"}
    assert request["parallel_tool_calls"] is False
    # A flat tool schema; the nested chat shape is rejected by /responses.
    assert request["tools"][0]["name"] == "done"
    assert "function" not in request["tools"][0]
    assert "messages" not in request
    assert result["choices"][0]["message"]["tool_calls"][0]["id"] == "call_1"


def test_responses_path_always_sends_session_headers_even_without_kept_images(
    monkeypatch,
):
    captured: list[dict] = []
    _fake_responses_that_records_create(monkeypatch, captured)
    client = AzureAgentClient.from_env(
        _env({DEFAULT_KEY_ENV: "secret", "L3_INSPECT_KEEP_ALL_IMAGES": "0"})
    )
    client.complete([], [])

    # The session pins the Azure resource that owns this episode's reasoning
    # items, so it is required regardless of the image policy.
    assert client.session_id
    headers = captured[-1]["extra_headers"]
    assert headers["azureai-stateful-session-enabled"] == "true"
    assert headers["azureai-model-sessionid"] == client.session_id


def test_responses_base_url_drops_the_chat_completions_suffix():
    from robouse_rsi.integrations.providers.tool_client import responses_base_url

    assert (
        responses_base_url("https://provider.example/api/v2/crawl")
        == "https://provider.example/api"
    )
    assert (
        responses_base_url("https://example.test/api/modelhub/online")
        == "https://example.test/api/modelhub/online"
    )


class _HTTPError(Exception):
    def __init__(
        self,
        status: int,
        *,
        retry_after: str | None = None,
        body: dict | None = None,
        message: str | None = None,
    ):
        self.status_code = status
        self.body = body
        self.response = SimpleNamespace(
            headers={"Retry-After": retry_after} if retry_after is not None else {}
        )
        super().__init__(message or f"provider HTTP {status}")


def test_classify_openai_error_retries_only_transient_status_codes():
    retryable = classify_openai_error(_HTTPError(503))
    fatal = classify_openai_error(_HTTPError(400))

    assert retryable.retryable is True
    assert fatal.retryable is False


def test_provider_error_fields_are_kept_but_its_message_is_dropped():
    failure = classify_openai_error(
        _HTTPError(
            400,
            body={
                "error": {
                    "type": "invalid_request_error",
                    "code": "invalid_value",
                    "param": "input[0].content[1]",
                    "message": "request echoed secret-key-value",
                }
            },
        )
    )

    assert str(failure) == (
        "HTTP 400 client error "
        "(type=invalid_request_error, code=invalid_value, "
        "param=input[0].content[1])"
    )
    assert "secret-key-value" not in str(failure)


def test_a_downstream_parameter_error_on_http_400_is_retryable():
    # AIDP wraps its business codes in HTTP 400. -4003 is the downstream
    # parameter error a PTU/PayGo switch raises, which the vendor documents as
    # recoverable by retry, where any other 400 would repeat forever.
    downstream = classify_openai_error(
        _HTTPError(
            400,
            body={"error": {"type": "invalid_request_error", "code": "-4003"}},
        )
    )
    bad_request = classify_openai_error(
        _HTTPError(
            400,
            body={"error": {"type": "invalid_request_error", "code": "invalid_value"}},
        )
    )

    assert downstream.retryable is True
    assert bad_request.retryable is False


def test_retry_delay_is_jittered_so_a_burst_does_not_retry_in_lockstep():
    failure = InfrastructureFailure("HTTP 400", retryable=True, status=400)

    earliest = _retry_delay_seconds(0, failure, jitter=lambda: 0.0)
    latest = _retry_delay_seconds(0, failure, jitter=lambda: 1.0)

    assert earliest == pytest.approx(1.0)
    assert latest == pytest.approx(2.0)
    assert earliest < latest


def test_the_backoff_ladder_grows_and_then_holds_at_a_cap():
    from robouse_rsi.integrations.providers.tool_client import _RETRY_BACKOFF

    failure = InfrastructureFailure("HTTP 429", retryable=True, status=429)
    floors = [
        _retry_delay_seconds(attempt, failure, jitter=lambda: 0.0)
        for attempt in range(len(_RETRY_BACKOFF) + 4)
    ]

    assert floors[:5] == [1.0, 2.0, 4.0, 8.0, 16.0]
    assert floors == sorted(floors)
    # Capped rather than doubling forever: past the cap a retry is waiting out
    # a rate limit, and a ladder that keeps doubling holds the GPU idle instead.
    assert floors[-1] == _RETRY_BACKOFF[-1]


def test_the_default_retry_budget_outlasts_a_rate_limit_window():
    """128 rollouts share one account, so 429 is the steady state, not a blip.

    The ladder used to give up after three tries totalling about seven
    seconds, which threw away the episode's Isaac cold start and all the
    progress it had already made. The upper bound is asserted too: the other
    failure mode is a shard that waits so long it holds a GPU for nothing.
    """
    from robouse_rsi.integrations.providers.tool_client import (
        _DEFAULT_MAX_RETRIES,
    )

    failure = InfrastructureFailure("HTTP 429", retryable=True, status=429)
    patience = sum(
        _retry_delay_seconds(attempt, failure, jitter=lambda: 0.0)
        for attempt in range(_DEFAULT_MAX_RETRIES)
    )

    assert 180.0 <= patience <= 600.0


def test_retry_after_header_still_wins_over_jittered_backoff():
    failure = InfrastructureFailure("HTTP 429", retryable=True, retry_after_s=7.5, status=429)

    assert _retry_delay_seconds(0, failure, jitter=lambda: 1.0) == pytest.approx(7.5)


def test_classify_openai_error_reads_retry_after_header():
    error = classify_openai_error(_HTTPError(429, retry_after="7.5"))

    assert error.retryable is True
    assert error.retry_after_s == pytest.approx(7.5)


def test_classify_openai_error_maps_http_400_content_filter_to_capability_failure():
    error = classify_openai_error(
        _HTTPError(
            400,
            body={"error": {"code": "content_filter", "message": "prompt blocked"}},
        )
    )

    assert isinstance(error, CapabilityFailure)
    assert "content_filter" in str(error)


def test_azure_client_surfaces_http_400_content_filter_as_capability_failure(monkeypatch):
    monkeypatch.setattr(
        AzureAgentClient,
        "_azure_complete",
        lambda self, messages, tools: (_ for _ in ()).throw(
            _HTTPError(
                400,
                body={"error": {"code": "content_filter", "message": "prompt blocked"}},
            )
        ),
    )
    client = AzureAgentClient.from_env(_env({DEFAULT_KEY_ENV: "secret"}))

    with pytest.raises(CapabilityFailure, match="content_filter"):
        client.complete([], [])


def test_azure_client_retries_classified_transient_errors(monkeypatch):
    sleeps: list[float] = []
    attempts = {"count": 0}

    def fake_azure(self, messages, tools):
        attempts["count"] += 1
        if attempts["count"] < 3:
            raise _HTTPError(503)
        return _move()

    monkeypatch.setattr(
        "robouse_rsi.integrations.providers.tool_client.time.sleep",
        sleeps.append,
    )
    monkeypatch.setattr(AzureAgentClient, "_azure_complete", fake_azure)
    client = AzureAgentClient.from_env(
        _env({DEFAULT_KEY_ENV: "secret", "L3_INSPECT_MAX_RETRIES": "3"}),
    )

    client.complete([], [])

    assert [1.0 <= sleeps[0] < 2.0, 2.0 <= sleeps[1] < 4.0] == [True, True]


def test_azure_client_fail_fast_on_non_retryable_4xx(monkeypatch):
    monkeypatch.setattr(
        AzureAgentClient,
        "_azure_complete",
        lambda self, messages, tools: (_ for _ in ()).throw(_HTTPError(400)),
    )
    client = AzureAgentClient.from_env(_env({DEFAULT_KEY_ENV: "secret"}))

    with pytest.raises(InfrastructureFailure) as failure:
        client.complete([], [])

    assert failure.value.retryable is False


def test_azure_client_disables_sdk_retries_and_sets_timeout(monkeypatch):
    captured: dict[str, object] = {}

    class _FakeCompletions:
        @staticmethod
        def create(**kwargs):
            return SimpleNamespace(model_dump_json=lambda: json.dumps(_move()))

    class _FakeChat:
        completions = _FakeCompletions

    class _FakeAzureOpenAI:
        def __init__(self, **kwargs):
            captured.update(kwargs)

        chat = _FakeChat()

    monkeypatch.setattr(
        "robouse_rsi.integrations.providers.tool_client.AzureOpenAI",
        _FakeAzureOpenAI,
        raising=False,
    )
    import openai

    monkeypatch.setattr(openai, "AzureOpenAI", _FakeAzureOpenAI)
    client = AzureAgentClient.from_env(
        _env(
            {
                DEFAULT_KEY_ENV: "secret",
                "L3_INSPECT_TIMEOUT_S": "42.5",
                "L3_INSPECT_API_STYLE": "chat",
            }
        ),
    )
    client.complete([], [])

    assert captured["max_retries"] == 0
    assert captured["timeout"] == pytest.approx(42.5)


def test_the_chat_path_forwards_the_reasoning_effort_it_was_configured_with(monkeypatch):
    """It used to force "none" here, which quietly emptied the condition.

    astra does reject every effort but "none" on chat/completions once tools
    are registered, and that is where the forcing came from -- but gpt-5.5
    accepts one and reasons, so forcing it meant a run asking for medium got a
    model thinking zero tokens and returning perfectly plausible tool calls.
    Nothing in the rollout or the results shows that. A 400 does.
    """
    captured: dict[str, object] = {}

    class _FakeCompletions:
        @staticmethod
        def create(**kwargs):
            captured.update(kwargs)
            return SimpleNamespace(model_dump_json=lambda: json.dumps(_move()))

    class _FakeChat:
        completions = _FakeCompletions

    class _FakeAzureOpenAI:
        chat = _FakeChat()

        def __init__(self, **kwargs):
            pass

    import openai

    monkeypatch.setattr(openai, "AzureOpenAI", _FakeAzureOpenAI)
    tools = [{"type": "function", "function": {"name": "done"}}]
    AzureAgentClient.from_env(
        _env({DEFAULT_KEY_ENV: "secret", "L3_INSPECT_API_STYLE": "chat"})
    ).complete([], tools)
    assert captured["reasoning_effort"] == "medium"
    assert captured["parallel_tool_calls"] is False

    AzureAgentClient.from_env(
        _env(
            {
                DEFAULT_KEY_ENV: "secret",
                "L3_INSPECT_API_STYLE": "chat",
                "L3_INSPECT_REASONING_EFFORT": "none",
            }
        )
    ).complete([], tools)
    assert captured["reasoning_effort"] == "none"


def test_policy_reset_preserves_provider_session_opt_out():
    env = _env({"L3_INSPECT_PLANNER": "kimi", "MOONSHOT_API_KEY": "test-value"})
    client = AzureAgentClient.from_env(env)
    policy = JointAgentPolicy(action_spec=_spec(), env=env, client=client)
    policy.reset()
    assert client.session_id is None
    assert policy.audit_config()["policy_config"]["cache_session_id"] is None
    assert "extra_headers" not in client._responses_request([], [])


def test_isolated_worker_hard_deadline_stops_a_stalled_provider(tmp_path, monkeypatch):
    import time

    (tmp_path / "openai.py").write_text(
        "import time\n"
        "class OpenAI:\n"
        "    def __init__(self, **kwargs): self.responses = self\n"
        "    def create(self, **kwargs): time.sleep(30)\n"
    )
    monkeypatch.setenv("PYTHONPATH", str(tmp_path))
    client = AzureAgentClient.from_env(
        _env(
            {
                DEFAULT_KEY_ENV: "test-value",
                "L3_INSPECT_HARD_TIMEOUT_S": "0.25",
                "L3_INSPECT_MAX_RETRIES": "0",
            }
        )
    )
    started = time.monotonic()
    with pytest.raises(InfrastructureFailure, match="hard deadline"):
        client.complete([], [])
    assert time.monotonic() - started < 5
    assert client.provider_status() == {"key0": {"no_status": 1}}
