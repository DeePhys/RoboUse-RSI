"""Reviewer YAML reaches the native loop using only in-process test services."""

import json
from dataclasses import replace
from pathlib import Path

import pytest
import yaml
from PIL import Image
from test_window_supervision import Environment, Policy

from robouse_rsi.config.supervision import SPOTTER_PRESETS
from robouse_rsi.config.window_supervision import reviewer_config_path
from robouse_rsi.core.services import AdapterRegistry, BaseAdapter
from robouse_rsi.runtime.runners import window_supervision as supervised_rollout


class RecordingPolicy(Policy):
    def __init__(self):
        super().__init__()
        self.calls = []

    def call(self, func_name, **kwargs):
        self.calls.append(func_name)
        return super().call(func_name, **kwargs)


class Reviewer(BaseAdapter):
    operations = frozenset({"generate"})

    def __init__(self, env):
        self.env = env
        self.calls = []
        self.starts = self.closes = 0

    def start(self):
        self.starts += 1

    def close(self):
        self.closes += 1

    def call(self, operation, payload, options, context):
        self.calls.append((context.role, self.env.step, payload, options))
        if context.role == "screen":
            return {"risk": 8, "reason": "stalled policy"}
        if "POST-REPAIR" in payload["prompt"]:
            return {"verdict": "continue", "reason": "correction completed", "plan": []}
        return {
            "verdict": "repair",
            "reason": "retry grasp",
            "plan": [{"op": "gripper", "arm": "right", "delta": [0, 0, 0], "gripper": "open"}],
        }


@pytest.fixture
def runtime(monkeypatch):
    env, policy = Environment(limit=12), RecordingPolicy()
    reviewer = Reviewer(env)
    repairs = []

    def registry():
        value = AdapterRegistry()
        value.register("test_review", lambda _: reviewer)
        return value

    def execute_plan(plan):
        repairs.append((env.step, plan))
        env.take_action({})
        return {"ok": True, "steps": 1}

    env.execute_plan = execute_plan
    monkeypatch.setattr(supervised_rollout, "builtin_registry", registry)
    monkeypatch.setattr(
        supervised_rollout,
        "save_observation",
        lambda obs, _: (
            replace(obs, images={"montage": f"step-{obs.step}.jpg"}),
            {"step": obs.step},
        ),
    )
    return env, policy, reviewer, repairs


def config_file(tmp_path, *, screening=True, include_screen=True, supervision=None):
    bindings = {
        "judge": {"service": "reviewer", "operation": "generate", "profile": {"effort": "high"}}
    }
    if include_screen:
        bindings["screen"] = {
            "service": "reviewer",
            "operation": "generate",
            "profile": {"temperature": 0},
        }
    value = {
        "services": {"reviewer": {"adapter": "test_review"}},
        "bindings": bindings,
        "method": {
            "name": "window_supervision",
            "settings": {
                "screening": screening,
                "judge_without_screen": not screening,
            },
        },
        "supervision": supervision or {},
    }
    path = tmp_path / "reviewers.yaml"
    path.write_text(yaml.safe_dump(value))
    return path


def native_example(bank):
    directory = bank / "robodojo/align_blocks/approved"
    directory.mkdir(parents=True)
    (directory / "notes.json").write_text(json.dumps({"approved": True}))
    (directory / "raw.json").write_text(json.dumps({"kind": "repair"}))
    Image.new("RGB", (4, 4), "white").save(directory / "frame.png")
    (directory / "exemplar.txt").write_text(
        "Separate training episode.\n[[IMAGE:robodojo/align_blocks/approved/frame.png]]\n"
    )
    return directory


def test_reviewer_yaml_applies_history_schedule_budget_and_one_shot(tmp_path, runtime):
    env, policy, reviewer, repairs = runtime
    example = native_example(tmp_path / "bank")
    config = config_file(
        tmp_path,
        supervision={
            "history": {"telemetry_chunks": 2, "keep_recent_turns": 1},
            "bounded": False,
            "confirm_windows": 1,
            "risk_threshold": 8,
            "max_interventions": 1,
            "one_shot": True,
            "fewshot_bank": "bank",
        },
    )
    output = tmp_path / "episode"
    report = supervised_rollout.run_episode(
        env,
        policy,
        env,
        directory=output,
        reviewer_config=config,
        window_chunks=2,
        task="align_blocks",
    )
    recorded = report["supervision"]
    assert recorded["history"] == {"telemetry_chunks": 2, "keep_recent_turns": 1}
    assert recorded["bounded"] is False
    assert recorded["confirm_windows"] == 1 and recorded["risk_threshold"] == 8
    assert recorded["window_chunks"] == 2 and recorded["max_interventions"] == 1
    assert report["interventions"] == len(repairs) == 1
    assert repairs[0][0] == 2  # synchronous first window; no speculative policy advance
    assert policy.resets == 2 and reviewer.starts == reviewer.closes == 1
    assert recorded["examples"][0]["id"] == str(example)
    judges = [call for call in reviewer.calls if call[0] == "judge"]
    screens = [call for call in reviewer.calls if call[0] == "screen"]
    image = str(example / "frame.png")
    assert screens and judges
    assert all(image not in payload["images"] for _, _, payload, _ in screens)
    assert all(payload["images"][0] == image for _, _, payload, _ in judges)
    assert all("WORKED EXAMPLE (1)" in payload["prompt"] for _, _, payload, _ in judges)
    assert all(options["effort"] == "high" for _, _, _, options in judges)
    evidence = json.loads(judges[-1][2]["prompt"].splitlines()[-1])
    assert len(evidence["recent_memory"]) == 2
    assert len(judges[-1][2]["images"]) == 7  # example + first/recent/current review pairs
    assert (
        json.loads((output / "episodes/episode_000/result.json").read_text())["metrics"][
            "supervision"
        ]
        == recorded
    )
    assert (
        __import__("yaml").safe_load((output / "config.yaml").read_text())["bindings"]["judge"][
            "service"
        ]
        == "reviewer"
    )


