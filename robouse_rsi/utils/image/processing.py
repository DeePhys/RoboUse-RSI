# Adapted from RoboICL (MIT), commit 17b379a6deea33f71bd31e05bd60d1daf627acfb.
# See licenses/RoboICL-MIT.txt; runtime implementation is owned by RoboUse-RSI.
"""Image operations parameterized by an explicit encoding contract."""

import base64
from functools import lru_cache
from io import BytesIO

from PIL import Image

from robouse_rsi.utils.image.encoding import image_url


def validate_image(url, contract):
    if not isinstance(url, str) or not url.startswith(contract["url_prefix"]):
        raise ValueError("Camera input requires a JPEG base64 data URL")
    try:
        raw = base64.b64decode(url.split(",", 1)[1], validate=True)
        with Image.open(BytesIO(raw)) as picture:
            if (
                picture.format != "JPEG"
                or picture.mode != "RGB"
                or any(size > limit for size, limit in zip(picture.size, contract["max_size_wh"]))
                or ("exact_size_wh" in contract and list(picture.size) != contract["exact_size_wh"])
            ):
                raise ValueError(
                    "Camera input must be RGB JPEG within the image profile dimensions"
                )
            picture.load()
    except (OSError, ValueError) as error:
        raise ValueError(f"Invalid camera image: {error}") from error


def thumbnail_image(url, *, size, quality):
    raw = base64.b64decode(url.split(",", 1)[1])
    with Image.open(BytesIO(raw)) as source:
        rgb = source.convert("RGB")
        rgb.thumbnail(tuple(size))
        stream = BytesIO()
        rgb.save(stream, format="JPEG", quality=quality)
    return "data:image/jpeg;base64," + base64.b64encode(stream.getvalue()).decode("ascii")


def prompt_image(archive_url, contract):
    if contract["resize"] == "PIL.Image.thumbnail":
        return thumbnail_image(
            archive_url, size=contract["max_size_wh"], quality=contract["output_quality"]
        )
    validate_image(archive_url, contract)
    return archive_url


def encode_camera_rgb(rgb, contract):
    return prompt_image(image_url(rgb), contract)


@lru_cache(maxsize=128)
def compose_strip(urls, panel_size=(640, 480), quality=90):
    """Compose full-size RGB JPEG panels; preserve source scale without padding."""
    width, height = panel_size
    contract = {
        "url_prefix": "data:image/jpeg;base64,",
        "max_size_wh": list(panel_size),
        "exact_size_wh": list(panel_size),
    }
    panorama = Image.new("RGB", (len(urls) * width, height))
    for index, url in enumerate(urls):
        validate_image(url, contract)
        with Image.open(BytesIO(base64.b64decode(url.split(",", 1)[1], validate=True))) as picture:
            panorama.paste(picture, (index * width, 0))
    stream = BytesIO()
    panorama.save(stream, format="JPEG", quality=quality, subsampling=0)
    return "data:image/jpeg;base64," + base64.b64encode(stream.getvalue()).decode("ascii")


def image_size(image_url):
    with Image.open(BytesIO(base64.b64decode(image_url.split(",", 1)[1], validate=True))) as image:
        return image.size
