"""Motion runtime obeys the shared recording/robot contracts."""

import json
from dataclasses import replace
from types import SimpleNamespace

import pytest
from test_roboprobe_joint import _move, _spec
from test_roboprobe_runtime import FakeEnvironment, FakePolicy

from robouse_rsi.core.motion import InfrastructureFailure, MotionPlan
from robouse_rsi.core.recording import record_evidence
from robouse_rsi.core.recording_format import LAYOUT
from robouse_rsi.core.types import Action
from robouse_rsi.evaluation.records.interaction_records import read_episode_events
from robouse_rsi.runtime.hosts.motion import joint
from robouse_rsi.runtime.recording import ExperimentRecorder


def test_actual_prefix_is_recorded_and_raw_exchange_can_be_training_data(tmp_path, monkeypatch):
    env = FakeEnvironment(limit=2)
    env.control_freq = 25
    from types import SimpleNamespace

    env.obs_manager = SimpleNamespace(collect_freq=25)

    class Client:
        def complete(self, messages, tools):
            record_evidence("llm", "request.submitted", body={"messages": messages, "tools": tools})
            response = _move({"left_joint1": 0.1})
            response["choices"][0]["message"]["role"] = "assistant"
            record_evidence("llm", "response.received", body=response)
            return response

    monkeypatch.setattr(joint, "_action_spec", lambda env: replace(_spec(), max_step=(0.025,) * 14))
    monkeypatch.setattr(joint, "planner_client_from_env", lambda options: Client())
    joint.eval_one_episode(
        env,
        None,
        directory=tmp_path / "run",
        options={"L3_INSPECT_BASE_URL": "https://example.invalid/v1"},
    )
    episode = tmp_path / "run/episodes/episode_000"
    rows = read_episode_events(episode, storage=LAYOUT)
    transitions = [r for r in rows if r["event"] == "robot.transition"]
    assert len(transitions) == len(env.actions) == 2
    assert transitions[0]["data"]["action_schema"]["action_type"] == "joint"
    assert "left_arm_joint_state" in transitions[0]["data"]["action_schema"]["fields"]
    assert len(list((episode / "llm").glob("*.json"))) == 1
    assert sum(r["event"] == "request.submitted" for r in rows) == 1
    assert not list((tmp_path / "run").rglob("*transcript*"))
    # Training extraction observes the real exchange, not a fabricated act result.
    from robouse_rsi.runtime.datasets.dialogues import dialogue

    llm = [r for r in rows if r["category"] == "llm"]
    # Inline request data is already encoded into linked canonical assets.
    sample = dialogue(llm, {"success": False})
    assert sample is not None
    from acceptance_records import check_products

    check_products(tmp_path / "run", method="roboprobe", frames=2, cameras=1)


@pytest.mark.parametrize("hold, expected", [(False, 0), (True, 1)])
def test_finish_is_zero_step_unless_reference_hold_is_selected(
    tmp_path, monkeypatch, hold, expected
):
    monkeypatch.setenv("ROBOUSE_RSI_RECORDING_PRIMARY", "interaction")
    recording = ExperimentRecorder(tmp_path / "run")
    env, policy = FakeEnvironment(), FakePolicy()
    context = joint.MotionPlanningContext(env, policy, recording.episode(), stop_hold=hold)
    stop = Action(
        "robot",
        "joint",
        {"left_arm_joint_state": [0] * 6},
        metadata={"request_stop": True, "stop_reason": "give_up"},
    )
    assert context.execute(MotionPlan([stop])) is False
    assert len(env.actions) == expected
    assert policy.confirmed == [expected]


def test_native_rejection_does_not_emit_robot_transition(tmp_path, monkeypatch):
    monkeypatch.setenv("ROBOUSE_RSI_RECORDING_PRIMARY", "interaction")
    recording = ExperimentRecorder(tmp_path / "run")
    env, policy = FakeEnvironment(), FakePolicy()
    env.take_action = lambda action: None
    context = joint.MotionPlanningContext(env, policy, recording.episode())
    with pytest.raises(InfrastructureFailure, match="accepted no action"):
        context.execute(MotionPlan([Action("robot", "joint", {})]))
    rows = read_episode_events(tmp_path / "run/episodes/episode_000", storage=LAYOUT)
    assert not any(row["event"] == "robot.transition" for row in rows)


def test_provider_failure_is_unknown_outcome_and_is_raised(tmp_path, monkeypatch):
    monkeypatch.setenv("ROBOUSE_RSI_RECORDING_PRIMARY", "interaction")
    env = FakeEnvironment()
    failure = InfrastructureFailure("provider unavailable")
    monkeypatch.setattr(joint, "_action_spec", lambda env: replace(_spec(), max_step=(0.025,) * 14))
    monkeypatch.setattr(joint, "planner_client_from_env", lambda options: object())
    with pytest.raises(InfrastructureFailure, match="provider unavailable"):
        joint.eval_one_episode(
            env,
            None,
            directory=tmp_path / "run",
            options={},
            policy_factory=lambda **kwargs: FakePolicy(error=failure),
        )
    assert env._robouse_rsi_motion_error is failure
    result = json.loads((tmp_path / "run/result.json").read_text())
    assert result["task"]["success"] is None
    assert result["execution"]["status"] == "error"
    assert not env.actions


@pytest.mark.parametrize("reward", [0.0, 1.0])
@pytest.mark.parametrize("policy_failure", [False, True])
def test_early_policy_stop_finalizes_native_success(tmp_path, monkeypatch, reward, policy_failure):
    from robouse_rsi.core.motion import CapabilityFailure

    monkeypatch.setenv("ROBOUSE_RSI_RECORDING_PRIMARY", "interactions")
    env = FakeEnvironment(limit=500)
    env.end_flag = [False]
    checks = []

    def get_reward(*, final_check):
        checks.append(final_check)
        return [reward if final_check else 0.0]

    def is_episode_end():
        if env.end_flag[0]:
            return True
        final_check = not env.success[0]
        score = get_reward(final_check=final_check)[0]
        if score > 1 - 1e-3 or final_check:
            env.end_flag[0] = True
            env.success[0] = score > 1 - 1e-3
        return env.end_flag[0]

    env.reward_manager = SimpleNamespace(get_reward=get_reward)
    env.is_episode_end = is_episode_end
    monkeypatch.setattr(joint, "_action_spec", lambda env: _spec())
    monkeypatch.setattr(joint, "planner_client_from_env", lambda options: object())
    error = CapabilityFailure("invalid decision") if policy_failure else None
    joint.eval_one_episode(
        env,
        None,
        directory=tmp_path / "run",
        options={},
        policy_factory=lambda **kwargs: FakePolicy(stop=True, error=error),
    )
    result = json.loads((tmp_path / "run/episodes/episode_000/result.json").read_text())
    assert env.end_flag == [True]
    assert env.success == [bool(reward)]
    assert result["task"]["success"] is bool(reward)
    assert result["task"]["score"] == reward
    assert True in checks
    assert not env.actions
    assert env.take_action_cnt == [0]
    assert env.step_lim == 500
