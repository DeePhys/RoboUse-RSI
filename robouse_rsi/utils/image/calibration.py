# Adapted from RoboICL (MIT), commit 17b379a6deea33f71bd31e05bd60d1daf627acfb.
# See licenses/RoboICL-MIT.txt; runtime implementation is owned by RoboUse-RSI.
"""Validate RGB camera intrinsics, rigid transforms and image dimensions."""

import numpy as np


def array(value):
    if hasattr(value, "detach"):
        value = value.detach().cpu().numpy()
    result = np.asarray(value, dtype=float)
    if not np.isfinite(result).all():
        raise ValueError("Nonfinite camera calibration")
    return result


def camera_arrays(camera):
    k, transform, shape = (
        array(camera[key]) for key in ("intrinsic_matrix", "camera_to_environment", "shape")
    )
    if k.shape != (3, 3) or transform.shape != (4, 4) or shape.shape != (3,):
        raise ValueError("Invalid camera calibration shape")
    if (
        min(k[0, 0], k[1, 1]) <= 1
        or not np.allclose(k[2], [0, 0, 1], atol=1e-9, rtol=0)
        or k[1, 0] != 0
        or min(shape[:2]) <= 0
        or shape[2] != 3
        or not np.equal(shape, shape.astype(int)).all()
        or not np.allclose(transform[3], [0, 0, 0, 1], atol=1e-7, rtol=0)
        or not np.allclose(transform[:3, :3].T @ transform[:3, :3], np.eye(3), atol=1e-5, rtol=0)
        or abs(np.linalg.det(transform[:3, :3]) - 1) > 1e-5
    ):
        raise ValueError("Invalid camera intrinsics, pose, or image shape")
    return k, transform, shape
