"""Exercise the Codex boundary without calling a model or simulator."""

import base64
import json
import subprocess
from pathlib import Path

import numpy as np
import pytest

from openrsi.components.agent.roboprobe.eef import EefAgentPolicy
from openrsi.components.agent.roboprobe.joint import JointAgentPolicy
from openrsi.config.roboprobe import client_config_from_env
from openrsi.core.roboprobe import InfrastructureFailure, RoboDojoActionSpec
from openrsi.integrations.providers import codex_structured
from openrsi.integrations.providers.roboprobe_codex import (
    CodexAgentClient,
    _decision_input,
    planner_client_from_env,
)
from openrsi.runtime.roboprobe.evidence import _transcript_secrets
from openrsi.runtime.roboprobe.host import resolve_environment_paths

TOOLS = [
    {
        "type": "function",
        "function": {
            "name": "move_eef",
            "description": "Set grasp targets in meters",
            "parameters": {
                "type": "object",
                "properties": {
                    "left_x": {"type": "number"},
                    "right_x": {"type": "number"},
                },
                "additionalProperties": False,
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "give_up",
            "parameters": {
                "type": "object",
                "properties": {"reason": {"type": "string"}},
                "required": ["reason"],
                "additionalProperties": False,
            },
        },
    },
]


@pytest.fixture
def invocation(monkeypatch, tmp_path):
    seen = {}
    seen["output"] = {
        "decision": {
            "name": "move_eef",
            "arguments": {
                "left_x": 0.2,
                "right_x": None,
            },
        }
    }
    seen["usage"] = {"input_tokens": 100, "output_tokens": 12, "cached_input_tokens": 40}
    monkeypatch.setattr(codex_structured.shutil, "which", lambda _: "/test/codex")

    def run(command, **kwargs):
        seen["command"] = command
        seen["options"] = kwargs
        directory = Path(command[command.index("-C") + 1])
        seen["directory"] = directory
        (directory / "output.json").write_text(json.dumps(seen["output"]))
        kwargs["stdout"].write(
            json.dumps({"type": "thread.started", "thread_id": "thread-123"}) + "\n"
        )
        kwargs["stdout"].write(
            json.dumps({"type": "turn.completed", "usage": seen["usage"]}) + "\n"
        )
        return subprocess.CompletedProcess(command, 0)

    monkeypatch.setattr(codex_structured.subprocess, "run", run)
    seen["env"] = {"L3_INSPECT_TRANSPORT": "codex", "L3_INSPECT_CODEX_DIR": str(tmp_path)}
    return seen


def test_codex_configuration_and_evidence_need_no_api_endpoint_or_key():
    config = client_config_from_env({"L3_INSPECT_TRANSPORT": "codex"})
    assert config["model"] == "gpt-6-astra"
    assert config["provider"] == "codex"
    assert config["api_style"] == "codex_structured"
    assert config["azure_endpoint"] is None
    assert config["api_key_env"] == ""
    assert not config["pin_session"]
    assert _transcript_secrets({"L3_INSPECT_TRANSPORT": "codex"}) == set()
    with pytest.raises(InfrastructureFailure, match="L3_INSPECT_BASE_URL"):
        client_config_from_env({})
    with pytest.raises(InfrastructureFailure, match="TRANSPORT"):
        client_config_from_env({"L3_INSPECT_TRANSPORT": "typo"})


def test_codex_preserves_image_history_and_execution_feedback(invocation, monkeypatch):
    def picture(content):
        return {
            "type": "image_url",
            "image_url": {
                "url": "data:image/png;base64," + base64.b64encode(content).decode(),
            },
        }

    messages = [
        {"role": "system", "content": "Robot embodiment contract"},
        {"role": "user", "content": [picture(b"old")]},
        {
            "role": "assistant",
            "tool_calls": [
                {
                    "id": "prior-call",
                    "type": "function",
                    "function": {"name": "move_eef", "arguments": '{"left_x":0.1}'},
                }
            ],
        },
        {"role": "tool", "tool_call_id": "prior-call", "content": "Executed 5 steps"},
        {"role": "user", "content": [picture(b"current")]},
    ]
    monkeypatch.setenv("OPENAI_API_KEY", "test-key-not-for-codex")
    client = planner_client_from_env(invocation["env"])
    result = client.complete(messages, TOOLS)
    command = invocation["command"]
    assert command[command.index("-s") + 1] == "read-only"
    assert command[command.index("-m") + 1] == "gpt-6-astra"
    assert "--ephemeral" in command and "--ignore-user-config" in command
    for feature in ("shell_tool", "unified_exec", "multi_agent", "multi_agent_v2"):
        assert command[command.index(feature) - 1] == "--disable"
    assert 'web_search="disabled"' in command
    assert "OPENAI_API_KEY" not in invocation["options"]["env"]
    assert invocation["options"]["timeout"] == 360
    prompt = invocation["options"]["input"]
    assert "Executed 5 steps" in prompt and "prior-call" in prompt
    assert prompt.index('"attachment_index": 1') < prompt.index('"attachment_index": 2')
    assert "base64," not in prompt
    image_paths = [Path(command[i + 1]) for i, x in enumerate(command) if x == "-i"]
    assert [path.read_bytes() for path in image_paths] == [b"old", b"current"]
    call = result["choices"][0]["message"]["tool_calls"][0]
    assert call["function"]["name"] == "move_eef"
    assert json.loads(call["function"]["arguments"]) == {"left_x": 0.2}
    assert result["usage"]["total_tokens"] == 112
    assert result["usage"]["prompt_tokens_details"]["cached_tokens"] == 40
    assert result["codex"]["thread_id"] == "thread-123"
    assert result["codex"]["reported_model"] is None
    assert result["codex"]["model_source"] == "requested"
    assert (invocation["directory"] / "roboprobe-response.json").is_file()


@pytest.mark.parametrize(
    "output",
    [
        {"decision": {"name": "unknown_tool", "arguments": {}}},
        {"decision": {"name": "move_eef", "arguments": {"left_x": "invalid"}}},
        {"decision": {"name": "give_up", "arguments": {}}},
    ],
)
def test_invalid_decision_never_becomes_a_tool_call(invocation, output):
    invocation["output"] = output
    client = CodexAgentClient.from_env(invocation["env"])
    with pytest.raises(InfrastructureFailure, match="Codex planner failed"):
        client.complete([], TOOLS)


def test_codex_requires_measured_usage(invocation):
    invocation["usage"] = {}
    with pytest.raises(InfrastructureFailure, match="Codex planner failed"):
        CodexAgentClient.from_env(invocation["env"]).complete([], TOOLS)


@pytest.mark.parametrize("mode", ["joint", "eef"])
def test_real_roboprobe_tools_round_trip_open_target_maps(invocation, mode):
    client = CodexAgentClient.from_env(invocation["env"])
    labels = tuple(f"{arm}_joint{i}" for arm in ("left", "right") for i in range(7))
    spec = RoboDojoActionSpec(
        labels=labels,
        low=np.full(14, -3.14),
        high=np.full(14, 3.14),
        control_hz=25,
        docs="World +z is up",
        max_step=(0.05,) * 14,
    )
    kwargs = {"action_spec": spec, "env": invocation["env"], "client": client}
    if mode == "eef":
        policy = EefAgentPolicy(planner=lambda *_: None, **kwargs)
        name, key, value = "move_eef", "left_z", 0.9
    else:
        policy = JointAgentPolicy(**kwargs)
        name, key, value = "move_joints", "left_joint1", 0.1
    invocation["output"] = {
        "decision": {
            "name": name,
            "arguments": {
                "targets": [{"key": key, "value": value}],
                "note": "Test motion",
            },
        }
    }
    response = client.complete([], policy._tools)
    arguments = json.loads(
        response["choices"][0]["message"]["tool_calls"][0]["function"]["arguments"]
    )
    assert arguments == {"targets": {key: value}, "note": "Test motion"}
    assert policy.audit_config()["transport"] == "codex"
    invocation["output"]["decision"]["arguments"]["targets"].append({"key": key, "value": value})
    with pytest.raises(InfrastructureFailure, match="Codex planner failed"):
        client.complete([], policy._tools)


def test_timeout_has_a_hard_bound_and_separate_call_artifacts(invocation):
    env = {**invocation["env"], "L3_INSPECT_TIMEOUT_S": "300", "L3_INSPECT_HARD_TIMEOUT_S": "45"}
    client = CodexAgentClient.from_env(env)
    first = client.complete([], TOOLS)
    second = client.complete([], TOOLS)
    assert invocation["options"]["timeout"] == 45
    assert first["codex"]["evidence_dir"] != second["codex"]["evidence_dir"]
    for invalid in ("0", "nan", "inf", "-1"):
        with pytest.raises(InfrastructureFailure, match="timeout"):
            CodexAgentClient.from_env({**env, "L3_INSPECT_TIMEOUT_S": invalid})


def test_http_factory_is_unchanged(monkeypatch):
    from openrsi.integrations.providers.roboprobe import AzureAgentClient

    env = {"L3_INSPECT_BASE_URL": "https://example.com/v1"}
    sentinel = object()
    monkeypatch.setattr(
        AzureAgentClient, "from_env", lambda supplied: sentinel if supplied == env else None
    )
    assert planner_client_from_env(env) is sentinel


def test_remote_images_are_rejected_before_invocation():
    with pytest.raises(ValueError, match="inline"):
        _decision_input(
            [
                {
                    "role": "user",
                    "content": [
                        {"type": "image_url", "image_url": {"url": "https://example.com/image.png"}}
                    ],
                }
            ],
            TOOLS,
        )


def test_codex_paths_survive_simulator_working_directory_change(tmp_path, monkeypatch):
    launch = tmp_path / "launch"
    results = tmp_path / "results"
    launch.mkdir()
    results.mkdir()
    monkeypatch.chdir(launch)
    env = resolve_environment_paths(
        {
            "L3_INSPECT_CODEX_DIR": "model-evidence",
            "L3_INSPECT_CODEX_BINARY": "./bin/codex",
        }
    )
    monkeypatch.chdir(results)
    assert Path(env["L3_INSPECT_CODEX_DIR"]) == launch / "model-evidence"
    assert Path(env["L3_INSPECT_CODEX_BINARY"]) == launch / "bin/codex"
    assert resolve_environment_paths({"L3_INSPECT_CODEX_BINARY": "codex"}) == {
        "L3_INSPECT_CODEX_BINARY": "codex",
    }
