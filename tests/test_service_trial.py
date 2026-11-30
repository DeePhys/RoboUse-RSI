import json
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import pytest

from robouse_rsi.execution.policies.service_rollout import run_episode
from robouse_rsi.runtime.services import RoleBinding, ServiceRuntime, ServiceSpec, builtin_registry


def test_official_rollout_routes_calls_and_forwards_controller_state(tmp_path):
    class Environment:
        save_dir = tmp_path / "created-by-service"
        step = 0

        def get_obs(self):
            return {"step": self.step}

        def take_action(self, action):
            assert action == {"target": 1}
            self.step += 1

        def is_episode_end(self):
            return self.step == 1

    class Client:
        def call(self, *, func_name, **kwargs):
            if func_name == "get_action":
                return [{"target": 1}]

    env = Environment()

    def rollout(environment, client):
        environment.ik_continuity_guard = "unchanged guard"
        client.call(func_name="reset")
        client.call(func_name="update_obs", obs=environment.get_obs())
        for action in client.call(func_name="get_action"):
            environment.take_action(action)
        assert environment.is_episode_end()
        client.call(func_name="finalize")

    run_episode(env, Client(), rollout)
    assert env.step == 1 and env.ik_continuity_guard == "unchanged guard"
    calls = [
        json.loads(line) for line in (env.save_dir / "service-calls.jsonl").read_text().splitlines()
    ]
    assert [c["operation"] for c in calls] == [
        "reset",
        "observe",
        "update_obs",
        "get_action",
        "execute",
        "episode_done",
        "finalize",
    ]
    assert len({c["session"] for c in calls if c["role"] == "environment"}) == 1


def test_ik_exception_is_not_translated_by_service_proxy(tmp_path):
    class IKError(ValueError):
        pass

    error = IKError("rejected")

    def execute(action):
        raise error

    env = SimpleNamespace(
        save_dir=tmp_path, get_obs=lambda: {}, take_action=execute, is_episode_end=lambda: False
    )
    client = SimpleNamespace(call=lambda **kw: None)
    with pytest.raises(IKError) as caught:
        run_episode(env, client, lambda environment, _: environment.take_action({}))
    assert caught.value is error
    assert json.loads((tmp_path / "service-calls.jsonl").read_text())["status"] == "failed"


def test_codex_service_keeps_xhigh_and_real_usage_contract(tmp_path, monkeypatch):
    monkeypatch.setenv("OPENAI_API_KEY", "must-not-reach-child")
    payload = {
        "input": [],
        "tools": [{"parameters": {"properties": {"actions": {"minItems": 1, "maxItems": 5}}}}],
    }

    def run(command, **kwargs):
        assert 'model_reasoning_effort="xhigh"' in command
        assert "OPENAI_API_KEY" not in kwargs["env"]
        Path(command[command.index("-o") + 1]).write_text(
            json.dumps({"actions": [[0] * 14], "execution_note": "hold"})
        )
        kwargs["stdout"].write(
            json.dumps(
                {
                    "type": "turn.completed",
                    "usage": {"input_tokens": 100, "output_tokens": 10, "cached_input_tokens": 20},
                }
            )
            + "\n"
        )
        return SimpleNamespace(returncode=0)

    with (
        patch("robouse_rsi.integrations.providers.codex.shutil.which", return_value="/fake/codex"),
        patch("robouse_rsi.integrations.providers.codex.subprocess.run", run),
    ):
        with ServiceRuntime(
            {"codex": ServiceSpec("codex_actions", {"model": "gpt-6-astra"})},
            {"planner": RoleBinding("codex", ("generate",), {"effort": "xhigh"})},
            builtin_registry(),
        ) as runtime:
            response = runtime.role("planner").call(payload, directory=str(tmp_path))
    assert response["usage"]["input_tokens"] == 100
    assert response["output"][0]["name"] == "act"
    assert json.loads((tmp_path / "service-call.json").read_text())["role"] == "planner"
