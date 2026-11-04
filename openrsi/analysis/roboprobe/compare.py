# Adapted from RoboProbe (Apache-2.0); see licenses/RoboProbe-Apache-2.0.txt.
"""Compare reproduced RoboDojo success rates against the published leaderboard numbers.

Reads the per-task `_result.json` files the simulator writes and aggregates them the same
way `scripts/internal/summarize_result.py` does, so the numbers are directly comparable to
the leaderboard:

  - `X` and `X_random` are one reported task; the first 25 episodes of each are merged.
  - Every other task contributes its first 50 scored episodes. Unstable layouts are
    replaced by buffer ids (≥ 50); holes in layout 0–49 do not shrink the cell.
    42 cells × 50 = 2100. Do not drop a cell for missing 0–49 ids, and do not
    average only the tasks whose 0–49 range is contiguous.
  - Each capability dimension is averaged independently, then the five dimensions are
    equally weighted for the leaderboard Average.
  - A reported task counts only once its full episode budget is present, so a partial run
    lowers coverage instead of silently lowering the score.

Use through openrsi analysis roboprobe compare.
"""

from __future__ import annotations

import json
import re
from pathlib import Path

from .discovery import discover_attempts

# Overall simulation success rate published for these checkpoints.
OFFICIAL_SR = {
    "Pi_05": 6.91,
    "G05": 14.88,
    "Xiaomi_Robotics_1": 13.93,
}

DIMENSIONS = {
    "Generalization": [
        "stack_bowls",
        "push_T",
        "pack_objects_into_box",
        "fold_clothes",
        "hang_mugs",
        "sweep_blocks",
        "pour_liquid_into_cup",
        "make_toast",
        "arrange_largest_number",
        "sort_nesting_dolls_by_size",
        "store_laptop_and_headphones",
        "stack_blocks",
    ],
    "Precision": [
        "fasten_screws",
        "plug_in_charger",
        "insert_tubes",
        "pour_balls_into_vase",
        "play_Xylophone",
        "deposit_coin",
        "insert_key",
        "build_tower",
    ],
    "Long-Horizon": [
        "put_bottles_into_dustbin",
        "fill_pen_holder",
        "classify_objects",
        "play_tic_tac_toe",
        "fill_egg_holder",
        "organize_table",
        "make_kong",
        "play_stacking_toy",
    ],
    "Memory": [
        "cover_blocks",
        "match_and_pick_from_conveyor",
        "swap_blocks",
        "swap_T",
        "press_by_number",
        "imitate_sorting_sequence",
    ],
    "Open": [
        "align_blocks",
        "general_pickup",
        "stack_blocks_by_language",
        "solve_equation",
        "classify_objects_by_language",
        "pick_from_conveyor_by_image",
        "store_tools_in_toolbox",
        "pour_by_language",
    ],
}

SEED_RE = re.compile(r"^(\d+)(?:_|$)")
EPISODES_PAIRED = 25
EPISODES_STANDALONE = 50
OFFICIAL_CELLS = 42


def latest_result(run_dir: Path) -> Path | None:
    """The summarizer only reads the newest timestamp dir that actually has a result."""
    stamps = sorted(
        (d for d in run_dir.iterdir() if (d / "_result.json").is_file()),
        key=lambda d: d.name,
    )
    return stamps[-1] / "_result.json" if stamps else None


def load_entries(path: Path) -> list[tuple[bool, float]]:
    with open(path) as fh:
        data = json.load(fh)
    details = data.get("details") or {}
    ordered = sorted(details.items(), key=lambda kv: int(kv[0]))
    return [(bool(v.get("success")), float(v.get("score", 0.0))) for _, v in ordered]


def collect(root: Path, bench: str, embodiment: str, seed: int) -> dict[str, dict[str, list]]:
    """Newest distinct scored layouts, retaining native planner conditions.

    ``root`` may be a legacy result directory/benchmark checkout or a native
    OpenRSI case/batch. Retries replace older attempts at the same layout.
    """
    results_root = root / "eval_result" / bench
    if not results_root.is_dir():
        results_root = root
    attempts, _warnings = discover_attempts(results_root, [])
    latest = {}
    for attempt in sorted(attempts, key=lambda item: item.finished_at, reverse=True):
        seed_dir = attempt.video_dir.parent
        match = SEED_RE.match(seed_dir.name)
        if match is None or int(match.group(1)) != seed or seed_dir.parent.name != embodiment:
            continue
        latest.setdefault((attempt.policy_name, attempt.task, attempt.layout_id), attempt)
    out: dict[str, dict[str, list]] = {}
    for (policy, task, _layout), attempt in sorted(latest.items()):
        out.setdefault(policy, {}).setdefault(task, []).append(
            (bool(attempt.success), float(attempt.score or 0.0))
        )
    return out


def canonical_tasks(root: Path) -> set[str]:
    """Every task the benchmark can run, from the task modules in the RoboDojo checkout."""
    task_dir = root / "task" / "RoboDojo" / "tasks"
    if not task_dir.is_dir():
        return set()
    return {p.stem for p in task_dir.glob("*.py") if not p.stem.startswith("_")}


