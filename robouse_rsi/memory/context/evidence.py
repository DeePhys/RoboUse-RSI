"""Encode public observations as multimodal attachments, never RGB number arrays."""

from dataclasses import asdict, is_dataclass
from pathlib import Path

from robouse_rsi.utils.image.encoding import image_url
from robouse_rsi.utils.serialization import plain


def encode_evidence(value):
    images, indices = [], {}

    def encode(item):
        if is_dataclass(item):
            item = asdict(item)
        if isinstance(item, dict):
            if "robot_state" in item and "images" in item:
                cameras = {}
                for name, frame in item["images"].items():
                    if frame is None:
                        continue
                    source = str(frame) if isinstance(frame, (str, Path)) else image_url(frame)
                    if source not in indices:
                        images.append(source)
                        indices[source] = len(images)
                    cameras[name] = {"attachment_index": indices[source]}
                return {
                    "instruction": item["instruction"],
                    "step": item["step"],
                    "robot_state": encode(item["robot_state"]),
                    "images": cameras,
                }
            return {key: encode(child) for key, child in item.items()}
        if isinstance(item, (tuple, list)):
            return [encode(child) for child in item]
        return plain(item)

    return encode(value), images
