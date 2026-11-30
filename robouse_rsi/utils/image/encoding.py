"""RGB camera arrays to image data URLs."""

import base64
from io import BytesIO

import numpy as np
from PIL import Image


def image_url(image):
    array = np.asarray(image)
    if array.ndim != 3 or array.shape[-1] not in (3, 4):
        raise ValueError("Camera must supply an HWC RGB/RGBA array")
    buf = BytesIO()
    Image.fromarray(array[:, :, :3].astype(np.uint8)).save(buf, format="JPEG", quality=90)
    return "data:image/jpeg;base64," + base64.b64encode(buf.getvalue()).decode("ascii")


def thumbnail_url(frame: np.ndarray, *, max_side: int = 512) -> str:
    """np.uint8 HWC RGB array -> data: URL (JPEG, quality 90)."""
    array = np.asarray(frame)
    if array.dtype != np.uint8:
        array = np.clip(array, 0, 255).astype(np.uint8)
    if array.ndim == 2:
        array = np.stack([array] * 3, axis=-1)
    image = Image.fromarray(array, mode="RGB")
    if max(image.size) > max_side:
        image.thumbnail((max_side, max_side), Image.BILINEAR)
    buffer = BytesIO()
    image.save(buffer, format="JPEG", quality=90)
    encoded = base64.b64encode(buffer.getvalue()).decode("ascii")
    return f"data:image/jpeg;base64,{encoded}"