def reported_tasks(
    tasks: dict[str, list], canonical: set[str]
) -> tuple[dict[str, list], list[str]]:
    """Merge X/X_random pairs; return complete reported tasks and the incomplete names.

    Pairing comes from the canonical task set, not from what happens to be on disk: a base
    whose `_random` sibling has not run yet is incomplete, not a 50-episode standalone.
    """
    universe = canonical or set(tasks)
    complete: dict[str, list] = {}
    incomplete: list[str] = []
    for base in sorted(t for t in universe if not t.endswith("_random")):
        rnd = f"{base}_random"
        if rnd in universe:
            first = tasks.get(base, [])[:EPISODES_PAIRED]
            second = tasks.get(rnd, [])[:EPISODES_PAIRED]
            if len(first) == EPISODES_PAIRED and len(second) == EPISODES_PAIRED:
                complete[base] = first + second
                continue
        else:
            entries = tasks.get(base, [])[:EPISODES_STANDALONE]
            if len(entries) == EPISODES_STANDALONE:
                complete[base] = entries
                continue
        incomplete.append(base)
    return complete, incomplete


def entry_metrics(entries: list[tuple[bool, float]]) -> dict[str, float | int]:
    successes = sum(1 for success, _ in entries if success)
    count = len(entries)
    return {
        "tasks": 0,
        "episodes": count,
        "successes": successes,
        "success_rate": successes / count * 100 if count else float("nan"),
        "score": sum(score for _, score in entries) / count * 100 if count else float("nan"),
    }


def aggregate_official_metrics(
    complete: dict[str, list[tuple[bool, float]]],
    dimensions: dict[str, list[str]] = DIMENSIONS,
) -> dict[str, dict[str, float | int]]:
    """Aggregate tasks with the leaderboard's equal weighting across dimensions."""
    metrics = {}
    for dimension, tasks in dimensions.items():
        available = [task for task in tasks if task in complete]
        entries = [entry for task in available for entry in complete[task]]
        if not entries:
            continue
        metric = entry_metrics(entries)
        metric["tasks"] = len(available)
        metrics[dimension] = metric

    all_entries = [entry for entries in complete.values() for entry in entries]
    micro = entry_metrics(all_entries)
    micro["tasks"] = len(complete)
    metrics["micro"] = micro

    dimensions_present = [metrics[name] for name in dimensions if name in metrics]
    metrics["average"] = {
        "dimensions": len(dimensions_present),
        "success_rate": sum(m["success_rate"] for m in dimensions_present) / len(dimensions_present)
        if dimensions_present
        else float("nan"),
        "score": sum(m["score"] for m in dimensions_present) / len(dimensions_present)
        if dimensions_present
        else float("nan"),
    }
    return metrics


def aggregate_generalization_halves(
    raw_tasks: dict[str, list[tuple[bool, float]]],
    generalization_tasks: list[str] = DIMENSIONS["Generalization"],
) -> dict[str, dict[str, float | int]]:
    """Report the leaderboard's Gen-Std and Gen-Rand diagnostic splits."""
    halves = {}
    for name, suffix in (("standard", ""), ("random", "_random")):
        available = [
            f"{task}{suffix}" for task in generalization_tasks if f"{task}{suffix}" in raw_tasks
        ]
        entries = [entry for task in available for entry in raw_tasks[task][:EPISODES_PAIRED]]
        metric = entry_metrics(entries)
        metric["tasks"] = len(available)
        halves[name] = metric
    return halves


def build_comparison(
    per_policy: dict[str, dict[str, list]],
    canonical: set[str] | None = None,
) -> dict:
    """Compare complete cells and expose coverage separately from official deltas."""
    if canonical is None:
        canonical = {task for tasks in DIMENSIONS.values() for task in tasks}
        canonical.update(f"{task}_random" for task in DIMENSIONS["Generalization"])
    report = {}
    for policy, raw in sorted(per_policy.items()):
        complete, incomplete = reported_tasks(raw, canonical)
        metrics = aggregate_official_metrics(complete)
        official = OFFICIAL_SR.get(policy)
        table_complete = len(complete) == OFFICIAL_CELLS and all(
            task in complete for tasks in DIMENSIONS.values() for task in tasks
        )
        report[policy] = {
            "reported_tasks_complete": len(complete),
            "episodes": metrics["micro"]["episodes"],
            "success_rate": metrics["average"]["success_rate"],
            "score": metrics["average"]["score"],
            "dimension_metrics": {name: metrics[name] for name in DIMENSIONS if name in metrics},
            "generalization_halves": aggregate_generalization_halves(raw),
            "micro_success_rate": metrics["micro"]["success_rate"],
            "micro_score": metrics["micro"]["score"],
            "official_success_rate": official,
            "table_complete": table_complete,
            "delta": metrics["average"]["success_rate"] - official
            if table_complete and official is not None
            else None,
            "incomplete_tasks": incomplete,
            "in_progress_episodes": sum(len(entries) for entries in raw.values()),
            "in_progress_successes": sum(
                bool(success) for entries in raw.values() for success, _ in entries
            ),
            "per_task": {task: entry_metrics(entries) for task, entries in sorted(raw.items())},
        }
    return report
