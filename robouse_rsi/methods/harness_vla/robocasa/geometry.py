# Copyright 2026 The RPent Authors. Licensed under Apache-2.0 (see LICENSE).
# Adapted from RLinf/RPent robots/robocasa's environment, motion and geometry
# functions. RoboUse-RSI owns the session, tool dispatch, recording, and scoring.
"""World-coordinate queries over recorded RoboCasa camera depth maps."""

from __future__ import annotations

from typing import Annotated, Literal, Protocol

import numpy as np
from pydantic import Field

from . import ToolResult


class EnvState(Protocol):
    def get(self, step: int): ...
    def load(self, name: str, *, step: int) -> np.ndarray: ...


_CAMERA_WORLD_ARTIFACTS = {
    "agentview": ("agentview_world.npz", "agentview_world_high.npz"),
    "navview": ("navview_world.npz", None),
    "wrist": ("wrist_world.npz", None),
}


def back_project_batch(
    pixels: Annotated[
        list[Annotated[list[int], Field(min_length=2, max_length=2)]],
        Field(min_length=1, max_length=50),
    ],
    step: int | None = None,
    camera: Literal["agentview", "navview", "wrist"] = "agentview",
    resolution: Literal["high", "low"] = "low",
    *,
    state: EnvState,
) -> ToolResult:
    """Back-project MULTIPLE pixels to world XYZ points in a single call. Loads the world map once and queries all pixels — replaces N separate back_project calls. Returns each pixel's world_xyz plus a summary with median_xyz across valid pixels.

    USE THIS for robust object localization: sample 3-8 pixels on the target object and read summary.median_xyz. Maximum 50 pixels per call.

    Args:
        pixels: List of [row, col] pixel coordinates (max 50)
        step: Depth / world-map step to use (default latest).
        camera: Camera to back-project from (default agentview).
        resolution: Coordinate system for pixels (default low). Use 'low' for the standard 256x256 world map.
    """
    camera = camera or "agentview"
    resolution = resolution or "low"
    if camera not in _CAMERA_WORLD_ARTIFACTS:
        return ToolResult(
            data={"error": f"bad camera '{camera}' (use agentview, navview, or wrist)"}
        )
    low_name, hi_name = _CAMERA_WORLD_ARTIFACTS[camera]
    source_artifact = hi_name if resolution == "high" else low_name
    if source_artifact is None:
        return ToolResult(data={"error": f"{camera} has no {resolution}-resolution world map"})

    try:
        record = state.get(step if step is not None else -1)
    except Exception as exc:
        return ToolResult(data={"error": f"state step not available: {exc}"})
    nn = record.step_idx
    if source_artifact not in record.artifacts:
        return ToolResult(
            data={
                "error": (f"{camera} {resolution}-resolution world map not recorded for step {nn}")
            }
        )

    try:
        world_map = state.load(source_artifact, step=nn)
    except Exception as exc:
        return ToolResult(data={"error": f"{source_artifact} not found for step {nn}: {exc}"})

    results = []
    valid_xyzs = []
    for pixel in pixels:
        if not isinstance(pixel, (list, tuple)) or len(pixel) != 2:
            results.append(
                {
                    "pixel": pixel,
                    "world_xyz": None,
                    "valid": False,
                    "error": "pixel must be [row, col]",
                }
            )
            continue
        row, col = int(pixel[0]), int(pixel[1])
        h, w = world_map.shape[:2]
        if row < 0 or row >= h or col < 0 or col >= w:
            results.append(
                {
                    "pixel": pixel,
                    "world_xyz": None,
                    "valid": False,
                    "error": f"pixel ({row},{col}) out of bounds ({h}x{w})",
                }
            )
            continue
        xyz = world_map[row, col, :3]
        if not np.isfinite(xyz).all() or abs(float(xyz.sum())) <= 1e-6:
            results.append(
                {
                    "pixel": pixel,
                    "world_xyz": None,
                    "valid": False,
                    "error": "invalid world xyz at pixel",
                }
            )
            continue
        results.append(
            {
                "pixel": [row, col],
                "world_xyz": [
                    round(float(xyz[0]), 4),
                    round(float(xyz[1]), 4),
                    round(float(xyz[2]), 4),
                ],
                "valid": True,
                "error": None,
            }
        )
        valid_xyzs.append([float(xyz[0]), float(xyz[1]), float(xyz[2])])

    summary: dict = {
        "valid_count": len(valid_xyzs),
        "total_count": len(pixels),
    }
    if valid_xyzs:
        median = np.median(valid_xyzs, axis=0)
        summary["median_xyz"] = [
            round(float(median[0]), 4),
            round(float(median[1]), 4),
            round(float(median[2]), 4),
        ]

    return ToolResult(
        data={
            "results": results,
            "summary": summary,
            "step": nn,
            "camera": camera,
            "resolution": resolution,
        }
    )


