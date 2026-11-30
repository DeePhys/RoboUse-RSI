# Adapted from RoboProbe (Apache-2.0); see THIRD_PARTY_NOTICES.md#roboprobe.
"""Offline subset scores; incomplete dimensions never receive an overall score."""

from collections import defaultdict
from collections.abc import Sequence
from typing import Any

from robouse_rsi.config.motion_batch import DIMENSIONS


def summarize(rows: Sequence[dict[str, Any]]) -> dict[str, Any]:
    by_dimension: dict[str, list[float]] = defaultdict(list)
    tasks: list[dict[str, Any]] = []
    for row in rows:
        task = str(row["task"])
        dimension = str(row["dimension"])
        episodes = int(row["episodes"])
        successes = int(row["successes"])
        if dimension not in DIMENSIONS:
            raise ValueError(f"task {task!r} has unknown dimension {dimension!r}")
        if episodes <= 0 or not 0 <= successes <= episodes:
            raise ValueError(f"invalid counts for task {task!r}")
        rate = successes / episodes
        by_dimension[dimension].append(rate)
        tasks.append(
            {
                "task": task,
                "dimension": dimension,
                "episodes": episodes,
                "successes": successes,
                "success_rate": rate,
            }
        )

    dimension_rates = {
        dimension: sum(rates) / len(rates) for dimension, rates in by_dimension.items()
    }
    missing = [dimension for dimension in DIMENSIONS if dimension not in dimension_rates]
    lite_average = (
        sum(dimension_rates[dimension] for dimension in DIMENSIONS) / len(DIMENSIONS)
        if not missing
        else None
    )
    return {
        "schema_version": "robodojo-lite-results/v0",
        "tasks": tasks,
        "dimension_success_rates": dimension_rates,
        "missing_dimensions": missing,
        "lite_average": lite_average,
        "score_note": (
            "Five dimensions equally weighted."
            if lite_average is not None
            else "No total score: the submitted subset does not cover all five dimensions."
        ),
        "official_robodojo_2100": False,
    }
