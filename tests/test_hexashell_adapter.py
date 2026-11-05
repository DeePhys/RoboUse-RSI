"""Contract tests for the reconstructed executor, independent of Isaac Sim."""

import importlib.util
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace

from openrsi.config.task_packs import pack_root

ROOT = Path(__file__).resolve().parents[1]

HEXASHELL = pack_root()
AVAILABLE = (HEXASHELL / "interface/INTERFACE.md").is_file() and all(
    importlib.util.find_spec(name) is not None for name in ("numpy", "transforms3d", "cv2", "PIL")
)
if AVAILABLE:
    from openrsi.config.shell_profiles import activate

    activate(HEXASHELL)
    import numpy as np

    from openrsi.components.tools.shell_registry import Registry
    from openrsi.integrations.benchmarks.control.shell_episode import (
        EpisodeAPI,
        renderer_intrinsics,
    )


@unittest.skipUnless(AVAILABLE, "Optional shell tool dependencies required")
class ExecutorContractTests(unittest.TestCase):
    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.positions = {"left": np.zeros(6), "right": np.zeros(6)}
        self.actions = []
        self.robots = [
            SimpleNamespace(arm_name=f"{tag}_arm", gripper_name=f"{tag}_gripper", tag=tag)
            for tag in ("left", "right")
        ]
        manager = SimpleNamespace(
            robot_list=self.robots,
            get_joint=lambda robot: {0: self.positions[robot.tag].copy()},
            get_real_endpose=lambda robot: {0: [0, 0, 1, 1, 0, 0, 0]},
            process_name=lambda value: value + "_joint_state",
        )
        self.env = SimpleNamespace(
            robot_manager=manager, take_action_cnt=[0], step_lim=5, success=[True], end_flag=[False]
        )

        def ended():
            if self.env.take_action_cnt[0] >= self.env.step_lim or not self.env.success[0]:
                self.env.end_flag[0] = True
                self.env.success[0] = False
            return self.env.end_flag[0]

        self.env.is_episode_end = ended

        def action(value):
            self.actions.append(value)
            for tag in self.positions:
                self.positions[tag] = np.array(value[f"{tag}_arm_joint_state"])
            self.env.take_action_cnt[0] += 1

        self.env.take_action = action
        self.api = EpisodeAPI(self.env, self.directory.name)

    def tearDown(self):
        self.api.close()
        self.directory.cleanup()

    def test_joint_dispatch_locks_arms_and_keeps_grippers(self):
        self.api.arm("left").gripper_target = 0
        self.assertTrue(
            self.api.run({"left": np.array([[0.1] * 6, [0.2] * 6]), "right": np.array([[0.3] * 6])})
        )
        self.assertEqual(len(self.actions), 2)
        self.assertEqual(self.actions[1]["right_arm_joint_state"], [0.3] * 6)
        self.assertEqual(self.actions[1]["left_gripper_joint_state"], [0.0])

    def test_native_step_limit_interrupts_long_sequence(self):
        self.assertFalse(self.api.run({"left": np.zeros((20, 6))}))
        self.assertEqual(len(self.actions), 5)
        self.assertEqual(self.api.sim_time_left(), 0)
        self.assertFalse(self.env.success[0])
        # Read without closing the API: an auto-terminated trajectory must not
        # leave its final dispatched actions in a userspace buffer.
        self.assertEqual(self.env.take_action_cnt[0], 5)
        self.assertFalse((Path(self.directory.name) / "actions.jsonl").exists())

    def test_chain_estimate_is_read_only_and_includes_full_budget(self):
        from unittest.mock import patch

        from openrsi.components.actions.shell_motion import motion
        from openrsi.integrations.benchmarks.control.shell_episode import (
            GRIPPER_STEPS,
            SETTLE_MAX_STEPS,
        )

        arm = self.api.arm("left")
        with patch.object(self.api, "_plan", return_value=np.zeros((3, 6))):
            result = self.api.estimate_tcp_chain(
                arm, [("approach", np.eye(4)), ("lift", np.eye(4))]
            )
        self.assertTrue(result["estimate_ok"])
        self.assertEqual(result["motion_action_steps"], 2 * (3 + SETTLE_MAX_STEPS))
        self.assertEqual(result["gripper_action_steps"], 2 * GRIPPER_STEPS)
        self.assertEqual(
            result["total_action_steps"],
            result["transfer_action_steps"] + result["home_action_steps"],
        )
        with patch.object(self.api, "_plan", side_effect=motion.PlanFailure("ik_unreachable")):
            failed = self.api.estimate_tcp_chain(arm, [("approach", np.eye(4))])
        self.assertFalse(failed["estimate_ok"])
        self.assertEqual(failed["failed_stage"], "approach")
        self.assertEqual(failed["reason"], "ik_unreachable")
        self.assertEqual(self.actions, [])
        self.assertEqual(self.env.take_action_cnt[0], 0)

    def test_executed_prefix_uses_shared_robot_recording(self):
        from openrsi.analysis.experiments import events
        from openrsi.runtime.recording import ExperimentRecorder

        self.env.control_freq = 25
        self.env.get_obs = lambda: {
            "instruction": "contract test",
            "state": {f"{arm}_arm_joint_state": q.copy() for arm, q in self.positions.items()},
            "vision": {
                camera: {"color": np.zeros((8, 8, 3), dtype=np.uint8)}
                for camera in ("cam_head", "cam_left_wrist", "cam_right_wrist")
            },
        }
        run = ExperimentRecorder(
            Path(self.directory.name) / "canonical", {"recording": {"primary": "logs"}}
        )
        episode = run.episode()
        with episode.scope():
            self.assertFalse(self.api.run({"left": np.zeros((20, 6))}))
            self.assertFalse(self.api.run({"left": np.zeros((1, 6))}))
        episode.finish("completed", verdict={"success": False})
        run.finish("completed")
        run.close()
        rows = [
            row["data"]
            for row in events(run.root, resolve=True)
            if row["event"] == "robot.transition"
        ]
        self.assertEqual(len(rows), 5)
        self.assertEqual([row["next_observation"]["step"] for row in rows], [1, 2, 3, 4, 5])
        self.assertEqual(
            set(rows[0]["observation"]["images"]), {"overview", "left_hand", "right_hand"}
        )
        self.assertTrue(all(row["fps"] == 25 for row in rows))
        self.assertTrue(all(row["action_schema"]["action_type"] == "joint" for row in rows))

    def test_tcp_offset_is_in_tool_frame(self):
        self.assertTrue(np.allclose(self.api.arm("left").tcp()[:3, 3], [0.145, 0, 1]))
        self.assertTrue(
            np.allclose(
                self.api.arm("left").tcp() @ self.api.arm("left").tcp_to_ee,
                self.api.arm("left").ee(),
            )
        )

    def test_intrinsics_project_independently_rendered_markers(self):
        camera = SimpleNamespace(
            get_resolution=lambda: (640, 480),
            get_focal_length=lambda: 10.0,
            get_horizontal_aperture=lambda: 22.212,
        )
        K = renderer_intrinsics(camera)
        # RGB centroid measurements from the independent, unscored renderer
        # probe (2026-10-23 r4), not predictions copied from the implementation.
        points = np.array([[0.0, -0.2, 1.0], [0.2, 0.2, 1.0], [-0.2, 0.15, 1.0]])
        observed = np.array(
            [[319.5777778, 181.8444444], [377.0222222, 297.1333333], [261.7954545, 282.8863636]]
        )
        projected = points @ K.T
        self.assertLess(float(np.linalg.norm(projected[:, :2] - observed, axis=1).max()), 1.0)

    def test_done_stops_harness_without_manufacturing_native_success(self):
        self.api.stop("done")
        self.assertTrue(self.api.over)
        self.assertEqual(self.api.step, 0)
        self.assertTrue(self.env.success[0])

    def test_invalid_argument_consumes_no_budget(self):
        registry = Registry(HEXASHELL)
        for argv in (
            ["robo", "gripper", "left", "nan"],
            ["robo", "wait", "-1"],
            ["robo", "move", "left", "--dx", "nan"],
            ["robo", "unknown"],
        ):
            _, code = registry.execute(self.api, argv)
            self.assertEqual(code, 1)
            self.assertEqual(self.api.commands_used, 0)
            self.assertEqual(self.api.step, 0)

    def test_registry_loads_exact_enabled_commands(self):
        registry = Registry(HEXASHELL)
        self.assertEqual(
            set(registry.commands),
            {
                "surface_transfer",
                "edge_transfer",
                "crease_transfer",
                "cloth_landmarks",
                "table_xy",
                "table_plane",
                "surface_outline",
                "view_reacquire",
            },
        )
        self.assertNotIn("tool.py", registry.manual)

    def test_read_only_command_does_not_spend_budget(self):
        result, code = Registry(HEXASHELL).execute(self.api, ["robo", "obs"])
        self.assertEqual(code, 0)
        self.assertEqual(result["action_steps"], 0)
        self.assertEqual(result["budget_left"], 60)

    def test_last_budgeted_command_executes_then_stops(self):
        self.api.commands_used = 59
        result, _ = Registry(HEXASHELL).execute(self.api, ["robo", "wait", ".04"])
        self.assertEqual(result["action_steps"], 1)
        self.assertEqual(result["budget_left"], 0)
        self.assertTrue(result["episode_over"])
        self.assertTrue(self.env.success[0])


if __name__ == "__main__":
    unittest.main()
