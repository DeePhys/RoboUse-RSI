"""Native RoboDojo camera rendering, calibration and depth unprojection."""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

import numpy as np

from openrsi.core.errors import PrimitiveExecutionError
from openrsi.utils.geometry import (
    _quat_to_matrix,
)


def _frame_size() -> int:
    """Frame size used by the intervention view."""
    return 256


class RoboDojoObservationMixin:
    def render(self) -> dict[str, Any]:
        """All three camera views, in the shape ``cli/rex.py render`` expects.

        The CLI writes the PNGs itself (``rex.py:232-240`` iterates ``rgb`` and
        calls ``write_png``), so this returns pixels, not paths -- returning
        paths would leave the model with an empty frames directory and no error.
        No size parameter, for env_service.py's reason: a camera has the
        resolution it has, and re-rendering one instant at several resolutions
        is a free extra look no robot gets.
        """
        obs = self._observation()
        shot = self._frames_from_obs(obs)
        return {
            "size": _frame_size(),
            "rgb": {alias: image.tolist() for alias, image in shot.items()},
            "cameras": {alias: self._camera_meta(alias) for alias in shot},
            "main_camera": "primary",
            "depth": None,
        }

    def _camera_meta(self, alias: str) -> dict[str, Any]:
        """Intrinsics and world pose of one camera, or why they are missing."""
        CAMERA_ALIASES = {
            "cam_head": "primary",
            "cam_left_wrist": "secondary",
            "cam_right_wrist": "wrist",
        }

        cam_key = {v: k for k, v in CAMERA_ALIASES.items()}.get(alias, alias)
        try:
            cam = self._camera_object(cam_key)
            intr = np.asarray(cam.data.intrinsic_matrices[0].detach().cpu(), dtype=np.float64)
            return {
                "intrinsics": [[round(float(v), 4) for v in row] for row in intr],
                "pos_w": [round(float(v), 4) for v in np.asarray(cam.data.pos_w[0].detach().cpu())],
                "quat_w_ros": [
                    round(float(v), 5) for v in np.asarray(cam.data.quat_w_ros[0].detach().cpu())
                ],
                "size": _frame_size(),
            }
        except Exception as exc:
            return {"error": f"{type(exc).__name__}: {exc}"}

    def unproject(self, row: int, col: int, camera: str = "primary") -> dict[str, Any]:
        """Pixel -> world point, using the camera's depth buffer.

        Needs depth in the observation: ObsManager only publishes it when the
        vision config asks for it (``env/observation_manager/obs_manager.py:50-51,141-148``),
        and it publishes ``approximate_depth`` (uint16 millimetres) by default
        with float metres only under ``depth: true``.  Refuse loudly rather
        than guess -- a silently wrong 3D target sends the arm into the table.
        """
        self._require_env()
        CAMERA_ALIASES = {
            "cam_head": "primary",
            "cam_left_wrist": "secondary",
            "cam_right_wrist": "wrist",
        }

        alias_to_key = {v: k for k, v in CAMERA_ALIASES.items()}
        cam_key = alias_to_key.get(str(camera), str(camera))
        obs = self._observation()
        data = (obs.get("vision") or {}).get(cam_key)
        if not isinstance(data, Mapping):
            raise PrimitiveExecutionError(f"camera {camera!r} is not in this observation")
        if "depth" in data:
            depth = np.asarray(data["depth"], dtype=np.float64)
        elif "approximate_depth" in data:
            depth = np.asarray(data["approximate_depth"], dtype=np.float64) / 1000.0
        else:
            raise PrimitiveExecutionError(
                "this env publishes no depth; set `depth: true` (or leave "
                "`approximate_depth` on) in the vision config before using unproject"
            )
        v, u = int(row), int(col)  # rex speaks (row, col); the pinhole maths speaks (u=col, v=row)
        h, w = depth.shape[:2]
        if not (0 <= u < w and 0 <= v < h):
            raise PrimitiveExecutionError(f"pixel ({u},{v}) is outside the {w}x{h} image")
        z = float(depth[v, u])
        if not np.isfinite(z) or z <= 0:
            raise PrimitiveExecutionError(f"no depth at pixel ({u},{v})")

        cam = self._camera_object(cam_key)
        intr = np.asarray(cam.data.intrinsic_matrices[0].detach().cpu(), dtype=np.float64)
        fx, fy, cx, cy = intr[0, 0], intr[1, 1], intr[0, 2], intr[1, 2]
        point_cam = np.array([(u - cx) * z / fx, (v - cy) * z / fy, z])
        pos_w = np.asarray(cam.data.pos_w[0].detach().cpu(), dtype=np.float64)
        quat_ros = np.asarray(cam.data.quat_w_ros[0].detach().cpu(), dtype=np.float64)  # wxyz
        rot = _quat_to_matrix(quat_ros)
        world = pos_w + rot @ point_cam
        return {
            "camera": str(camera),
            "size": _frame_size(),
            "row": int(row),
            "col": int(col),
            "depth": round(z, 4),
            "world_xyz": [round(float(x), 4) for x in world],
        }

    def _camera_object(self, cam_key: str) -> Any:
        env = self._require_env()
        manager = env.camera_manager
        names = list(getattr(manager, "camera_names", []) or [])
        cameras = manager.cameras[0]
        if names and cam_key in names:
            return cameras[names.index(cam_key)]
        raise PrimitiveExecutionError(
            f"cannot map camera {cam_key!r} onto camera_manager.cameras[0]; known names: {names}"
        )
