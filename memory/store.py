"""Resolve the upstream TRAIN bundle; upstream performs full source validation."""

import json
from pathlib import Path


def reference_directory(config, profile: dict) -> Path | None:
    if config.shots == 0:
        return None
    setting = json.loads((config.source_root / profile["reference_setting"]).read_text())
    records = [row for row in setting["one_shot_references"] if row["task"] == config.task]
    if len(records) != 1:
        raise ValueError(
            f"No published one-shot reference setting for {config.task}; use a supported task"
        )
    horizon = records[0]["reference_horizon"]
    chunks = profile["train_chunk_count"]
    return (
        config.data_root
        / "runtime-data"
        / config.task
        / f"reference_1shot_train{chunks}_endpoint_h{horizon}"
    )
