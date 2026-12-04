# Copyright 2026 The RPent Authors.
# SPDX-License-Identifier: Apache-2.0
# Adapted from Spotter by RoboUse-RSI contributors.

"""Read observations and execute actions on the RoboCasa host environment."""

from __future__ import annotations

from collections.abc import Sequence
from typing import Any

import numpy as np

from robouse_rsi.config.execution.control.robocasa import (
    ANCHOR_TOL_M,
    MAIN_CAMERA,
    MAX_RESETS,
    MAX_STEP_M,
    RECALL_MAX_M,
)
from robouse_rsi.integrations.benchmarks.observations import targets as snapshot_bridge
from robouse_rsi.integrations.benchmarks.observations.robocasa import (
    _camera_names,
    _grasped_object_names,
    _gripper_aperture,
)


class RoboCasaObservationMixin:
    def _obs_value(self, key: str) -> Any:
        if self._raw_obs is None:
            raise RuntimeError("no observation yet: call restore_snapshot first")
        if key not in self._raw_obs:
            raise KeyError(f"RoboCasa observation is missing {key!r}")
        return self._raw_obs[key]

    def _wrist_contact_force(self) -> float:
        """Return the magnitude of the external contact force on the gripper body for
        wrist-force feedback.
        """
        env = self._require_env()
        try:
            m, d = env.sim.model, env.sim.data
            total = 0.0
            for name in (
                "gripper0_right_right_finger",
                "gripper0_right_left_finger",
                "gripper0_right_eef",
                "robot0_right_hand",
            ):
                try:
                    bid = m.body_name2id(name)
                except Exception:
                    continue
                total = max(total, float(np.linalg.norm(np.asarray(d.cfrc_ext[bid])[3:6])))
            return round(total, 2)
        except Exception:
            return float("nan")

    def _free_body_poses(self) -> dict[int, tuple[np.ndarray, np.ndarray]]:
        """Capture free-body poses for post-hoc evaluator analysis. Keep this privileged state
        out of model-facing observations.
        """
        env = self._require_env()
        m, d = env.sim.model, env.sim.data
        out: dict[int, tuple[np.ndarray, np.ndarray]] = {}
        for b in range(int(m.nbody)):
            n = int(m.body_jntnum[b])
            if n == 1 and int(m.jnt_type[int(m.body_jntadr[b])]) == 0:  # mjJNT_FREE
                out[b] = (np.asarray(d.body_xpos[b]).copy(), np.asarray(d.body_xquat[b]).copy())
        return out

    @staticmethod
    def _tilt_deg(q0: np.ndarray, q1: np.ndarray) -> float:
        """Angle (degrees) between the body z axes of two orientations. Above 45 degrees it has basically fallen over."""

        def zax(q: np.ndarray) -> np.ndarray:
            w, x, y, z = (float(v) for v in q)
            return np.asarray([2 * (x * z + w * y), 2 * (y * z - w * x), 1 - 2 * (x * x + y * y)])

        c = float(np.clip(float(np.dot(zax(q0), zax(q1))), -1.0, 1.0))
        return float(np.degrees(np.arccos(c)))

    def _grasped_body_ids(self) -> set[int]:
        """Bodies currently held. Something held moving with the hand is intended, not a collision."""
        try:
            env = self._require_env()
            ids = getattr(env, "obj_body_id", {}) or {}
            return {int(ids[name]) for name in set(_grasped_object_names(env)) if name in ids}
        except Exception:
            return set()

    def _proprio_state(self) -> dict[str, Any]:
        """Proprioception, and nothing else. Shared by both read paths."""
        self._require_env()
        assert self._policy_obs is not None
        return {
            "eef_pos": [float(v) for v in np.asarray(self._obs_value("robot0_eef_pos"))],
            "eef_quat": [float(v) for v in np.asarray(self._obs_value("robot0_eef_quat"))],
            # Same scalar the collectors call "gripper aperture": the L2 norm of
            # the two finger qpos (benchmark/rollouts/run_remote_robocasa_collect.py).
            "gripper_width": float(_gripper_aperture(self._policy_obs)),
            "step_count": int(self._step_count),
            # The policy's own action history + the landing point of each grasp attempt. All proprioception:
            # the commands are the policy's, the width is the two finger qpos; no oracle.
            # During an intervention the model uses these two to locate "where the last empty grasp happened" instead of re-finding the object in the image.
            "grasp_attempts": list(self._grasp_events),
            "pre_grasp_pose": (dict(self._pre_grasp_pose) if self._pre_grasp_pose else None),
            "recent_chunks": list(self._act_log[-6:]),
            # Points the end effector has visited. When a move_to target is within 8 cm of any of them, the per-action translation limit
            # is lifted from 5 cm to 60 cm (retracing the path, not teleporting).
            "visited_points": list(self._waypoints[-40:]),
            "resets_left": int(MAX_RESETS - self._resets_used),
            # This episode's policy step clock. Chunks the model hands back to the policy are charged here; its own moves are not.
            # Without this number, it treats handing back as a free probe.
            **self._policy_clock(),
            "far_move_rule": (
                f"move-to may travel up to {RECALL_MAX_M} m in one call when its target is "
                f"within {ANCHOR_TOL_M} m of any visited_points / grasp_attempts position; "
                f"otherwise it is clipped to {MAX_STEP_M} m"
            ),
        }

    def read_state(self) -> dict[str, Any]:
        """Return model-visible proprioception without object or task-success labels.

        Privileged state is available through harness_read_state_privileged, which
        the model-facing tool interface does not expose.
        """
        return {"state": self._proprio_state()}

    def harness_read_state_privileged(self) -> dict[str, Any]:
        """Return proprioception with oracle outcomes to the harness for scoring paired
        trials.
        """
        env = self._require_env()
        state = self._proprio_state()
        grasped = _grasped_object_names(env)
        return {
            "state": state,
            "oracle": {
                "object_xyz": snapshot_bridge.target_object_xyz(env),
                "is_grasped": bool("obj" in grasped),
                "task_success": bool(env._check_success()),
            },
        }

    def _render_depth(self, camera_key: str, size: int) -> np.ndarray:
        """Render metric camera depth with row zero at the top and sanitize invalid samples
        before unprojection.
        """
        import robosuite.utils.camera_utils as CU

        env = self._require_env()
        name = _camera_names()[camera_key]
        _rgb, d = env.sim.render(width=size, height=size, camera_name=name, depth=True)
        d = np.nan_to_num(d, nan=1.0, posinf=1.0, neginf=0.0)
        d = np.clip(d, 0.0, 1.0)
        if d.ndim == 3:
            depth = CU.get_real_depth_map(env.sim, d)[..., 0]
        else:
            depth = CU.get_real_depth_map(env.sim, d[..., None])[..., 0]
        return np.asarray(depth, dtype=np.float64)[::-1]  # -> top-down

    def _camera_meta(self, camera_key: str, size: int) -> dict[str, Any]:
        """Intrinsic / extrinsic / near-far for one camera.

        Copied from ``vendor/rpent/robocasa/env_server.py::get_camera_meta``; all
        four helpers are available in robosuite 1.5.1.
        """
        import robosuite.utils.camera_utils as CU

        env = self._require_env()
        name = _camera_names()[camera_key]
        K = CU.get_camera_intrinsic_matrix(env.sim, name, size, size)
        ext = CU.get_camera_extrinsic_matrix(env.sim, name)  # cam -> world
        model = env.sim.model
        extent = model.stat.extent
        return {
            "camera_name": name,
            "height": int(size),
            "width": int(size),
            "intrinsic": np.asarray(K, dtype=np.float64).tolist(),
            "extrinsic_cam2world": np.asarray(ext, dtype=np.float64).tolist(),
            "depth_near": float(model.vis.map.znear * extent),
            "depth_far": float(model.vis.map.zfar * extent),
        }

    def _pixel_to_world_matrix(self, camera_key: str, size: int) -> np.ndarray:
        """Invert the camera's world-to-pixel transform for depth-weighted pixel coordinates."""
        import robosuite.utils.camera_utils as CU

        env = self._require_env()
        name = _camera_names()[camera_key]
        T = CU.get_camera_transform_matrix(env.sim, name, size, size)
        return np.asarray(np.linalg.inv(T), dtype=np.float64)

    def harness_oracle_grasp(self) -> dict[str, Any]:
        """Read simulator contact and task predicates for harness scoring. Model-visible
        feedback uses images and gripper state.
        """
        env = self._require_env()
        return {
            "is_grasped": bool("obj" in set(_grasped_object_names(env))),
            "task_success": bool(env._check_success()),
        }

    def render(self) -> dict[str, Any]:
        """Return RGB, metric depth and camera transforms at the fixed render size for all
        three cameras.
        """
        self._require_env()
        size = int(self._render_size)
        main_camera = MAIN_CAMERA
        frames = self._guard_frames(size, where="render")
        out: dict[str, Any] = {
            "size": size,
            "rgb": {key: np.ascontiguousarray(value) for key, value in frames.items()},
            "cameras": {key: self._camera_meta(key, size) for key in _camera_names()},
            "main_camera": main_camera,
        }
        out["depth"] = self._render_depth(main_camera, size)
        out["depth_camera"] = main_camera
        out["pixel_to_world"] = self._pixel_to_world_matrix(main_camera, size)
        return out

    def unproject_batch(
        self,
        rows: Sequence[int] | np.ndarray,
        cols: Sequence[int] | np.ndarray,
        camera: str = MAIN_CAMERA,
    ) -> dict[str, Any]:
        """Unproject a batch of row-column pixels with depth-weighted camera coordinates to
        world XYZ.
        """
        size = int(self._render_size)
        z_map = self._render_depth(camera, size)
        T_p2w = self._pixel_to_world_matrix(camera, size)
        r = np.asarray(rows, dtype=np.int64).reshape(-1)
        c = np.asarray(cols, dtype=np.int64).reshape(-1)
        if r.shape != c.shape:
            raise ValueError(f"rows/cols length mismatch: {r.shape} vs {c.shape}")
        if r.size == 0:
            raise ValueError("no pixels requested")
        if (r < 0).any() or (c < 0).any() or (r >= size).any() or (c >= size).any():
            raise ValueError(f"pixel out of range for a {size}x{size} render")
        z = z_map[r, c]
        homog = np.stack([c * z, r * z, z, np.ones_like(z)], axis=-1)  # (N,4)
        world = homog @ T_p2w.T
        return {
            "camera": camera,
            "size": size,
            "rows": r.tolist(),
            "cols": c.tolist(),
            "depth": [float(v) for v in z],
            "world_xyz": np.asarray(world[:, :3], dtype=np.float64),
        }

    def unproject(
        self,
        row: int,
        col: int,
        camera: str = MAIN_CAMERA,
    ) -> dict[str, Any]:
        """Unproject one pixel at the fixed render size without constructing a dense world
        map.
        """
        batch = self.unproject_batch([int(row)], [int(col)], camera=camera)
        world = np.asarray(batch["world_xyz"], dtype=np.float64)[0]
        return {
            "camera": batch["camera"],
            "size": batch["size"],
            "row": int(row),
            "col": int(col),
            "depth": float(batch["depth"][0]),
            "world_xyz": [float(v) for v in world],
        }
