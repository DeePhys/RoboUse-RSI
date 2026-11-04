# Adapted from RoboProbe (Apache-2.0); see licenses/RoboProbe-Apache-2.0.txt.
"""Decide which missing layouts a free GPU can fill right now.

A live shard still owns every layout in its assigned range that it has not
already passed. Layouts it skipped as unstable sit behind the highest
completed id, so they are fillable on another GPU without racing the shard.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Iterable


def skipped_and_pending(
    assigned: Iterable[int], completed: Iterable[int]
) -> tuple[set[int], set[int]]:
    assigned_set = set(assigned)
    completed_set = set(completed)
    highest = max(completed_set) if completed_set else None
    skipped: set[int] = set()
    pending: set[int] = set()
    for layout_id in assigned_set:
        if layout_id in completed_set:
            continue
        if highest is not None and layout_id < highest:
            skipped.add(layout_id)
        else:
            pending.add(layout_id)
    return skipped, pending


def resume_completed(result_root: Path, run_id: str) -> list[int]:
    path = result_root / f"_resume_{run_id}.json"
    if not path.is_file():
        candidates = sorted(result_root.glob(f"_resume_{run_id}_*.json"))
        if not candidates:
            return []
        path = candidates[-1]
    data = json.loads(path.read_text(encoding="utf-8"))
    return [int(item) for item in data.get("completed_layout_ids", [])]


def merge_evaluated(result_root: Path, run_globs: list[str]) -> set[int]:
    evaluated: set[int] = set()
    for pattern in run_globs:
        for run_dir in result_root.glob(pattern):
            if not run_dir.is_dir():
                continue
            result_path = run_dir / "_result.json"
            resume_path = result_root / f"_resume_{run_dir.name}.json"
            path = result_path if result_path.is_file() else resume_path
            if not path.is_file():
                continue
            payload = json.loads(path.read_text(encoding="utf-8"))
            details = payload.get("details", {})
            evaluated.update(int(item) for item in payload.get("completed_layout_ids", []))
            for detail in details.values():
                if isinstance(detail, dict) and detail.get("layout_id") is not None:
                    evaluated.add(int(detail["layout_id"]))
    return evaluated


def plan(
    *,
    result_root: Path,
    layout_total: int,
    run_globs: list[str],
    live_shards: list[dict],
    live_fills: set[int],
    occupied: set[int],
    gpu_ids: list[int],
) -> dict:
    evaluated = merge_evaluated(result_root, run_globs)
    missing = [i for i in range(layout_total) if i not in evaluated]
    pending: set[int] = set()
    skipped: set[int] = set()
    live_shards = [dict(shard) for shard in live_shards]
    for shard in live_shards:
        completed = resume_completed(result_root, shard["run_id"])
        shard_skipped, shard_pending = skipped_and_pending(
            range(shard["first"], shard["last"] + 1), completed
        )
        shard["completed"] = completed
        shard["skipped"] = sorted(shard_skipped)
        shard["pending"] = sorted(shard_pending)
        pending.update(shard_pending)
        skipped.update(shard_skipped)
    fillable = [
        layout_id
        for layout_id in missing
        if layout_id not in pending and layout_id not in live_fills
    ]
    free_gpus = [gpu for gpu in gpu_ids if gpu not in occupied]
    assignments = []
    for gpu, layout_id in zip(free_gpus, fillable):
        assignments.append({"gpu": gpu, "layout_id": layout_id})
    return {
        "evaluated": sorted(evaluated),
        "missing": missing,
        "live_pending": sorted(pending),
        "live_skipped": sorted(skipped),
        "live_fills": sorted(live_fills),
        "fillable": fillable,
        "occupied_gpus": sorted(occupied),
        "free_gpus": free_gpus,
        "assignments": assignments,
        "live_shards": live_shards,
    }
