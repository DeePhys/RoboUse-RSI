"""Native RoboCasa evaluators share batch handling while retaining their observation contracts."""

import json
from types import SimpleNamespace
from unittest.mock import Mock

import numpy as np
import pytest

from robouse_rsi.evaluation.runners import robocasa, robocasa_batch, robocasa_tracked
from robouse_rsi.integrations.benchmarks.codecs.robocasa import (
    arm_to_environment_action,
    to_environment_action,
)


@pytest.mark.parametrize("evaluator", [robocasa, robocasa_tracked])
def test_batch_runs_native_episode_and_writes_results(evaluator, tmp_path, monkeypatch):
    monkeypatch.setattr(robocasa_batch, "seed_everywhere", Mock())
    cfg = evaluator.RemoteEvalConfig("PnPCounterToCab", 3, 2, "unused", tmp_path, "smoke")
    image = np.zeros((2, 2, 3), dtype=np.uint8)
    observation = {
        "robot0_agentview_left_image": image,
        "robot0_agentview_right_image": image,
        "robot0_eye_in_hand_image": image,
        "robot0_gripper_qpos": np.zeros(2),
        "robot0_eef_pos": np.zeros(3),
        "robot0_eef_quat": np.zeros(4),
        "robot0_base_pos": np.zeros(3),
        "robot0_base_quat": np.zeros(4),
    }
    envs = []

    def create(config, *, seed, episode_idx):
        assert seed == (config.seed + episode_idx) * 256
        env = Mock(action_dim=12, action_spec=(np.zeros(12),), robots=())
        env.step.return_value = (observation, 0, False, {})
        env.get_ep_meta.return_value = {"lang": f"pick {episode_idx}"}
        env._check_success.side_effect = lambda: env.step.call_count > 10
        envs.append(env)
        return env

    def infer(obs, instruction, *, seed, request_id, **options):
        assert ("proprio_ext" in obs) == (evaluator is robocasa)
        assert instruction == f"pick {len(envs) - 1}"
        return SimpleNamespace(
            seeds=np.array([seed], dtype=np.int64),
            actions=np.zeros((1, cfg.chunk_size, 7)),
            values=np.zeros(1),
            request_id=request_id,
            future_images={},
        )

    video = Mock()
    result = evaluator.run_evaluation(
        cfg,
        client=SimpleNamespace(infer=infer),
        env_factory=create,
        video_saver=video,
        future_video_saver=Mock(),
    )
    assert json.loads((tmp_path / "result.json").read_text()) == result
    assert result["complete"] and result["validated"] and result["success_rate"] == 1
    assert [row["environment_seed"] for row in result["episodes"]] == [768, 1024]
    assert video.call_count == 2
    records = [json.loads(line) for line in (tmp_path / "queries.jsonl").read_text().splitlines()]
    assert [row["episode_index"] for row in records] == [0, 1]
    for env in envs:
        env.reset.assert_called_once()
        env.close.assert_called_once()
        np.testing.assert_array_equal(env.step.call_args.args[0], [0] * 11 + [-1])


def test_mobile_and_arm_only_action_contracts():
    native = np.arange(12, dtype=np.float32)
    assert to_environment_action(native, 12) is native
    arm = native[:7]
    assert arm_to_environment_action(arm, 7) is arm
    for convert in (arm_to_environment_action, to_environment_action):
        mobile = convert(arm, 12)
        assert mobile.dtype == arm.dtype
        np.testing.assert_array_equal(mobile, [*arm, 0, 0, 0, 0, -1])
    with pytest.raises(RuntimeError):
        arm_to_environment_action(native, 12)
    with pytest.raises(RuntimeError):
        to_environment_action(native, 7)
