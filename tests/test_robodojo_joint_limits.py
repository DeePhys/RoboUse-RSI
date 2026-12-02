"""RoboDojo IK bridge uses actual articulation limits, without a fictitious API."""

from types import SimpleNamespace

import numpy as np
import pytest

from robouse_rsi.integrations.benchmarks.control.robodojo import read_joint_limits


def test_bounds_follow_arm_joint_order_and_environment_indices():
    robot = SimpleNamespace(arm_joint_indices=[2, 0])
    limits = np.array([[[-1, 1], [-2, 2], [-3, 3]], [[-4, 4], [-5, 5], [-6, 6]]], dtype=float)
    manager = SimpleNamespace(
        num_envs=2,
        robot_list=[robot],
        robot_key=[SimpleNamespace(data=SimpleNamespace(joint_pos_limits=limits))],
    )
    result = read_joint_limits(manager, robot, [1])
    assert result[0] is None
    np.testing.assert_array_equal(result[1], [[-6, 6], [-4, 4]])
    result[1][0, 0] = 100
    assert limits[1, 2, 0] == -6


@pytest.mark.parametrize(
    "limits", [None, np.zeros((2, 2)), np.array([[[1, -1]]]), np.array([[[0, np.nan]]])]
)
def test_unavailable_or_invalid_limits_fail_before_action_dispatch(limits):
    robot = SimpleNamespace(arm_joint_indices=[0])
    manager = SimpleNamespace(
        num_envs=1,
        robot_list=[robot],
        robot_key=[SimpleNamespace(data=SimpleNamespace(joint_pos_limits=limits))],
    )
    with pytest.raises(ValueError):
        read_joint_limits(manager, robot)
