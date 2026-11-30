"""Visual evidence layout for diagnosis after a known failure."""

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Any

import numpy as np

from robouse_rsi.config.detection import defaults
from robouse_rsi.utils.image.encoding import thumbnail_url

SYSTEM_PROMPT = defaults()["prompts"]["diagnosis"]


def _image_content(frame: np.ndarray, *, max_side: int = 512) -> dict[str, Any]:
    return {"type": "image_url", "image_url": {"url": thumbnail_url(frame, max_side=max_side)}}


@dataclass(frozen=True)
class VlmDiagnosisInput:
    """Everything the prompt needs for one anchor."""

    task_description: str
    gripper_open: bool
    prefailure_primary_frames: Sequence[np.ndarray]  # up to 8, chronological
    prefailure_wrist_frames: Sequence[np.ndarray]  # up to 8, chronological
    current_frames: Mapping[
        str, np.ndarray
    ]  # {"primary":..., "secondary":..., "wrist":...} at 512x512
    prefailure_frames_synthetic: bool = (
        False  # True if not a real replay (see collect_prefailure_frames_via_replay)
    )


def build_messages(vlm_input: VlmDiagnosisInput) -> list[dict[str, Any]]:
    gripper_state = "open" if vlm_input.gripper_open else "closed"
    provenance_note = (
        " (NOTE: these pre-failure frames are a synthesized stand-in, not a "
        "literal chronological replay -- reason about them as representative "
        "context, not an exact timeline.)"
        if vlm_input.prefailure_frames_synthetic
        else ""
    )
    text = (
        f"Original task instruction: {vlm_input.task_description!r}\n"
        f"Current gripper state: {gripper_state}\n\n"
        f"Below: up to {len(vlm_input.prefailure_primary_frames)} main-camera "
        f"frames then up to {len(vlm_input.prefailure_wrist_frames)} "
        f"wrist-camera frames from the 16 steps before the failure was "
        f"detected{provenance_note}, followed by the current frame from the "
        "main-left, main-right and wrist cameras. Diagnose the failure and "
        "propose one correction. JSON only."
    )
    content: list[dict[str, Any]] = [{"type": "text", "text": text}]
    for frame in vlm_input.prefailure_primary_frames:
        content.append(_image_content(frame))
    for frame in vlm_input.prefailure_wrist_frames:
        content.append(_image_content(frame))
    for camera_name in ("primary", "secondary", "wrist"):
        frame = vlm_input.current_frames.get(camera_name)
        if frame is not None:
            content.append({"type": "text", "text": f"current_{camera_name}:"})
            content.append(_image_content(frame))
    return [
        {"role": "system", "content": SYSTEM_PROMPT},
        {"role": "user", "content": content},
    ]
