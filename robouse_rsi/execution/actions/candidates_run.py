"""Execute repeated best-of-K policy selections through an injected controller."""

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
    """Closed loop: re-query every ``config.num_open_loop_steps`` (16) executed steps.

    Each iteration asks for K candidates in ONE request, picks the highest-value
    one (ties -> lowest index), commits its first 16 actions through ``step_chunk``,
    and repeats with the resulting observation, for at most ``num_chunks``
    iterations or until ``step_chunk`` reports ``stop``.

    ``step_chunk`` is the ONLY env-dependent piece: it takes a (16, 7) action
    array, executes it, and returns a :class:`ChunkResult` with the new policy
    observation, any real frames it captured, and whether to stop. A test can
    pass a pure-python fake.

    Seeds: chunk ``i`` uses ``base_seed + i * num_candidates``, so the K-seed
    blocks of consecutive chunks never overlap -- the same non-overlap property
    ``candidate_seed_base`` gives the deploy runner, expressed for a standalone
    call whose seed the caller chose.

    Returns ``{"imagined_frames": [...], "real_frames": [...], "value": float,
    "values": [...], "selected_index": [...], "seeds": [...], "chunks": int,
    "steps": int, "stopped_early": bool}``. ``value`` is the LAST selected
    candidate's value (the one whose execution the caller is about to judge);
    the per-chunk history is in ``values``.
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

    GUESS AT AN INTERFACE (flagged deliberately): the deploy runner only ever
    hands the whole ``(K, H, W, 3)`` batch straight to a scorer, so nothing in
    this repo pins down the leading-axis convention for a single candidate. We
    therefore index the leading axis ONLY when it is exactly K-shaped and pass
    the array through untouched otherwise, rather than guessing wrong and
    silently returning someone else's frame.
    """
    if future_images is None:
        return None
    out: dict[str, np.ndarray] = {}
    for camera, array in future_images.items():
        arr = np.asarray(array)
        out[camera] = arr[index] if arr.ndim == 4 and index < arr.shape[0] else arr
    return out
