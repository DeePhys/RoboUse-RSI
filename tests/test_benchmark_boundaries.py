import ast
import importlib
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock

import numpy as np
import pytest

from robouse_rsi.core.errors import PrimitiveExecutionError
from robouse_rsi.execution.recovery.robodojo import RoboDojoExecutionMixin
from robouse_rsi.execution.recovery.robotwin import RoboTwinExecutionMixin
from robouse_rsi.integrations.benchmarks.protocol import BenchmarkSession


def test_session_accepts_adapter_for_new_backend_without_name_branches():
    env = SimpleNamespace(close=Mock())
    observation = object()
    adapter = SimpleNamespace(
        reset=Mock(),
        observe=Mock(return_value=observation),
        execute=Mock(return_value="receipt"),
        episode_done=Mock(return_value=False),
        result=Mock(return_value="score"),
        action_schema=Mock(return_value={"type": "test"}),
    )
    session = BenchmarkSession("new-native-backend", env, adapter)
    assert session.reset(seed=7) is observation
    adapter.reset.assert_called_once_with(env, seed=7)
    assert session.execute("actions") == "receipt"
    adapter.execute.assert_called_once_with(env, "actions")
    assert session.result() == "score" and not session.is_done()
    session.close()
    session.close()
    env.close.assert_called_once()
    with pytest.raises(RuntimeError, match="closed"):
        session.observe()


def test_robotwin_reset_uses_native_setup_and_robodojo_reads_actual_clock():
    from robouse_rsi.integrations.benchmarks.codecs.robodojo import RoboDojoCodec
    from robouse_rsi.integrations.benchmarks.codecs.robotwin import RoboTwinCodec

    twin = SimpleNamespace(setup_demo=Mock(), get_obs=Mock(return_value={}), close=Mock())
    codec = RoboTwinCodec()
    codec.steps = 13
    session = BenchmarkSession("robotwin", twin, codec)
    assert session.reset(seed=5).step == 0
    twin.setup_demo.assert_called_once_with(seed=5)
    dojo = SimpleNamespace(
        reset=Mock(),
        get_obs=Mock(return_value={"astra_meta": {"step": 0}}),
        take_action_cnt=[12],
        close=Mock(),
    )
    assert BenchmarkSession("robodojo", dojo, RoboDojoCodec()).observe().step == 12
    dojo.get_obs.return_value = None
    with pytest.raises(RuntimeError, match="Reset"):
        BenchmarkSession("robodojo", dojo, RoboDojoCodec()).observe()


def test_robocasa_serve_entry_routes_to_runtime_without_starting_a_simulator(tmp_path, monkeypatch):
    from robouse_rsi.cli.commands.serve import robocasa as main
    from robouse_rsi.evaluation.recovery import failure
    from robouse_rsi.runtime.hosts import robocasa

    launch = Mock(return_value=23)
    monkeypatch.setattr(robocasa, "run_from_options", launch)
    assert main(["--output-dir", str(tmp_path)]) == 23
    assert launch.call_args.args[0].output_dir == tmp_path
    assert callable(failure.build_fresh_env)
    # Calls the previously broken lazy import before any environment construction.
    host = object.__new__(robocasa.RecoveryEnvService)
    host._env = object()
    with pytest.raises(RuntimeError, match="already holds an env"):
        host.make_failure(task="PnPCounterToCab", seed=1, episode_index=0)


@pytest.mark.parametrize(
    "cls,module",
    [
        (RoboDojoExecutionMixin, "robouse_rsi.execution.recovery.robodojo"),
        (RoboTwinExecutionMixin, "robouse_rsi.execution.recovery.robotwin"),
    ],
)
@pytest.mark.parametrize("charge", [False, True])
def test_legacy_step_accounting_and_exception_cleanup(cls, module, charge, monkeypatch):
    monkeypatch.setattr(importlib.import_module(module), "INTERVENE_CHARGES_STEP_LIM", charge)
    is_dojo = cls is RoboDojoExecutionMixin
    env = SimpleNamespace(take_action_cnt=[3] if is_dojo else 3, step_lim=10)
    host = cls()
    host._init_intervention_state()
    host._require_env = lambda: env

    def take_action(*args, **kwargs):
        if is_dojo:
            env.take_action_cnt[0] += 1
        else:
            env.take_action_cnt += 1
        raise RuntimeError("native controller failed")

    env.take_action = take_action
    with pytest.raises(RuntimeError, match="native controller failed"):
        host._sim_action({} if is_dojo else [0] * 14)
    assert env.step_lim == 10
    steps = env.take_action_cnt[0] if is_dojo else env.take_action_cnt
    assert steps == (4 if charge else 3)