@pytest.mark.parametrize("bounded, first_repair", [(False, 2), (True, 4)])
def test_yaml_bounded_switch_controls_real_policy_lookahead(
    tmp_path, runtime, bounded, first_repair
):
    env, policy, reviewer, repairs = runtime
    config = config_file(
        tmp_path,
        supervision={
            "bounded": bounded,
            "confirm_windows": 1,
            "max_interventions": 1,
        },
    )
    supervised_rollout.run_episode(
        env,
        policy,
        env,
        directory=tmp_path / "episode",
        reviewer_config=config,
        window_chunks=2,
    )
    assert repairs[0][0] == first_repair
    assert len(repairs) == 1


def test_judge_only_yaml_binding_judges_every_window_without_screen(tmp_path, runtime):
    env, policy, reviewer, repairs = runtime
    config = config_file(
        tmp_path,
        screening=False,
        include_screen=False,
        supervision={
            "bounded": False,
            "max_interventions": 0,
        },
    )
    report = supervised_rollout.run_episode(
        env,
        policy,
        env,
        directory=tmp_path / "episode",
        reviewer_config=config,
        window_chunks=2,
    )
    assert [role for role, *_ in reviewer.calls] == ["judge"] * report["windows"]
    assert report["review_calls"] == report["windows"] == 6
    assert not repairs and policy.resets == 1
    assert report["supervision"]["judge_without_screen"] is True


def test_screening_yaml_requires_screen_binding_before_startup(tmp_path, runtime):
    env, policy, reviewer, repairs = runtime
    config = config_file(tmp_path, screening=True, include_screen=False)
    with pytest.raises(ValueError, match="Reviewer bindings require.*screen"):
        supervised_rollout.run_episode(
            env,
            policy,
            env,
            directory=tmp_path / "episode",
            reviewer_config=config,
        )
    assert not policy.calls and not reviewer.calls and reviewer.starts == 0
    assert env.step == 0 and not repairs


@pytest.mark.parametrize("problem", ["missing-bank", "missing-task", "wrong-benchmark"])
def test_invalid_one_shot_fails_before_policy_or_model(tmp_path, runtime, problem):
    env, policy, reviewer, repairs = runtime
    bank = tmp_path / "bank"
    if problem == "wrong-benchmark":
        native_example(bank)
        (bank / "robodojo").rename(bank / "robotwin")
    config = config_file(tmp_path, supervision={"one_shot": True, "fewshot_bank": "bank"})
    with pytest.raises(ValueError, match="example bank|requires task|found 0"):
        supervised_rollout.run_episode(
            env,
            policy,
            env,
            directory=tmp_path / "episode",
            reviewer_config=config,
            task=None if problem == "missing-task" else "align_blocks",
        )
    assert not policy.calls and not reviewer.calls and reviewer.starts == 0
    assert env.step == 0 and not repairs


@pytest.mark.parametrize("condition", SPOTTER_PRESETS)
def test_all_shipped_native_conditions_run_the_actual_workflow(tmp_path, runtime, condition):
    env, policy, reviewer, repairs = runtime
    source = (
        Path(__file__).resolve().parents[1]
        / "robouse_rsi/recipes/supervision"
        / ("spotter_robodojo_" + condition.replace("-", "_") + ".yaml")
    )
    old_source = source.parents[1] / "experiments" / source.name
    assert reviewer_config_path(old_source) == source
    config = yaml.safe_load(source.read_text())
    # Substitute only model transport; use the shipped methods and settings.
    config["services"] = {"reviewer": {"adapter": "test_review"}}
    for binding in config["bindings"].values():
        binding["service"] = "reviewer"
    if condition.endswith("one-shot"):
        native_example(tmp_path / "bank")
        config["supervision"]["fewshot_bank"] = "bank"
    path = tmp_path / "condition.yaml"
    path.write_text(yaml.safe_dump(config))
    report = supervised_rollout.run_episode(
        env,
        policy,
        env,
        directory=tmp_path / "episode",
        reviewer_config=path,
        task="align_blocks",
    )
    settings = report["supervision"]
    assert settings["bounded"] is False
    assert settings["window_chunks"] == (2 if condition == "qwen-short" else 1)
    assert settings["history"]["keep_recent_turns"] == (3 if condition == "qwen-short" else 20)
    roles = [call[0] for call in reviewer.calls]
    assert "judge" in roles
    assert ("screen" not in roles) == (condition == "gpt-no-screen")
    assert len(settings["examples"]) == int(condition.endswith("one-shot"))
    assert repairs and any("POST-REPAIR" in call[2]["prompt"] for call in reviewer.calls)
