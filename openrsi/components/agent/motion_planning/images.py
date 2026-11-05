# Adapted from RoboProbe (Apache-2.0); see licenses/RoboProbe-Apache-2.0.txt.
"""RGB camera presentation for RoboProbe (no channel swap at decoding)."""

from __future__ import annotations

import base64
import io
from collections.abc import Mapping

import numpy as np
from PIL import Image

from openrsi.config.motion_planning import _optional_bool, _optional_str


def vision_flip_array(image: np.ndarray, env: Mapping[str, str] | None = None) -> np.ndarray:
    """Apply the model-facing camera flips configured in ``env``.

    Eval MP4s stay upright; only the JPEG handed to the planner (and any
    recorder that opts into this helper) mirrors what the model saw.
    """
    array = np.asarray(image)
    if _optional_bool(env or {}, "L3_INSPECT_FLIP_VISION_UD", False):
        array = np.flipud(array)
    if _optional_bool(env or {}, "L3_INSPECT_FLIP_VISION_LR", False):
        array = np.fliplr(array)
    return array


def masked_camera_names(env: Mapping[str, str] | None = None) -> frozenset[str]:
    """Cameras whose model-facing image should be blanked.

    ``L3_INSPECT_MASK_CAMERAS`` is a comma list. ``head`` and ``cam_head``
    match each other; same for the wrist aliases.
    """
    raw = _optional_str(env or {}, "L3_INSPECT_MASK_CAMERAS", "").strip()
    names: set[str] = set()
    for part in raw.split(","):
        token = part.strip().lower()
        if not token:
            continue
        names.add(token)
        if token.startswith("cam_"):
            names.add(token[len("cam_") :])
        else:
            names.add(f"cam_{token}")
    return frozenset(names)


def camera_is_masked(name: str, env: Mapping[str, str] | None = None) -> bool:
    return str(name).strip().lower() in masked_camera_names(env)


def vision_model_view_array(
    image: np.ndarray,
    name: str,
    env: Mapping[str, str] | None = None,
) -> np.ndarray:
    """Flips plus optional per-camera black mask for the planner JPEG."""
    array = vision_flip_array(image, env)
    if camera_is_masked(name, env):
        return np.zeros(array.shape, dtype=np.uint8)
    return np.asarray(array)


def encode_jpeg_data_uri(image: np.ndarray) -> str:
    """Encode an RGB ndarray as a JPEG data URI without channel swapping."""
    array = np.asarray(image)
    if array.dtype.kind == "f":
        raise ValueError("expected an integer RGB image array, not floating point")
    array = array.astype(np.uint8, copy=False)
    if array.ndim != 3 or array.shape[2] != 3:
        raise ValueError("expected an RGB image with shape (H, W, 3)")
    buffer = io.BytesIO()
    Image.fromarray(array, mode="RGB").save(buffer, format="JPEG", quality=95)
    payload = base64.b64encode(buffer.getvalue()).decode("ascii")
    return f"data:image/jpeg;base64,{payload}"