@pytest.mark.parametrize("cls", [RoboDojoExecutionMixin, RoboTwinExecutionMixin])
def test_policy_handback_spends_only_available_budget(cls):
    host = cls()
    host._init_intervention_state()
    host._round_budget, host._round_used = 3, 2
    host.harness_advance = Mock(return_value={"committed_timestep": 10, "done": False})
    entry = {}
    _, reason = host._plan_policy_step({"chunks": 10}, entry)
    assert reason is None and entry["chunks"] == 1
    host.harness_advance.assert_called_once_with(num_chunks=1)
    assert host._round_used == 3 and host._round_policy_chunks == 1
    _, reason = host._plan_policy_step({"chunks": 1}, {})
    assert reason == "budget" and host.harness_advance.call_count == 1
    with pytest.raises(PrimitiveExecutionError, match="budget"):
        host._spend_action("nudge")


@pytest.mark.parametrize("host_type", [RoboDojoExecutionMixin, RoboTwinExecutionMixin])
def test_only_window_owner_can_close_budget_and_unlock_judge(host_type):
    host = host_type()
    host._init_intervention_state()
    host._step_count = 0
    host._capture_snapshot = Mock(return_value={})
    host._capture_takeover_pose = Mock(return_value={})
    host.harness_open_action_budget(1, control_token="window")
    host.harness_judge_lock(control_token="judge")

    with pytest.raises(PermissionError):
        host.harness_close_action_budget("judge")
    host._spend_action("nudge")
    assert host.harness_close_action_budget("window")["actions_used"] == 1
    with pytest.raises(PrimitiveExecutionError, match="budget"):
        host._spend_action("nudge")

    with pytest.raises(PermissionError):
        host.harness_judge_unlock("window")
    assert host._judge_locked
    assert host.harness_judge_unlock("judge") == {"ok": True, "judge_locked": False}


def test_robotwin_recovery_rules_keep_rewrite_evidence_and_input_immutable():
    from robouse_rsi.config.orchestration.intervention import PlanRules

    host = RoboTwinExecutionMixin()
    host._init_intervention_state()
    host._round_budget = 8
    host.plan_rules = PlanRules.profile("automatic_recovery")
    host._active_arm = lambda: "right"
    host._grip_norm = lambda side: 0.1
    original = [{"op": "gripper", "state": "close", "arm": "right"}]
    revised, notes = host._plan_fix(original)
    assert [step["op"] for step in revised] == ["gripper", "gripper", "lift"]
    assert revised[0]["state"] == "open" and notes
    assert original == [{"op": "gripper", "state": "close", "arm": "right"}]
    assert host._plan_gate(revised) is None
    plan = [{"op": "nudge", "dxyz": [0, 0, 0.02]}]
    host._failed_plan_sigs = [(1, host._plan_sig(plan))]
    revised, notes = host._plan_fix(plan)
    assert revised[0]["dxyz"][2] == pytest.approx(0.03)
    assert plan[0]["dxyz"][2] == 0.02 and notes


def test_runtime_plan_stops_at_failed_primitive_without_policy_handback():
    host = RoboDojoExecutionMixin()
    host._init_intervention_state()
    host._round_budget = 8
    host._require_env = lambda: SimpleNamespace(end_flag=[False])
    host._side = lambda side: side or "right"
    host._ee_pose = lambda *args: np.array([0, 0, 0, 1, 0, 0, 0])
    host._proprio_state = lambda: {}
    host.render = lambda: {"rgb": {}}
    host.nudge = Mock(return_value={"ok": False})
    host.harness_advance = Mock()
    plan = [{"op": "nudge", "dxyz": [0, 0, 0.02]}, {"op": "policy", "chunks": 1}]
    result = host.execute_plan(plan)
    assert result["stop_reason"] == "servo_missed"
    assert len(result["executed"]) == 1 and result["remaining"] == plan[1:]
    host.harness_advance.assert_not_called()


