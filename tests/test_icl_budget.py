"""A decision budget must preserve native scoring without padding robot actions."""

import json
from types import SimpleNamespace
from unittest.mock import Mock

import numpy as np
import pytest

from robouse_rsi.config.icl import DialogueConfig
from robouse_rsi.evaluation.runners import robodojo as robodojo_evaluation
from robouse_rsi.execution.policies.failure import PolicyServiceError
from robouse_rsi.execution.policies.icl import rollout as icl_rollout


def episode(tmp_path, monkeypatch, *, reward=0.0, step_limit=200, max_turns=2):
    config = DialogueConfig(max_turns=max_turns)
    monkeypatch.setattr(icl_rollout, "load_config", lambda _: config)
    monkeypatch.setenv("ASTRA_TRACKING_GUARD", "0")
    observation = {
        "state": {},
        "vision": {
            camera: {"color": np.ones((2, 2, 3), dtype=np.uint8)}
            for camera in ("cam_head", "cam_left_wrist", "cam_right_wrist")
        },
    }
    env = SimpleNamespace(
        num_envs=1,
        save_dir=tmp_path,
        step_lim=step_limit,
        take_action_cnt=[0],
        end_flag=[False],
        success=[False],
        reward_manager=SimpleNamespace(get_reward=Mock(return_value=[reward])),
        get_obs=Mock(return_value=observation),
        get_obs_batch=Mock(),
        eval_result={"details": {}},
        persist_resume_manifest=Mock(),
    )

    def take_action(action):
        env.take_action_cnt[0] += 1

    env.take_action = Mock(side_effect=take_action)
    env.is_episode_end = lambda: env.take_action_cnt[0] >= env.step_lim or env.end_flag[0]

    def policy(func_name, **kwargs):
        if func_name == "get_action":
            return [{"joint_target": [0.0]}] * 3

    env.model_client = SimpleNamespace(call=Mock(side_effect=policy))

    def native_run():
        env.eval_one_episode()
        env.eval_result["details"][0] = {
            "layout_id": 0,
            "success": bool(env.success[0]),
            "score": float(env.success[0]),
        }
        env.eval_result["eval_time"] = 1
        return "native result"

    env.run_eval = native_run
    robodojo_evaluation.bind_evaluation(env, icl_rollout.eval_one_episode)
    return env


@pytest.mark.parametrize("reward,success", [(0.0, False), (1.0, True)])
def test_decision_budget_finalizes_and_preserves_native_result(
    tmp_path, monkeypatch, reward, success
):
    env = episode(tmp_path, monkeypatch, reward=reward)
    assert env.run_eval() == "native result"

    assert env.take_action_cnt == [6]
    assert env.take_action.call_count == 6
    assert env.step_lim == 200
    methods = [call.kwargs["func_name"] for call in env.model_client.call.call_args_list]
    assert methods.count("get_action") == 2
    assert methods[-1] == "finalize"
    env.reward_manager.get_reward.assert_called_once_with(final_check=True)
    env.get_obs_batch.assert_called_once_with(env_idx_list=[0], last_frame=True)
    result = json.loads((tmp_path / "_result.json").read_text())
    assert result["details"]["0"] == {
        "layout_id": 0,
        "success": success,
        "score": float(success),
        "execution_status": "budget_exhausted",
        "termination_reason": "max_dialogue_turns",
        "executed_steps": 6,
        "dialogue_turns": 2,
        "max_dialogue_turns": 2,
    }
    assert env._policy_failure is None
    env.persist_resume_manifest.assert_called_once()


def test_step_budget_takes_priority_and_never_gets_extra_actions(tmp_path, monkeypatch):
    env = episode(tmp_path, monkeypatch, step_limit=4)
    env.run_eval()
    assert env.take_action_cnt == [4]
    assert env.take_action.call_count == 4
    assert env._rollout_termination is None
    env.reward_manager.get_reward.assert_not_called()
    env.get_obs_batch.assert_not_called()


def test_budget_does_not_hide_failed_finalization(tmp_path, monkeypatch):
    env = episode(tmp_path, monkeypatch)
    original = env.model_client.call.side_effect

    def policy(func_name, **kwargs):
        if func_name == "finalize":
            raise RuntimeError("RPC failed")
        return original(func_name, **kwargs)

    env.model_client.call.side_effect = policy
    preserve = Mock()
    monkeypatch.setattr(robodojo_evaluation, "preserve_failure", preserve)
    monkeypatch.setattr(robodojo_evaluation, "finalize_policy_failure", lambda _: False)
    with pytest.raises(PolicyServiceError, match="finalize failed"):
        env.run_eval()
    assert env._rollout_termination is None
    assert env.eval_result["details"] == {}
    assert env._policy_failure["method"] == "finalize"
    assert not (tmp_path / "_result.json").exists()
    preserve.assert_called_once_with(env)


def test_budget_rejects_nonfinite_score(tmp_path, monkeypatch):
    env = episode(tmp_path, monkeypatch, reward=float("nan"))
    with pytest.raises(ValueError, match="non-finite reward"):
        env.run_eval()
    assert env._rollout_termination is None
    assert env.eval_result["details"] == {}
    assert not (tmp_path / "_result.json").exists()


def test_budget_annotation_is_reset_between_episodes(tmp_path, monkeypatch):
    env = episode(tmp_path, monkeypatch)
    env.run_eval()
    assert env._rollout_termination["execution_status"] == "budget_exhausted"
    env.run_eval()
    assert env._rollout_termination is None
    # An already terminal environment must not receive another action.
    assert env.take_action.call_count == 6


def test_rollout_rejects_incompatible_config_before_policy_io(tmp_path, monkeypatch):
    env = episode(tmp_path, monkeypatch)
    monkeypatch.setattr(
        icl_rollout, "load_config", lambda _: DialogueConfig(rollout_method={"name": "agent"})
    )
    with pytest.raises(ValueError, match="different runtime context"):
        icl_rollout.eval_one_episode(env, env.model_client)
    env.model_client.call.assert_not_called()
    env.take_action.assert_not_called()


def test_replacing_chunk_workflow_preserves_native_receipts(tmp_path, monkeypatch):
    from robouse_rsi.orchestration.workflows.action_chunks import ActionChunkWorkflow

    env = episode(tmp_path, monkeypatch, max_turns=2)
    lengths = []

    class FirstActionOnly(ActionChunkWorkflow):
        def run(self, context):
            context.start()
            while not context.ended() and not context.budget_exhausted():
                chunk = context.propose()
                lengths.append(len(chunk))
                context.execute(chunk[:1])
            context.finish(budget_exhausted=context.budget_exhausted())

    icl_rollout.eval_one_episode(env, env.model_client, workflow=FirstActionOnly())
    assert lengths == [3, 3]
    assert env.take_action_cnt == [2]
    assert env._rollout_termination["dialogue_turns"] == 2
    calls = env.model_client.call.call_args_list
    assert [
        c.kwargs["obs"]["astra_meta"]["step"]
        for c in calls
        if c.kwargs["func_name"] == "update_obs"
    ] == [0, 1, 2]
