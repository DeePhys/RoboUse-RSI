"""Native policy turn limits retain the real verdict and a distinct budget status."""

import json
from pathlib import Path
from types import SimpleNamespace

import pytest

from robouse_rsi.runtime.hosts.native_episode import run_reported_episode


def native_environment(tmp_path, success):
    env = SimpleNamespace(
        eval_seed=0,
        env_seeds=[0],
        success=[True],
        eval_one_episode=lambda: None,
        save_dir=tmp_path / "native",
    )
    env.is_episode_end = lambda: not env.success[0]

    def run_eval():
        env.eval_one_episode()
        env.save_dir.mkdir()
        (env.save_dir / "_result.json").write_text(
            json.dumps(
                {
                    "details": {"0": {"layout_id": 0, "success": success, "score": float(success)}},
                }
            )
        )

    env.run_eval = run_eval
    return env


@pytest.mark.parametrize("success", [False, True])
@pytest.mark.parametrize("policy_status", ["call_budget", "completed"])
def test_native_turn_budget_retains_benchmark_verdict(tmp_path, success, policy_status):
    config = tmp_path / "config.json"
    config.write_text("{}")
    env = native_environment(tmp_path, success)

    def runner(environment, config_path, output, **kwargs):
        Path(output).mkdir(parents=True)
        return {
            "completed": True,
            "scored": True,
            "success": success,
            "status": policy_status,
            "steps": 7,
            "benchmark": {"success": success, "steps": 7, "status": "finished"},
        }

    output = tmp_path / "recording"
    run_reported_episode(env, config, output, task="stack_bowls", runner=runner, method="HexaShell")
    expected_status = "budget_exhausted" if policy_status == "call_budget" else "completed"
    for path in (output / "result.json", output / "episodes/episode_000/result.json"):
        result = json.loads(path.read_text())
        assert result["execution"]["status"] == expected_status
        assert result["task"]["success"] is success


@pytest.mark.parametrize(
    "error,status",
    [
        (TimeoutError("wall-time limit"), "error"),
        (RuntimeError("Code policy policy failed: worker_error"), "error"),
        (KeyboardInterrupt(), "interrupted"),
    ],
)
def test_native_failure_never_becomes_scored_budget(tmp_path, error, status):
    config = tmp_path / "config.json"
    config.write_text("{}")
    env = native_environment(tmp_path, False)

    def runner(*args, **kwargs):
        raise error

    output = tmp_path / "recording"
    with pytest.raises(type(error)):
        run_reported_episode(
            env,
            config,
            output,
            task="stack_bowls",
            runner=runner,
            method="HexaShell",
        )
    result = json.loads((output / "result.json").read_text())
    assert result["execution"]["status"] == status
    assert result["task"]["success"] is None
    assert not (env.save_dir / "_result.json").exists()
