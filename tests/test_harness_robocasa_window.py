from types import SimpleNamespace
from unittest.mock import Mock

import numpy as np
import pytest

from robouse_rsi.methods.harness_vla.robocasa.controller import build_runner
from robouse_rsi.methods.harness_vla.robocasa.motion import Motion
from robouse_rsi.methods.harness_vla.robocasa.simulation import RolloutTerminal
from robouse_rsi.methods.harness_vla.robocasa.tools_native import KitchenTools


@pytest.mark.parametrize("limit", [None, 15])
@pytest.mark.parametrize(
    "options,chunks,window",
    [
        ({}, 40, 8),
        ({"policy_max_chunks": 10, "policy_window": 32}, 10, 32),
        ({"policy_max_chunks": 2}, 2, 8),
        ({"policy_window": 32}, 1, 32),
    ],
)
def test_delegate_reports_and_executes_the_window_shown_to_the_planner(
    tmp_path, options, chunks, window, limit
):
    for filename in (
        "global/GLOBAL_MEMORY.md",
        "task-specific/test_s0.json",
        "task-specific/test_s0_recipe.jsonl",
    ):
        path = tmp_path / filename
        path.parent.mkdir(exist_ok=True)
        path.touch()

    world = SimpleNamespace(
        sim=SimpleNamespace(
            task_name="test",
            split="pretrain",
            seed=0,
            grasp_contact=lambda: (False, None),
            check_success=lambda: False,
        ),
        action_limit=limit,
        steps=0,
        terminal=False,
        success=False,
        language="test",
        raw={"robot0_base_pos": np.zeros(3)},
        eef_pos=np.zeros(3),
        gripper_qpos=[0.0],
        policy_obs=lambda: {},
        policy_action=lambda action, clip: action,
        observe=lambda: None,
    )
    world.motion = Motion(world)

    def step(action):
        world.steps += 1
        if world.steps == limit:
            world.terminal = True
            raise RolloutTerminal()

    world.step = step
    policy = Mock()
    policy.act.return_value = {"action.gripper_close": [0.0]}
    tools = KitchenTools(world, policy, "test", tmp_path, tmp_path, **options)
    runner = build_runner(None, tools, None)
    assert (
        f"delegation is {chunks}, with {window} control steps" in runner.agent.policy.instructions
    )

    receipt = tools.openwam_skill("test")
    expected_steps = chunks * window if limit is None else min(chunks * window, limit)
    assert receipt["effective_max_chunks"] == chunks
    assert receipt["effective_n_action_steps"] == window
    assert receipt["chunks"] == (expected_steps + window - 1) // window
    assert receipt["steps_applied"] == world.steps == policy.act.call_count == expected_steps
