# Adapted from RoboProbe (Apache-2.0); see licenses/RoboProbe-Apache-2.0.txt.
"""Load task-keyed RoboProbe textual or RGB demonstration memories."""

from __future__ import annotations

import base64
import json
from collections.abc import Callable, Mapping
from pathlib import Path
from typing import Any

import numpy as np

from openrsi.config.motion_planning import _optional_int, _optional_str
from openrsi.core.motion import InfrastructureFailure

_ICL_MESSAGE_PREFIX = "IN-CONTEXT DEMONSTRATION"
_DEFAULT_ICL_TEXT_FIELD = "with_both_modifiers"


def _icl_text_root(env: Mapping[str, str]) -> str:
    return _optional_str(env, "L3_INSPECT_ICL_TEXT_ROOT", "").strip()


def _icl_image_root(env: Mapping[str, str]) -> str:
    return _optional_str(env, "L3_INSPECT_ICL_ROOT", "").strip()


def _icl_mode(env: Mapping[str, str]) -> str | None:
    """Which ICL channel is active. Text wins when both roots are set."""
    if _icl_text_root(env):
        return "text"
    if _icl_image_root(env):
        return "image"
    return None


def _icl_enabled_for_task(task_name: str, env: Mapping[str, str]) -> bool:
    if _icl_mode(env) is None:
        return False
    configured = _optional_str(env, "L3_INSPECT_ICL_TASKS", "").strip()
    if not configured:
        return True
    tasks = {item.strip() for item in configured.split(",") if item.strip()}
    return task_name in tasks


def _icl_text_message(task_name: str, env: Mapping[str, str]) -> dict[str, Any] | None:
    """Load a layout-generic textual demonstration; no images, no action vectors."""
    if _icl_mode(env) != "text" or not _icl_enabled_for_task(task_name, env):
        return None
    root = Path(_icl_text_root(env)).expanduser()
    episode = _optional_int(env, "L3_INSPECT_ICL_TEXT_EPISODE", 0)
    path = root / f"{task_name}_ep{episode:07d}.json"
    if not path.is_file():
        raise InfrastructureFailure(f"ICL text file does not exist: {path}")
    field = (
        _optional_str(env, "L3_INSPECT_ICL_TEXT_FIELD", _DEFAULT_ICL_TEXT_FIELD).strip()
        or _DEFAULT_ICL_TEXT_FIELD
    )
    try:
        record = json.loads(path.read_text(encoding="utf-8"))
        description = record["annotation"]["descriptions"][field]
    except (OSError, KeyError, TypeError, ValueError, json.JSONDecodeError) as error:
        raise InfrastructureFailure(f"invalid ICL text file {path}: {error}") from error
    if not isinstance(description, str) or not description.strip():
        raise InfrastructureFailure(f"ICL text field {field!r} is empty in {path}")
    return {
        "role": "user",
        "content": [
            {
                "type": "text",
                "text": (
                    f"{_ICL_MESSAGE_PREFIX}\n"
                    f"Task: {task_name}\n"
                    "A layout-generic textual expert demonstration "
                    "(no images, no action vectors):\n"
                    f"{description.strip()}"
                ),
            }
        ],
    }


def _format_icl_group_row(group: Any, index: int) -> str:
    rows = []
    for name in sorted(group.keys()):
        if name.endswith("_delta_ee_poses"):
            continue
        values = np.asarray(group[name][index]).reshape(-1)
        rendered = ", ".join(f"{float(value):.6f}" for value in values)
        rows.append(f"{name}=[{rendered}]")
    return "\n".join(rows)


IclFrameFormatter = Callable[[Any, Any, int, int], str]


def _format_icl_state_action(state: Any, action: Any, index: int, frame_count: int) -> str:
    del frame_count
    return (
        "Expert state:\n"
        f"{_format_icl_group_row(state, index)}\n"
        "Expert action:\n"
        f"{_format_icl_group_row(action, index)}"
    )


def _icl_message(
    task_name: str,
    env: Mapping[str, str],
    *,
    frame_formatter: IclFrameFormatter = _format_icl_state_action,
    description: str = (
        "These chronological expert keyframes show the head-camera observation "
        "and the corresponding full robot state/action. Use them as a "
        "task-specific reference, not as the current state."
    ),
) -> dict[str, Any] | None:
    """Load task-keyed head-camera ICL keyframes without decoding RGB JPEGs."""
    if _icl_mode(env) == "text":
        return _icl_text_message(task_name, env)
    if not _icl_enabled_for_task(task_name, env):
        return None
    root = Path(_icl_image_root(env)).expanduser()
    path = root / f"{task_name}.hdf5"
    if not path.is_file():
        raise InfrastructureFailure(f"ICL file does not exist: {path}")
    try:
        import h5py
    except ImportError as error:
        raise InfrastructureFailure(
            "L3_INSPECT_ICL_ROOT is set but h5py is not installed"
        ) from error

    camera = _optional_str(env, "L3_INSPECT_ICL_CAMERA", "cam_head").strip()
    parts: list[dict[str, Any]] = []
    try:
        with h5py.File(path, "r") as episode:
            colors = episode[f"vision/{camera}/colors"]
            state = episode["state"]
            action = episode["action"]
            source_frames = list(
                np.asarray(
                    episode.attrs.get("gpt_icl_source_frames", np.arange(len(colors)))
                ).reshape(-1)
            )
            if not (len(colors) == len(source_frames)):
                raise ValueError("camera frame count does not match gpt_icl_source_frames")
            instruction = episode["instruction"][()]
            if isinstance(instruction, bytes):
                instruction = instruction.decode("utf-8")
            parts.append(
                {
                    "type": "text",
                    "text": (
                        f"{_ICL_MESSAGE_PREFIX}\n"
                        f"Task: {task_name}\n"
                        f"Instruction: {instruction}\n"
                        f"{description}"
                    ),
                }
            )
            for index, source_frame in enumerate(source_frames):
                raw = bytes(colors[index])
                if not raw.startswith(b"\xff\xd8"):
                    raise ValueError(f"{camera} keyframe {index} is not JPEG")
                parts.extend(
                    [
                        {
                            "type": "text",
                            "text": (
                                f"Expert keyframe {index + 1}/{len(colors)} "
                                f"(source frame {int(source_frame)}, camera '{camera}'):"
                            ),
                        },
                        {
                            "type": "image_url",
                            "image_url": {
                                "url": "data:image/jpeg;base64,"
                                + base64.b64encode(raw).decode("ascii")
                            },
                        },
                        {
                            "type": "text",
                            "text": frame_formatter(state, action, index, len(colors)),
                        },
                    ]
                )
    except (KeyError, OSError, ValueError, UnicodeError) as error:
        raise InfrastructureFailure(f"invalid ICL file {path}: {error}") from error
    return {"role": "user", "content": parts}
