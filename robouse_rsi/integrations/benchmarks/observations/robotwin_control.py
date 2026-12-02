"""Native RoboTwin camera rendering, calibration and depth unprojection."""

from __future__ import annotations

import math
from collections.abc import Mapping, Sequence
from typing import Any

import numpy as np

from robouse_rsi.config.control.robotwin import (
    _DEFAULT_CAMERA_ALIASES,
)
from robouse_rsi.core.errors import PrimitiveExecutionError


class RoboTwinObservationMixin:
    def _camera_aliases(self) -> dict[str, str]:
        return dict(getattr(self, "CAMERA_ALIASES", None) or _DEFAULT_CAMERA_ALIASES)

    def _camera_object(self, cam_key: str):
        """A RoboTwin camera name (or alias) -> the sapien camera component."""
        aliases = self._camera_aliases()
        key = {v: k for k, v in aliases.items()}.get(cam_key, cam_key)
        cams = self._require_env().cameras
        if key == "left_camera" and getattr(cams, "left_camera", None) is not None:
            return key, cams.left_camera
        if key == "right_camera" and getattr(cams, "right_camera", None) is not None:
            return key, cams.right_camera
        names = list(getattr(cams, "static_camera_name", []) or [])
        if key in names:
            return key, cams.static_camera_list[names.index(key)]
        raise PrimitiveExecutionError(
            f"unknown camera {cam_key!r}; known: {sorted(set(names) | {'left_camera', 'right_camera'})} "
            f"or aliases {sorted(aliases.values())}"
        )

    def _frame_size(self, shot: Mapping[str, Any] | None = None) -> Any:
        size = getattr(self, "FRAME_SIZE", None)
        if size is not None:
            return int(size)
        for image in (shot or {}).values():
            return int(np.asarray(image).shape[0])
        return None

    def render(self) -> dict[str, Any]:
        """Camera views in the shape ``python -m robouse_rsi tools render`` expects (pixels, not paths)."""
        obs = self._observation()
        shot = self._frames_from_obs(obs)
        return {
            "size": self._frame_size(shot),
            "rgb": {alias: np.asarray(image).tolist() for alias, image in shot.items()},
            "cameras": {alias: self._camera_meta(alias) for alias in shot},
            "main_camera": "primary",
            "depth": None,
        }

    def _camera_meta(self, alias: str) -> dict[str, Any]:
        try:
            _, cam = self._camera_object(alias)
            model = np.asarray(cam.get_model_matrix(), dtype=np.float64)  # cam->world, OpenGL axes
            return {
                "intrinsics": [
                    [round(float(v), 4) for v in row]
                    for row in np.asarray(cam.get_intrinsic_matrix(), dtype=np.float64)
                ],
                "pos_w": [round(float(v), 4) for v in model[:3, 3]],
                "cam2world_gl": [[round(float(v), 5) for v in row] for row in model],
                "size": [int(cam.get_height()), int(cam.get_width())],
            }
        except Exception as exc:
            return {"error": f"{type(exc).__name__}: {exc}"}

    def unproject(self, row: int, col: int, camera: str = "primary") -> dict[str, Any]:
        """Pixel -> world point, from the camera's rendered ``Position`` buffer.

        SAPIEN renders a per-pixel camera-space position (OpenGL axes) with
        every picture, so this needs no depth in the observation (demo_clean
        has ``depth: false``).  The picture is the one the last
        ``get_obs`` took, so the call refreshes the observation first.
        """
        self._observation()
        key, cam = self._camera_object(str(camera))
        pos = np.asarray(cam.get_picture("Position"), dtype=np.float64)  # H x W x 4
        v, u = int(row), int(col)  # rex speaks (row, col)
        h, w = pos.shape[:2]
        if not (0 <= u < w and 0 <= v < h):
            raise PrimitiveExecutionError(f"pixel (row={v}, col={u}) is outside the {h}x{w} image")
        p_cam = pos[v, u, :3]
        depth = float(-p_cam[2])
        if not np.isfinite(depth) or depth <= 0 or (pos.shape[2] > 3 and pos[v, u, 3] >= 1.0):
            raise PrimitiveExecutionError(f"no surface at pixel (row={v}, col={u}) (background)")
        model = np.asarray(cam.get_model_matrix(), dtype=np.float64)
        world = model[:3, :3] @ p_cam + model[:3, 3]
        return {
            "camera": str(camera),
            "size": [h, w],
            "row": int(row),
            "col": int(col),
            "depth": round(depth, 4),
            "world_xyz": [round(float(x), 4) for x in world],
        }

    def locate_region(self, bbox: Sequence[int], camera: str = "primary") -> dict[str, Any]:
        """Depth query over a picture REGION (2026-09-22, user; RPent's query_world_map): the box
        [row0, col0, row1, col1] on the FRAME_SIZE copy the judge sees, rescaled to the camera's
        native grid, every surface pixel back-projected from the rendered depth; returns the median
        world point, the box's 3-D extent and the highest surface point. Same perception a real
        RGB-D camera gives; no object identity or pose from the simulator."""
        try:
            r0, c0, r1, c1 = (int(v) for v in bbox)
        except Exception as exc:
            raise PrimitiveExecutionError("bbox must be [row0, col0, row1, col1]") from exc
        if r1 < r0:
            r0, r1 = r1, r0
        if c1 < c0:
            c0, c1 = c1, c0
        self._observation()
        key, cam = self._camera_object(str(camera))
        pos = np.asarray(cam.get_picture("Position"), dtype=np.float64)
        h, w = pos.shape[:2]
        frame = self._frame_size() or h
        sr, sc = h / float(frame), w / float(frame)
        R0, R1 = max(0, int(r0 * sr)), min(h, int(math.ceil((r1 + 1) * sr)))
        C0, C1 = max(0, int(c0 * sc)), min(w, int(math.ceil((c1 + 1) * sc)))
        patch = pos[R0:R1, C0:C1]
        if patch.size == 0:
            raise PrimitiveExecutionError(f"bbox {bbox} is outside the image")
        pts = patch[..., :3].reshape(-1, 3)
        valid = np.isfinite(pts).all(axis=1) & (-pts[:, 2] > 0)
        if patch.shape[-1] > 3:
            valid &= patch[..., 3].reshape(-1) < 1.0
        if not valid.any():
            raise PrimitiveExecutionError(f"no surface inside bbox {bbox} (background)")
        model = np.asarray(cam.get_model_matrix(), dtype=np.float64)
        world = pts[valid] @ model[:3, :3].T + model[:3, 3]
        med = np.median(world, axis=0)
        lo, hi = np.percentile(world, 10, axis=0), np.percentile(world, 90, axis=0)
        return {
            "camera": str(camera),
            "bbox": [r0, c0, r1, c1],
            "pixels": int(valid.sum()),
            "median_xyz": [round(float(v), 4) for v in med],
            "extent_m": [round(float(v), 4) for v in (hi - lo)],
            "top_z": round(float(np.percentile(world[:, 2], 95)), 4),
        }
