from __future__ import annotations

import json
from collections.abc import Iterator, Mapping
from dataclasses import dataclass, replace
from pathlib import Path
from typing import Any

import numpy as np

from robouse_rsi.integrations.benchmarks.observations.targets import (
    target_object_name,
    target_object_xyz,
)


@dataclass(frozen=True)
class RestoredAnchor:
    """What the service needs after a successful restore."""

    anchor_id: str
    task: str
    task_description: str
    object_name: str | None
    state_sha256: str
    query_timestep: int
    policy_observation: Mapping[str, np.ndarray]


def read_anchor_records(path: Path | str) -> Iterator[dict[str, Any]]:
    """Yield the anchor records of one ``anchors.jsonl``.

    Each non-empty line contains one JSON object.
    """
    path = Path(path)
    with path.open() as stream:
        for line_number, line in enumerate(stream, 1):
            line = line.strip()
            if not line:
                continue
            try:
                yield json.loads(line)
            except json.JSONDecodeError as exc:
                raise ValueError(f"invalid JSON at {path}:{line_number}") from exc


def find_anchor(path: Path | str, anchor_id: str) -> dict[str, Any]:
    for record in read_anchor_records(path):
        if str(record.get("anchor_id")) == str(anchor_id):
            return record
    raise KeyError(f"anchor_id {anchor_id!r} not found in {path}")


def anchor_task_description(anchor: Mapping[str, Any]) -> str:
    """Prefer the language instruction over the environment's task class name."""
    return str(anchor.get("task_description") or anchor.get("task_text") or anchor.get("task"))


def load_frozen_observation(anchor: Mapping[str, Any]) -> dict[str, np.ndarray]:
    """The anchor's pre-branch observation, from its npz ``pre_*`` arrays."""
    from robouse_rsi.evaluation.recovery.replay import frozen_observation_from_arrays

    with np.load(anchor["arrays_file"]) as npz:
        return frozen_observation_from_arrays(npz)


def build_env(anchor: Mapping[str, Any], *, run_id: str, output_dir: Path) -> tuple[Any, Any]:
    """Rebuild the anchor's scene and verify its recorded layout/style pair."""

    from robouse_rsi.evaluation.recovery.replay import (
        build_env_and_cfg,
        check_layout_style_match,
    )
    from robouse_rsi.evaluation.runners.branching import create_robocasa_env

    env, cfg = build_env_and_cfg(anchor, run_id=run_id, output_dir=Path(output_dir))
    match = check_layout_style_match(anchor, cfg)

    if not match["matches"]:
        # Some older anchors used a different layout-selection strategy. Pin the
        # recorded pair; restore() still verifies the state hash and policy input.
        try:
            env.close()
        except Exception:
            pass
        pinned = f"[({int(anchor['layout_id'])}, {int(anchor['style_id'])})]"
        cfg = replace(cfg, layout_and_style_ids=pinned)
        env = create_robocasa_env(cfg, seed=cfg.seed, episode_idx=int(anchor["episode_index"]))
        match = check_layout_style_match(anchor, cfg)
        if not match["matches"]:
            try:
                env.close()
            except Exception:
                pass
            raise RuntimeError(
                f"layout/style still mismatched after pinning the anchor's own "
                f"recorded pair for {anchor.get('anchor_id')}: {match}"
            )
    return env, cfg


def restore(
    env: Any,
    cfg: Any,
    anchor: Mapping[str, Any],
    *,
    frozen_observation: Mapping[str, np.ndarray] | None = None,
) -> RestoredAnchor:
    """Restore a failure snapshot, rejecting state-hash or policy-input mismatches.

    Restore before each paired attempt because every rollout mutates the scene.
    """
    from robouse_rsi.evaluation.recovery.replay import restore_anchor
    from robouse_rsi.integrations.benchmarks.state.robocasa import load_snapshot

    if frozen_observation is None:
        frozen_observation = load_frozen_observation(anchor)
    snapshot_dir = Path(anchor["snapshot_dir"])
    policy_observation = restore_anchor(
        env, snapshot_dir, frozen_observation, flip_images=cfg.flip_images
    )
    snapshot = load_snapshot(snapshot_dir, env)
    return RestoredAnchor(
        anchor_id=str(anchor.get("anchor_id")),
        task=str(anchor.get("task")),
        task_description=anchor_task_description(anchor),
        object_name=target_object_name(env, anchor),
        state_sha256=str(snapshot.state_sha256),
        query_timestep=int(anchor.get("query_timestep", 0)),
        policy_observation=policy_observation,
    )


__all__ = [
    "RestoredAnchor",
    "anchor_task_description",
    "build_env",
    "find_anchor",
    "load_frozen_observation",
    "read_anchor_records",
    "restore",
    "target_object_name",
    "target_object_xyz",
]
