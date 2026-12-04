# Upstream file reference: rpc/run_remote_robocasa_value_select_deploy.py.

"""Generate and rank action candidates and validate their deterministic seed schedule."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Any, Protocol

import numpy as np

from robouse_rsi.utils.validation.values import positive_int

# Keys of rpc.official_backend's future-image payload, in our canonical camera
# order. See the module docstring.
FUTURE_IMAGE_KEY_BY_CAMERA = {
    "primary": "future_image",
    "secondary": "future_image2",
    "wrist": "future_wrist_image",
}


class PolicyClient(Protocol):
    """The surface of ``robouse_rsi.integrations.transport.inference.client.CosmosPolicyClient`` this module uses."""

    def infer(
        self,
        observation: Mapping[str, np.ndarray],
        task_description: str,
        *,
        seed: int,
        num_queries: int = 1,
        num_denoising_steps_action: int = 5,
        return_future_images: bool = False,
        request_id: str | None = None,
    ) -> Any: ...


@dataclass(frozen=True)
class CosmosCallConfig:
    """Cosmos action generation and open-loop execution limits."""

    chunk_size: int = 32
    num_open_loop_steps: int = 16
    num_denoising_steps_action: int = 5
    # Action dimension: 7 for Cosmos Policy, 12 for pi0.5 (same as the --action-dim argument of
    # the policy rollout script). Validation must use the per-family value, otherwise switching family fails with a shape mismatch.
    action_dim: int = 7

    def __post_init__(self):
        for name in (
            "chunk_size",
            "num_open_loop_steps",
            "num_denoising_steps_action",
            "action_dim",
        ):
            positive_int(getattr(self, name), name)
        if self.num_open_loop_steps > self.chunk_size:
            raise ValueError("Open-loop horizon cannot exceed the generated chunk")


@dataclass(frozen=True)
class CandidateBatch:
    """One K-candidate generation response, validated."""

    seeds: np.ndarray  # (K,) int64, exactly base..base+K-1
    actions: np.ndarray  # (K, chunk_size, 7) float64
    values: np.ndarray  # (K,) float64 -- the generation server's own value head
    future_images: dict[str, np.ndarray] | None  # per-camera "imagined" frames


def validate_candidate_response(
    response: Any,
    *,
    request_id: str,
    base_seed: int,
    num_candidates: int,
    chunk_size: int,
    action_dim: int = 7,
) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Validate candidate count and consecutive seeds so every returned trajectory matches the
    requested draw. Adapted from the RoboCasa value-selection runner.
    """
    if getattr(response, "request_id", None) != request_id:
        raise RuntimeError("RPC response request_id does not match the auditable request ID")
    seeds = np.asarray(getattr(response, "seeds", None))
    actions = np.asarray(getattr(response, "actions", None))
    values = np.asarray(getattr(response, "values", None))
    expected = np.arange(base_seed, base_seed + num_candidates, dtype=np.int64)
    if (
        seeds.shape != (num_candidates,)
        or seeds.dtype != np.int64
        or not np.array_equal(seeds, expected)
    ):
        raise RuntimeError(f"RPC seeds {seeds.tolist()} != expected {expected.tolist()}")
    if actions.shape != (num_candidates, chunk_size, action_dim) or actions.dtype != np.float64:
        raise RuntimeError(
            f"RPC candidate actions have shape/dtype {actions.shape} {actions.dtype}; "
            f"expected {(num_candidates, chunk_size, action_dim)} float64"
        )
    if values.shape != (num_candidates,) or values.dtype != np.float64:
        raise RuntimeError(f"RPC candidate values have shape/dtype {values.shape} {values.dtype}")
    if not np.isfinite(actions).all() or not np.isfinite(values).all():
        raise RuntimeError("RPC returned non-finite candidate actions or values")
    return seeds, actions, values


def future_images_to_frames(
    future_images: Mapping[str, np.ndarray] | None,
) -> dict[str, np.ndarray] | None:
    """Port of ``_future_images_to_cand_images``: rename the backend's payload
    keys to our camera names. Returns None when the request did not ask for
    future images."""
    if future_images is None:
        return None
    out: dict[str, np.ndarray] = {}
    for camera, key in FUTURE_IMAGE_KEY_BY_CAMERA.items():
        if key in future_images:
            out[camera] = np.asarray(future_images[key], dtype=np.uint8)
    return out


def select_best_index(values: Sequence[float] | np.ndarray) -> int:
    """argmax, ties resolved to the LOWEST index -- same rule (and same comment)
    as the deploy runner's ``int(np.argmax(selection_values))``."""
    array = np.asarray(values, dtype=np.float64)
    if array.ndim != 1 or not array.size or not np.isfinite(array).all():
        raise ValueError("Candidate values must be a nonempty finite vector")
    return int(np.argmax(array))


def request_candidates(
    client: PolicyClient,
    observation: Mapping[str, np.ndarray],
    task_description: str,
    *,
    base_seed: int,
    num_candidates: int,
    request_id: str,
    config: CosmosCallConfig = CosmosCallConfig(),
    return_future_images: bool = True,
) -> CandidateBatch:
    """Request K candidates with consecutive seeds in one call. Include predicted frames by
    default so an explorer can compare them with observed execution.
    """
    positive_int(num_candidates, "num_candidates")
    response = client.infer(
        observation,
        task_description,
        seed=int(base_seed),
        num_queries=int(num_candidates),
        num_denoising_steps_action=config.num_denoising_steps_action,
        return_future_images=bool(return_future_images),
        request_id=request_id,
    )
    seeds, actions, values = validate_candidate_response(
        response,
        request_id=request_id,
        base_seed=int(base_seed),
        num_candidates=int(num_candidates),
        chunk_size=config.chunk_size,
        action_dim=int(getattr(config, "action_dim", 7)),
    )
    future = (
        future_images_to_frames(getattr(response, "future_images", None))
        if return_future_images
        else None
    )
    return CandidateBatch(seeds=seeds, actions=actions, values=values, future_images=future)


__all__ = [
    "CandidateBatch",
    "CosmosCallConfig",
    "PolicyClient",
    "future_images_to_frames",
    "request_candidates",
    "select_best_index",
    "validate_candidate_response",
]
