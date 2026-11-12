"""Validate single-sample action and future-image inference responses."""

from collections.abc import Mapping
from typing import Any

import numpy as np

FUTURE_IMAGE_KEYS = ("future_image", "future_image2", "future_wrist_image")


def validate_single_response(
    response: Any,
    *,
    request_id: str,
    base_seed: int,
    num_queries: int,
    chunk_size: int,
    require_future_images: bool,
) -> tuple[np.ndarray, np.ndarray, np.ndarray, int, dict[str, np.ndarray]]:
    if num_queries != 1:
        raise RuntimeError("sequential Rethink accepts exactly one policy sample per query")
    if getattr(response, "request_id", None) != request_id:
        raise RuntimeError("RPC response request_id does not match the auditable request ID")

    seeds = np.asarray(getattr(response, "seeds", None))
    actions = np.asarray(getattr(response, "actions", None))
    values = np.asarray(getattr(response, "values", None))
    expected_seeds = np.arange(base_seed, base_seed + num_queries, dtype=np.int64)
    if seeds.shape != (num_queries,) or seeds.dtype != np.int64:
        raise RuntimeError(
            f"RPC returned invalid single-query seed shape/type: {seeds.shape}, {seeds.dtype}"
        )
    if not np.array_equal(seeds, expected_seeds):
        raise RuntimeError(f"RPC seed {seeds.tolist()} != expected {expected_seeds.tolist()}")
    if actions.shape != (num_queries, chunk_size, 7) or actions.dtype != np.float64:
        raise RuntimeError(
            "RPC must return one full-precision float64 action chunk with shape "
            f"({num_queries}, {chunk_size}, 7); got {actions.shape} {actions.dtype}"
        )
    if values.shape != (num_queries,) or values.dtype != np.float64:
        raise RuntimeError(
            f"RPC must return one float64 value for the single query; got {values.shape} {values.dtype}"
        )
    if not np.isfinite(actions).all() or not np.isfinite(values).all():
        raise RuntimeError("RPC returned non-finite actions or values")

    # There is no candidate ranking here. The leading dimension is the RPC
    # batch dimension and is required to contain exactly one policy sample.
    selected_index = 0
    selected_future: dict[str, np.ndarray] = {}
    future_images = getattr(response, "future_images", None)
    if not isinstance(future_images, Mapping):
        raise RuntimeError("RPC response has no future_images mapping")
    if require_future_images:
        missing = [key for key in FUTURE_IMAGE_KEYS if key not in future_images]
        if missing:
            raise RuntimeError(f"RPC lacks requested future image outputs: {missing}")
        for key in FUTURE_IMAGE_KEYS:
            batch = np.asarray(future_images[key])
            if batch.ndim != 4 or batch.shape[0] != num_queries or batch.shape[-1] != 3:
                raise RuntimeError(f"RPC future image {key!r} has invalid shape {batch.shape}")
            if batch.dtype != np.uint8:
                raise RuntimeError(f"RPC future image {key!r} must be uint8, got {batch.dtype}")
            selected_future[key] = batch[selected_index]
    return seeds, actions, values, selected_index, selected_future
