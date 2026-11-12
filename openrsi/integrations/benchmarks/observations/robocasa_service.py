"""Native RoboCasa capabilities composed into a thread-bound runtime host.

The host owns episode state, observation caches, logging and budgets; this mixin
performs only native observations or action execution on that host's environment.
"""

from __future__ import annotations

from collections.abc import Sequence
from typing import Any

import numpy as np

from openrsi.config.control.robocasa import (
    ANCHOR_TOL_M,
    MAIN_CAMERA,
    MAX_RESETS,
    MAX_STEP_M,
    RECALL_MAX_M,
)
from openrsi.integrations.benchmarks.observations import targets as snapshot_bridge
from openrsi.integrations.benchmarks.observations.robocasa import _camera_names


class RoboCasaObservationMixin:
    def _obs_value(self, key: str) -> Any:
        if self._raw_obs is None:
            raise RuntimeError("no observation yet: call restore_snapshot first")
        if key not in self._raw_obs:
            raise KeyError(f"RoboCasa observation is missing {key!r}")
        return self._raw_obs[key]

    def _wrist_contact_force(self) -> float:
        """Magnitude of external contact force on the gripper body (on the order of newtons).

        This is **proprioception**, not privileged information: a real wrist F/T sensor provides exactly this quantity.
        It replaces the old "all rigid-body pose difference" -- that read sim.data.body_xpos,
        which no real sensor can provide, so reporting it to the model leaked internal simulator state.
        Touching, knocking over and squeezing all leave a spike here, enough to serve as an "I just hit something" signal.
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
        """Poses of all rigid bodies with a free joint.

        **For post-hoc harness analysis only; never return this to the model.** No real sensor
        provides the poses of all objects in the scene; sending them to the judge as an action return value would let it decide from
        internal simulator state and invalidate the experimental conclusions. Rounds three and four before 2026-09-14
        did exactly this (the collateral field); it has been removed.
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
            from openrsi.integrations.benchmarks.observations.robocasa import (
                _grasped_object_names as _gon,
            )

            env = self._require_env()
            ids = getattr(env, "obj_body_id", {}) or {}
            return {int(ids[n]) for n in set(_gon(env)) if n in ids}
        except Exception:
            return set()

    def _proprio_state(self) -> dict[str, Any]:
        """Proprioception, and nothing else. Shared by both read paths."""
        from openrsi.integrations.benchmarks.observations.robocasa import _gripper_aperture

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
        """Proprio state ONLY. Takes no arguments; ALWAYS masks.

        The ``mask_oracle`` parameter is gone, on purpose. A default-on switch is
        still a switch: it survives in the RPC surface, in the CLI ``--help``, and
        in anyone's muscle memory, and one forgotten flag silently converts an
        exploration run into a privileged run whose findings do not transfer to a
        VLM (which has no object_xyz, no contact query, no success flag). There is
        now no argument that can turn masking off -- the privileged read is a
        DIFFERENT method, ``harness_read_state_privileged``, and ``cli/rex.py``
        does not expose it at any flag.
        """
        return {"state": self._proprio_state()}

    def harness_read_state_privileged(self) -> dict[str, Any]:
        """HARNESS ONLY: proprio state PLUS the oracle block.

        Never routed through ``cli/rex.py``. This is the scoring read the paired
        trial needs (did the intervention move the object? was it grasped?), and
        it is logged like every other call so a privileged read always leaves a
        trace in the audit trail.
        """
        from openrsi.integrations.benchmarks.observations.robocasa import _grasped_object_names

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
        """Metric depth for one camera, TOP-DOWN (row 0 = image top).

        Copied from ``vendor/rpent/robocasa/env_server.py::render_camera``,
        including the sanitization, which is not optional:

            Sanitize the raw OpenGL normalized depth into [0,1]: replace NaN/inf
            (degenerate camera pose) then clip numerical overshoot. Otherwise an
            assertion inside get_real_depth_map crashes the whole env server
            process.

        The sim's OpenGL depth buffer is bottom-up; it is flipped here so it is
        pixel-aligned with the RGB we hand out (which this repo also flips, via
        ``flip_images``) and with robosuite's top-down camera transform matrix.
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
        four helpers exist in robosuite 1.5.1 (verified on the simulation host).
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
        """T_p2w: the inverse of robosuite's world->pixel transform.

        ``vendor/rpent/robocasa/env_server.py::get_camera_transform`` does exactly
        this (``np.linalg.inv(get_camera_transform_matrix(...))``); the transform
        is TOP-DOWN, which is why the depth map above is flipped to match.
        """
        import robosuite.utils.camera_utils as CU

        env = self._require_env()
        name = _camera_names()[camera_key]
        T = CU.get_camera_transform_matrix(env.sim, name, size, size)
        return np.asarray(np.linalg.inv(T), dtype=np.float64)

    def harness_oracle_grasp(self) -> dict[str, Any]:
        """HARNESS ONLY: the privileged grasp/success predicate.

        This WAS a model tool (``rex.py grasped`` -> ``read_grasp``). It is not
        one any more, and this is the single most important removal in the
        contract freeze.

        WHY: it bottoms out in ``env._check_grasp``, a MuJoCo contact query
        between the gripper geoms and the target body. The upstream docstring for
        the collector that computes it says these are "privileged labels for
        storage only; these never enter inference" -- so routing it to the model
        was using, at decision time, a signal the project itself declares
        off-limits at decision time. Concretely it broke two things:
          * it is a perfect, noiseless success oracle. An explorer could close
            the gripper, ask "did I get it?", and branch on the answer. A robot
            gets no such answer; a VLM gets no such answer. Any recipe learned
            against it is unrunnable at deployment.
          * it made the whole lift-and-check behaviour unnecessary, so the
            explorer never had to learn it -- and "fingers closed" vs "object
            actually lifted" is precisely the distinction a deployed policy has
            to make from proprioception plus images.

        The model must now judge a grasp the way a robot does: gripper width
        (proprioception, from ``read_state``) plus ``render`` before and after a
        ``lift``. The predicate stays here because the HARNESS still needs it --
        it is the scoring instrument for the paired trial, and scoring is
        allowed to be privileged as long as the policy never sees it.
        """
        env = self._require_env()
        from openrsi.integrations.benchmarks.observations.robocasa import _grasped_object_names

        return {
            "is_grasped": bool("obj" in set(_grasped_object_names(env))),
            "task_success": bool(env._check_success()),
        }

    def render(self) -> dict[str, Any]:
        """All three cameras' RGB at the FIXED render size + depth + params.

        RGB comes from ``openrsi.orchestration.recovery.execution.diagnostic.render_camera_512``
        (imported, not copied): an independent high-res offscreen render, decoupled
        from the env's configured 224x224 observation cameras -- ``env.sim.render``
        accepts any width/height regardless of how the observation cameras were set
        up at env creation.

        ``size`` is no longer a parameter (it is ``--render-size``, a launch-time
        property of the service, default 512): a camera has the resolution it has,
        and letting the model re-render the same instant at several resolutions is
        a free extra look that no robot gets. ``depth`` and ``main_camera`` went
        with it -- depth is always returned because ``unproject`` needs the same
        map, and there is only one depth camera.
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
        """Pixels -> world xyz, vectorized.

        Ported from ``vendor/rpent/robocasa/env_client.py::world_map``'s dense form
        (``world = T_p2w @ [col*z, row*z, z, 1]``, verified upstream to land within
        ~2cm of a ground-truth object), but computed only at the requested pixels
        instead of over the whole HxW grid -- an explorer asks about a handful of
        points, and a full 512x512 world map is 6MB of float64 per call.

        Rows/cols are TOP-DOWN image coordinates (row 0 = top), matching the RGB
        this service returns.

        HARNESS-ONLY, and not because it is privileged -- it is not. A model that
        can unproject a whole grid in one call is doing dense reconstruction, not
        the point-and-ask a VLM does; ``rex.py`` exposes only single-pixel
        ``unproject`` so that exploration costs a look per point.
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
        """Single pixel -> world xyz. Uses the fixed render size.

        RPent's single-pixel path (``env_client.world_xyz_at``) builds the entire
        HxWx3 world map and indexes one element out of it; this is the same maths
        applied to one pixel.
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
