# Adapted from RoboICL (MIT), commit 17b379a6deea33f71bd31e05bd60d1daf627acfb.
# See licenses/RoboICL-MIT.txt; runtime implementation is owned by RoboUse-RSI.
"""Camera encoding contracts shared by data ingestion and model contexts."""

from copy import deepcopy

CAMERA_IMAGE_ENCODING = {
    "schema": "robodojo.camera_image_encoding.v1",
    "color_mode": "RGB",
    "archive_format": "JPEG",
    "archive_quality": 90,
    "resize": "PIL.Image.thumbnail",
    "max_size_wh": [384, 384],
    "output_format": "JPEG",
    "output_quality": 80,
    "url_prefix": "data:image/jpeg;base64,",
    "detail": "low",
}


TRIPTYCH_CAMERA_ORDER = ("cam_left_wrist", "cam_head", "cam_right_wrist")
TRIPTYCH_PANEL_SIZE_WH = (640, 480)


def image_layout_metadata(image_layout="separate"):
    """Describe pixel coordinates without modifying any source camera calibration."""
    if image_layout == "separate":
        return {"layout": "separate"}
    if image_layout != "triptych":
        raise ValueError("Unknown camera image layout")
    width, height = TRIPTYCH_PANEL_SIZE_WH
    return {
        "layout": "triptych",
        "camera_order": list(TRIPTYCH_CAMERA_ORDER),
        "size_wh": [3 * width, height],
        "resize": "none",
        "pixel_regions": [
            {
                "camera": camera,
                "xyxy_exclusive": [index * width, 0, (index + 1) * width, height],
                "source_to_image_offset_xy": [index * width, 0],
            }
            for index, camera in enumerate(TRIPTYCH_CAMERA_ORDER)
        ],
    }


def image_encoding(profile="thumbnail_jpeg", detail="low", image_layout="separate"):
    """Return the source-to-prompt contract without changing the legacy default."""
    if profile not in ("thumbnail_jpeg", "native_jpeg"):
        raise ValueError("Unknown camera image profile")
    if detail not in ("low", "high", "original", "auto"):
        raise ValueError("Unknown camera image detail")
    contract = deepcopy(CAMERA_IMAGE_ENCODING)
    contract["detail"] = detail
    if profile == "native_jpeg":
        contract.update(resize="none", max_size_wh=[640, 640], output_quality=90)
    layout = image_layout_metadata(image_layout)
    if image_layout == "triptych":
        if profile != "native_jpeg":
            raise ValueError("Triptych layout requires the native_jpeg image profile")
        contract.update(
            max_size_wh=layout["size_wh"],
            exact_size_wh=layout["size_wh"],
            output_chroma_subsampling=0,
            image_layout=layout,
            source_camera_size_wh=list(TRIPTYCH_PANEL_SIZE_WH),
        )
    return contract
