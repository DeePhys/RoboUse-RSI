"""Native host, executed budgets and failure isolation for migrated RoboProbe."""

from types import SimpleNamespace

import numpy as np
import pytest

from robouse_rsi.core.motion import Action, MotionPlan
from robouse_rsi.integrations.benchmarks.robodojo.motion.adapter import _observation
from robouse_rsi.runtime.hosts.motion import joint


class FakeEnvironment:
    def __init__(self, limit=2):
        self.step_lim = limit
        self.take_action_cnt = [0]
        self.success = [True]
        self.actions = []
        self.env_seeds = [7]
        self.task_name = "unit"
        self.reads = 0
        self.model_client = object()

    def get_obs(self):
        self.reads += 1
        return {
            "vision": {"cam_head": {"color": np.full((4, 4, 3), [255, 0, 0], dtype=np.uint8)}},
            "state": {
                "left_arm_joint_state": np.zeros(6),
                "left_ee_joint_state": np.zeros(1),
                "right_arm_joint_state": np.zeros(6),
                "right_ee_joint_state": np.zeros(1),
            },
            "instruction": "pick the block",
            "env_idx": 0,
            "score": "private",
        }

    def take_action(self, action):
        assert not self.is_episode_end(), "action after official termination"
        self.actions.append(action)
        self.take_action_cnt[0] += 1

    def is_episode_end(self):
        return not self.success[0] or self.take_action_cnt[0] >= self.step_lim


class FakePolicy:
    calls = 1
    hindsight = None

    def __init__(self, error=None, stop=False):
        self.error = error
        self.stop = stop
        self.confirmed = []

    def prepare(self, observation):
        self.observation = observation

    def audit_config(self):
        return {"scene": {"init_seed": 7}}

    def transcript(self):
        return []

    def act(self, observation):
        if self.error is not None:
            raise self.error
        meta = {"request_stop": True, "stop_reason": "give_up"} if self.stop else {}
        return MotionPlan(
            [Action("robot", "joint", observation.robot_state, metadata=meta) for _ in range(4)]
        )

    def confirm_executed(self, played):
        self.confirmed.append(played)


def test_public_observation_keeps_rgb_and_excludes_score():
    observation = _observation(FakeEnvironment(), policy_step=3)
    assert observation.images["cam_head"][0, 0].tolist() == [255, 0, 0]
    assert observation.metadata["layout_id"] == 7
    assert observation.remaining_steps == 2
    assert observation.step == 0
    assert "score" not in observation.metadata


@pytest.mark.parametrize("name", ["motion_joint", "motion_eef"])
def test_host_binds_selected_episode_without_policy_server(monkeypatch, name):
    from robouse_rsi.runtime.hosts.motion import eef
    from robouse_rsi.runtime.hosts.motion.host import bind_rollout

    module = joint if name.endswith("joint") else eef
    calls = []
    monkeypatch.setattr(module, "eval_one_episode", lambda env, client: calls.append((env, client)))
    environment = FakeEnvironment()
    environment.run_eval = lambda: None
    bind_rollout(environment, name)
    environment.eval_one_episode()
    assert calls == [(environment, environment.model_client)]


@pytest.mark.parametrize("value", [None, "", "  "])
def test_native_host_keeps_reference_eval_image_history_defaults(tmp_path, value):
    from robouse_rsi.runtime.hosts.motion.host import prepare_environment_paths

    env = (
        {}
        if value is None
        else {
            "L3_INSPECT_KEEP_ALL_IMAGES": value,
            "L3_INSPECT_IMAGE_HORIZON": value,
        }
    )
    prepare_environment_paths(tmp_path, tmp_path / "runs", env)
    assert env["L3_INSPECT_KEEP_ALL_IMAGES"] == "0"
    assert env["L3_INSPECT_IMAGE_HORIZON"] == "2"
    assert env["L3_INSPECT_REASONING_EFFORT"] == "medium"
    assert env["L3_INSPECT_HARD_TIMEOUT_S"] == "90"
    assert "L3_INSPECT_MAX_LLM_CALLS" not in env
    assert "L3_INSPECT_ENV_STEP_LIMIT" not in env


def test_reference_defaults_preserve_explicit_experiment_overrides():
    from robouse_rsi.runtime.hosts.motion.host import apply_reference_defaults

    env = {
        "L3_INSPECT_KEEP_ALL_IMAGES": "1",
        "L3_INSPECT_IMAGE_HORIZON": "5",
        "L3_INSPECT_MAX_LLM_CALLS": "23",
        "L3_INSPECT_ENV_STEP_LIMIT": "50",
        "L3_INSPECT_REASONING_EFFORT": "high",
        "L3_INSPECT_HARD_TIMEOUT_S": "0",
    }
    assert apply_reference_defaults(dict(env)) == env


def test_reference_deadline_keeps_kimi_profile():
    from robouse_rsi.runtime.hosts.motion.host import apply_reference_defaults

    env = apply_reference_defaults({"L3_INSPECT_PLANNER": "kimi"})
    assert env["L3_INSPECT_REASONING_EFFORT"] == "high"
    assert env["L3_INSPECT_HARD_TIMEOUT_S"] == "240"


def test_cli_accepts_rollout_and_rejects_unsupported_backend_before_importing_simulator(
    monkeypatch,
):
    monkeypatch.setattr("robouse_rsi.config.benchmark_runtime.validate_runtime", lambda: None)
    from robouse_rsi.cli.commands.run import build_robodojo_parser
    from robouse_rsi.runtime.hosts.robodojo import run_from_options

    args = build_robodojo_parser().parse_args(
        [
            "--task",
            "align_blocks",
            "--seed",
            "0",
            "--layout",
            "0",
            "--data-root",
            "data",
            "--results-root",
            "runs",
            "--port",
            "19000",
            "--rollout",
            "motion_eef",
            "--runtime-backend",
            "steppable",
        ]
    )
    with pytest.raises(ValueError, match="runtime-backend eval"):
        run_from_options(args)


def test_eef_planner_uses_live_robot_and_isolates_mount_pose():
    from robouse_rsi.integrations.benchmarks.robodojo.motion.planner import _planner

    robot = SimpleNamespace(robot_name="x5", entity_origin_pose=[1, 2, 3])

    def plan(current, target, real_robot_pose):
        real_robot_pose[0] = 99
        return current, target

    manager = SimpleNamespace(
        get_robot_by_arm_name=lambda name: robot,
        get_joint=lambda robot, env_idx_list: {0: [0] * 6},
        planner={"x5": SimpleNamespace(plan_path=plan)},
    )
    result = _planner(SimpleNamespace(robot_manager=manager))(arm="left", target_pose=[1] * 7)
    assert result == ([0] * 6, [1] * 7)
    assert robot.entity_origin_pose == [1, 2, 3]
