from __future__ import annotations

from collections.abc import Callable, Mapping
from dataclasses import dataclass
from typing import Any

import numpy as np

from robouse_rsi.execution.actions.candidates import (
    CosmosCallConfig,
    PolicyClient,
    request_candidates,
    select_best_index,
)
from robouse_rsi.utils.validation.values import positive_int


def run_best_of_k_closed_loop(
    client: PolicyClient,
    *,
    observation: Mapping[str, np.ndarray],
    task_description: str,
    num_chunks: int,
    num_candidates: int,
    base_seed: int,
    step_chunk: Callable[[np.ndarray], ChunkResult],
    request_prefix: str,
    config: CosmosCallConfig = CosmosCallConfig(),
    return_future_images: bool = True,
) -> dict[str, Any]:
    """Select the highest-value candidate, breaking ties by lowest index. Execute its
    open-loop prefix and requery until the environment stops or the chunk limit is reached.
    """
    positive_int(num_chunks, "num_chunks")
    positive_int(num_candidates, "num_candidates")
    horizon = config.num_open_loop_steps
    imagined_frames: list[dict[str, np.ndarray] | None] = []
    real_frames: list[Any] = []
    selected_values: list[float] = []
    all_values: list[list[float]] = []
    selected_indices: list[int] = []
    used_seeds: list[int] = []
    steps = 0
    stopped_early = False
    current = dict(observation)

    for chunk_index in range(int(num_chunks)):
        seed = int(base_seed) + chunk_index * int(num_candidates)
        request_id = f"{request_prefix}-c{chunk_index:03d}"
        batch = request_candidates(
            client,
            current,
            task_description,
            base_seed=seed,
            num_candidates=num_candidates,
            request_id=request_id,
            config=config,
            return_future_images=return_future_images,
        )
        index = select_best_index(batch.values)
        selected_indices.append(index)
        used_seeds.append(int(batch.seeds[index]))
        all_values.append([float(v) for v in batch.values])
        selected_values.append(float(batch.values[index]))
        imagined_frames.append(_slice_future_images(batch.future_images, index))

        plan = np.asarray(batch.actions[index], dtype=np.float64)
        result = step_chunk(plan[:horizon])
        if type(result.steps) is not int or not 0 <= result.steps <= len(plan[:horizon]):
            raise ValueError("Controller returned an invalid executed step count")
        if result.steps == 0 and not result.stop:
            raise ValueError("Controller made no progress without stopping")
        steps += result.steps
        if result.frames is not None:
            real_frames.append(result.frames)
        current = dict(result.observation)
        if result.stop:
            stopped_early = True
            break

    return {
        "imagined_frames": imagined_frames,
        "real_frames": real_frames,
        "value": selected_values[-1] if selected_values else None,
        "values": all_values,
        "selected_values": selected_values,
        "selected_index": selected_indices,
        "seeds": used_seeds,
        "chunks": len(selected_values),
        "steps": steps,
        "stopped_early": stopped_early,
    }


@dataclass
class ChunkResult:
    """What ``step_chunk`` hands back for one executed 16-step chunk."""

    observation: Mapping[str, np.ndarray]
    steps: int
    stop: bool = False
    frames: Any = None


def _slice_future_images(
    future_images: Mapping[str, np.ndarray] | None, index: int
) -> dict[str, np.ndarray] | None:
    """Take candidate ``index``'s imagined frame out of the per-camera batch.

    Four-dimensional arrays are treated as batches when they contain the
    selected index. Other arrays are passed through unchanged.
    """
    if future_images is None:
        return None
    frames_by_camera: dict[str, np.ndarray] = {}
    for camera, array in future_images.items():
        frames = np.asarray(array)
        frames_by_camera[camera] = (
            frames[index] if frames.ndim == 4 and index < frames.shape[0] else frames
        )
    return frames_by_camera