def test_native_snapshot_restores_physics_and_runtime_restores_policy_history():
    from robouse_rsi.integrations.benchmarks.state.robotwin import RoboTwinStateMixin

    physics = SimpleNamespace(pack=lambda: b"state", unpack=Mock())
    env = SimpleNamespace(
        scene=SimpleNamespace(physx_system=physics),
        robot=SimpleNamespace(grip=0.4),
        step_lim=10,
        take_action_cnt=3,
        eval_success=False,
        _update_render=Mock(),
    )
    host = RoboTwinExecutionMixin()
    host._init_intervention_state()
    host._require_env = lambda: env
    host._capture_entities = lambda: {}
    host._restore_entities = Mock()
    host._step_count, host._episode = 3, {"committed_timestep": 3, "next_query_index": 1}
    host._reset_policy_after_rewind = Mock()
    snapshot = host._capture_snapshot("window")
    host._step_count = 8
    host._episode["committed_timestep"] = 8
    env.take_action_cnt, env.robot.grip = 8, 0.9
    # The native layer restores only physical/evaluator state, not execution bookkeeping or models.
    RoboTwinStateMixin._apply_snapshot(host, snapshot)
    assert env.take_action_cnt == 3 and env.robot.grip == 0.4
    assert host._step_count == 8
    host._reset_policy_after_rewind.assert_not_called()
    host._apply_snapshot(snapshot)
    assert host._step_count == 3 and host._episode["committed_timestep"] == 3
    host._reset_policy_after_rewind.assert_called_once()


def test_supervised_bridge_uses_native_images_and_real_step_budget():
    from robouse_rsi.execution.recovery.robodojo_supervision import (
        RoboDojoSupervision,
    )

    rgb = np.zeros((8, 8, 3), dtype=np.uint8)
    env = SimpleNamespace(take_action_cnt=[2], is_episode_end=lambda: False)
    env.get_obs = lambda: {
        "state": {"left_ee_pose": [0, 0, 0, 1, 0, 0, 0]},
        "vision": {
            name: {"color": rgb} for name in ("cam_head", "cam_left_wrist", "cam_right_wrist")
        },
    }
    env.take_action = lambda action: env.take_action_cnt.__setitem__(0, env.take_action_cnt[0] + 1)
    bridge = RoboDojoSupervision(env)
    assert bridge.observe().images["cam_head"].shape == (8, 8, 3)
    bridge.begin_repair(step_budget=1)
    bridge._sim_action({})
    assert env.take_action_cnt[0] == 3
    with pytest.raises(PrimitiveExecutionError, match="budget"):
        bridge._sim_action({})
    assert env.take_action_cnt[0] == 3


def test_policy_request_adapter_preserves_camera_order_and_array_contract():
    from robouse_rsi.integrations.models.robotwin_observation import build_policy_request
    from robouse_rsi.utils.image.arrays import ensure_chw_uint8

    raw = {
        "observation": {
            name: {"rgb": np.full((8, 8, 3), i)}
            for i, name in enumerate(("head_camera", "right_camera", "left_camera"))
        },
        "joint_action": {"vector": list(range(14))},
    }
    payload = build_policy_request(raw, "pick up", reset=True)
    assert [int(x[0, 0, 0]) for x in payload["input_rgb_arr"]] == [0, 1, 2]
    assert payload["input_state"].dtype == np.float32 and payload["reset"] is True
    assert payload["instruction"] == "pick up"
    converted = ensure_chw_uint8(np.ones((8, 8, 3), dtype=float))
    assert converted.shape == (3, 8, 8) and converted.dtype == np.uint8
    assert converted.min() == 255


def test_benchmark_has_no_plan_orchestration_entrypoints():
    root = Path(__file__).parents[1] / "robouse_rsi/integrations/benchmarks"
    forbidden = {
        "execute_plan",
        "_plan_fix",
        "_plan_gate",
        "_plan_policy_step",
        "harness_open_action_budget",
        "reset_window",
        "_intervention_rpc",
    }
    for path in root.rglob("*.py"):
        names = {
            node.name
            for node in ast.walk(ast.parse(path.read_text()))
            if isinstance(node, ast.FunctionDef)
        }
        assert not names & forbidden, path
