"""Live embodiment regressions migrated from RoboProbe."""

from types import SimpleNamespace

import numpy as np
import pytest

from robouse_rsi.integrations.benchmarks.robodojo.motion.adapter import _action_spec


class _Tensor:
    def __init__(self, array):
        self.array = np.asarray(array)

    def __getitem__(self, item):
        normalized = tuple(
            np.asarray(index) if isinstance(index, list) else index
            for index in (item if isinstance(item, tuple) else (item,))
        )
        return _Tensor(self.array[normalized])

    def detach(self):
        return self

    def cpu(self):
        return self

    def numpy(self):
        return self.array


def test_action_spec_comes_from_the_live_articulation_and_observation_rate(monkeypatch):
    monkeypatch.setattr(
        "robouse_rsi.integrations.benchmarks.robodojo.motion.adapter._gripper_eps",
        lambda root: 0.1,
    )
    monkeypatch.setattr(
        "robouse_rsi.integrations.benchmarks.robodojo.motion.adapter._robodojo_root",
        lambda: SimpleNamespace(),
    )
    left = SimpleNamespace(
        type="target",
        arm_name="left_arm",
        arm_joint_indices=list(range(6)),
        arm_joints_name=[f"joint{i}" for i in range(1, 7)],
        entity_origin_pose=[-0.3, -0.45, 0.765, 0.7071068, 0.0, 0.0, 0.7071068],
    )
    right = SimpleNamespace(
        type="target",
        arm_name="right_arm",
        arm_joint_indices=list(range(6)),
        arm_joints_name=[f"joint{i}" for i in range(1, 7)],
        entity_origin_pose=[0.3, -0.45, 0.765, 0.7071068, 0.0, 0.0, 0.7071068],
    )
    limits = np.stack([np.array([-10.0, 10.0])] * 5 + [np.array([-3.14, 3.14])])
    velocities = np.array([5.0] * 6)
    manager = SimpleNamespace(
        robot_list=[left, right],
        robot_key=[
            SimpleNamespace(
                data=SimpleNamespace(
                    soft_joint_pos_limits=_Tensor([limits]),
                    joint_vel_limits=_Tensor([velocities]),
                )
            ),
            SimpleNamespace(
                data=SimpleNamespace(
                    soft_joint_pos_limits=_Tensor([limits]),
                    joint_vel_limits=_Tensor([velocities]),
                )
            ),
        ],
    )
    env = SimpleNamespace(
        robot_manager=manager,
        obs_manager=SimpleNamespace(collect_freq=25, collect_interval=10),
    )

    spec = _action_spec(env)

    assert spec.labels[0] == "left_joint1"
    assert spec.labels[-1] == "right_gripper"
    assert spec.control_hz == 25.0
    assert spec.low.tolist() == [-10.0] * 5 + [-3.14, 0.0] + [-10.0] * 5 + [-3.14, 0.0]
    assert spec.high.tolist() == [10.0] * 5 + [3.14, 1.0] + [10.0] * 5 + [3.14, 1.0]
    # The actuator ceiling here is 0.2 rad and a whole jaw range per step; what
    # gets declared is what one step demonstrably delivers, which is less.
    assert spec.max_step[0] == pytest.approx(0.05)
    assert spec.max_step[5] == pytest.approx(0.05)
    assert spec.max_step[6] == pytest.approx(0.25)
    assert spec.max_step[13] == pytest.approx(0.25)
    bullets = "\n".join(line for line in spec.docs.splitlines() if line.startswith("- "))
    assert "left_joint1 / right_joint1: base yaw" in bullets
    assert "left_joint6 / right_joint6: wrist roll" in bullets
    assert "0 is fully closed, 1 is fully open" in spec.docs
    assert "upper arm 0.264 m" in spec.docs
    assert "forearm 0.251 m" in spec.docs
    assert "link6 to fingertip 0.158 m" in spec.docs
    for label in spec.labels:
        assert bullets.count(label) == 1
    assert "[-10" not in spec.docs
    assert "[-3.14" not in spec.docs
    assert "left base origin in world: (-0.300, -0.450, 0.765) m" in spec.docs
    assert "base +x maps to world +y" in spec.docs


def test_joint_probe_measures_both_directions_and_returns_to_baseline():
    from robouse_rsi.integrations.benchmarks.robodojo.motion.probe import (
        probe_joint_directions,
    )

    class ProbeEnv:
        def __init__(self):
            self.left = np.zeros(6, dtype=np.float64)
            self.right = np.zeros(6, dtype=np.float64)
            self.left_gripper = 1.0
            self.right_gripper = 1.0
            self.actions = []

        def get_obs(self):
            return {
                "state": {
                    "left_arm_joint_state": self.left.copy(),
                    "left_ee_joint_state": np.asarray([self.left_gripper]),
                    "right_arm_joint_state": self.right.copy(),
                    "right_ee_joint_state": np.asarray([self.right_gripper]),
                    "left_ee_pose": np.asarray(
                        [self.left[0], self.left[1], self.left[2], 1.0, 0.0, 0.0, 0.0]
                    ),
                    "right_ee_pose": np.asarray(
                        [self.right[0], self.right[1], self.right[2], 1.0, 0.0, 0.0, 0.0]
                    ),
                }
            }

        def take_action(self, action):
            self.actions.append(action)
            self.left = np.asarray(action["left_arm_joint_state"], dtype=np.float64)
            self.right = np.asarray(action["right_arm_joint_state"], dtype=np.float64)
            self.left_gripper = float(action["left_ee_joint_state"][0])
            self.right_gripper = float(action["right_ee_joint_state"][0])

        def is_episode_end(self):
            return False

    env = ProbeEnv()
    report = probe_joint_directions(env, delta_rad=0.05)

    assert len(report["probes"]) == 24
    assert report["probes"][0]["dimension"] == "left_joint1"
    assert report["probes"][0]["delta_rad"] == pytest.approx(0.05)
    assert report["probes"][1]["delta_rad"] == pytest.approx(-0.05)
    assert report["probes"][-1]["dimension"] == "right_joint6"
    assert env.left.tolist() == pytest.approx([0.0] * 6)
    assert env.right.tolist() == pytest.approx([0.0] * 6)
    assert len(env.actions) == 48
