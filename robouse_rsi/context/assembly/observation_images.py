# Adapted from RoboICL (MIT), commit 17b379a6deea33f71bd31e05bd60d1daf627acfb.
# See licenses/RoboICL-MIT.txt; runtime implementation is owned by RoboUse-RSI.
"""One RGB-to-prompt encoding path for TRAIN and live camera observations."""

from robouse_rsi.config.image_profiles import (
    TRIPTYCH_CAMERA_ORDER,
    TRIPTYCH_PANEL_SIZE_WH,
    image_encoding,
    image_layout_metadata,
)
from robouse_rsi.utils.image.processing import compose_strip, validate_image


def image_layout_content(image_layout="separate"):
    """Describe a shared layout once in the fixed prompt, not at every frame."""
    layout = image_layout_metadata(image_layout)
    width, height = TRIPTYCH_PANEL_SIZE_WH
    if image_layout == "separate":
        return []
    return [
        {
            "type": "input_text",
            "text": (
                f"Images are native {layout['size_wh'][0]}x{layout['size_wh'][1]} triptychs: "
                f"left wrist | head | right wrist, each {width}x{height}. "
                f"Head pixels map as uv_triptych = uv_head + [{width},0]."
            ),
        }
    ]


def validate_prompt_image(url, profile="thumbnail_jpeg", detail="low", image_layout="separate"):
    """Validate a final prompt image, including an already composed triptych."""
    validate_image(url, image_encoding(profile, detail, image_layout))


def _triptych_image(images, cameras):
    cameras = tuple(cameras)
    if len(cameras) != 3 or set(cameras) != set(TRIPTYCH_CAMERA_ORDER):
        raise ValueError("Triptych layout requires all three cameras exactly once")
    missing = [camera for camera in TRIPTYCH_CAMERA_ORDER if camera not in images]
    if missing:
        raise ValueError(f"Triptych layout is missing camera images: {missing}")
    return compose_strip(
        tuple(images[camera] for camera in TRIPTYCH_CAMERA_ORDER), TRIPTYCH_PANEL_SIZE_WH
    )


def camera_input_parts(
    step, images, cameras, *, profile="thumbnail_jpeg", detail="low", image_layout="separate"
):
    """Share TRAIN/LIVE assembly; separate JPEGs remain byte-for-byte unchanged."""
    if image_layout == "triptych":
        contract = image_encoding(profile, detail, image_layout)
        url = _triptych_image(images, cameras)
        validate_image(url, contract)
        return [
            {"type": "input_image", "detail": detail, "image_url": url},
        ]
    image_layout_metadata(image_layout)
    contract = image_encoding(profile, detail)
    content = []
    for camera in cameras:
        url = images[camera]
        validate_image(url, contract)
        content.extend(
            [
                {"type": "input_text", "text": f"step={step}, camera={camera}"},
                {"type": "input_image", "detail": detail, "image_url": url},
            ]
        )
    return content