def query_world_map(
    z_min: float = 0.85,
    z_max: float = 0.95,
    x_range: Annotated[list[float], Field(min_length=2, max_length=2)] | None = None,
    y_range: Annotated[list[float], Field(min_length=2, max_length=2)] | None = None,
    camera: Literal["agentview", "navview", "wrist"] = "agentview",
    resolution: Literal["high", "low"] = "low",
    min_cluster_size: int = 10,
    *,
    state: EnvState,
) -> ToolResult:
    """Query the world map by Z-range / XY region to find objects at specific heights. Loads the world map once, filters pixels by z_min <= z <= z_max, optionally restricts to x_range / y_range, then clusters contiguous pixels into objects.

    TYPICAL USES:
    - z_min=0.85, z_max=0.95 -> countertop-height objects
    - z_min=0.0, z_max=0.12, camera='navview' -> walkable floor
    - z_min=0.85, z_max=0.95, x_range=[0,2], y_range=[-3,-1] -> counter objects in a specific quadrant

    Args:
        z_min: Minimum Z in meters (default 0.85 for counter height).
        z_max: Maximum Z in meters (default 0.95 for counter height).
        x_range: Optional X range [min, max] in meters; null = no filter.
        y_range: Optional Y range [min, max] in meters; null = no filter.
        camera: Camera world map to query (default agentview).
        resolution: World map resolution (default low).
        min_cluster_size: Minimum pixels per cluster to report (default 10).
    """
    if camera not in _CAMERA_WORLD_ARTIFACTS:
        return ToolResult(
            data={"error": f"bad camera '{camera}' (use agentview, navview, or wrist)"}
        )
    low_name, hi_name = _CAMERA_WORLD_ARTIFACTS[camera]
    source_artifact = hi_name if resolution == "high" else low_name
    if source_artifact is None:
        return ToolResult(data={"error": f"{camera} has no {resolution}-resolution world map"})

    try:
        record = state.get(-1)
    except Exception:
        return ToolResult(data={"error": "no state trace available"})
    nn = record.step_idx
    if source_artifact not in record.artifacts:
        return ToolResult(
            data={"error": (f"{camera} {resolution}-resolution world map not found for step {nn}")}
        )
    try:
        world_map = state.load(source_artifact, step=nn)
    except Exception:
        return ToolResult(
            data={"error": (f"{camera} {resolution}-resolution world map not found for step {nn}")}
        )

    z = world_map[:, :, 2]
    mask = (z >= z_min) & (z <= z_max) & np.isfinite(z)
    if x_range:
        x = world_map[:, :, 0]
        mask &= (x >= x_range[0]) & (x <= x_range[1])
    if y_range:
        y = world_map[:, :, 1]
        mask &= (y >= y_range[0]) & (y <= y_range[1])

    ys, xs = np.where(mask)
    total_pixels = len(ys)
    if total_pixels < min_cluster_size:
        return ToolResult(
            data={
                "clusters": [],
                "summary": {"total_clusters": 0, "total_pixels_matched": 0},
            }
        )

    h, w = world_map.shape[:2]
    grid_cells = max(8, min(32, h // 32))
    cell_h = max(1, h // grid_cells)
    cell_w = max(1, w // grid_cells)
    cells: dict[tuple[int, int], dict] = {}
    for i in range(0, len(ys), 5):
        y, x = int(ys[i]), int(xs[i])
        gy, gx = y // cell_h, x // cell_w
        key = (gy, gx)
        if key not in cells:
            cells[key] = {"pixels": [], "world_pts": []}
        cells[key]["pixels"].append((y, x))
        cells[key]["world_pts"].append(world_map[y, x, :3])

    clusters = []
    for data in cells.values():
        if len(data["pixels"]) < min_cluster_size:
            continue
        pts = np.array(data["world_pts"])
        center = np.median(pts, axis=0)
        bbox_min = pts.min(axis=0)
        bbox_max = pts.max(axis=0)
        center_idx = len(data["pixels"]) // 2
        clusters.append(
            {
                "center_xyz": [
                    round(float(center[0]), 4),
                    round(float(center[1]), 4),
                    round(float(center[2]), 4),
                ],
                "pixel_count": len(data["pixels"]),
                "bbox_xyz": {
                    "min": [
                        round(float(bbox_min[0]), 4),
                        round(float(bbox_min[1]), 4),
                        round(float(bbox_min[2]), 4),
                    ],
                    "max": [
                        round(float(bbox_max[0]), 4),
                        round(float(bbox_max[1]), 4),
                        round(float(bbox_max[2]), 4),
                    ],
                },
                "sample_pixels": [list(data["pixels"][center_idx])],
            }
        )

    clusters.sort(key=lambda c: -c["pixel_count"])
    return ToolResult(
        data={
            "clusters": clusters[:20],
            "summary": {
                "total_clusters": len(clusters[:20]),
                "total_pixels_matched": total_pixels,
            },
        }
    )
