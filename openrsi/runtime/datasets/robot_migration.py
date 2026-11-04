"""Upgrade OpenRSI's single-episode LeRobot segments inside disposable staging."""

import io
import json
import shutil
import tempfile
from copy import deepcopy
from pathlib import Path

import numpy as np

from openrsi.runtime.datasets.robot import (
    ROBOT_FORMAT,
    remove_empty_image_directories,
    validate_videos,
    video_encoder,
)


def upgrade_robot(root, record):
    """Preserve numeric rows and segment identity; replace only embedded RGB storage."""
    import pyarrow as pa
    import pyarrow.parquet as pq
    from lerobot.datasets.lerobot_dataset import LeRobotDataset
    from lerobot.utils.constants import DEFAULT_FEATURES
    from PIL import Image

    root = Path(root).resolve()
    directory = (root / record["path"]).resolve()
    if not directory.is_relative_to(root / "robot"):
        raise ValueError("Robot dataset reference leaves its experiment")
    if record.get("format") == ROBOT_FORMAT:
        remove_empty_image_directories(directory)
        return record
    info = json.loads((directory / "meta/info.json").read_text())
    features = deepcopy(info["features"])
    images = [k for k, f in features.items() if f["dtype"] == "image"]
    if not images:
        record.update(
            format=ROBOT_FORMAT,
            image_storage="mp4_h264"
            if any(f["dtype"] == "video" for f in features.values())
            else "none",
        )
        remove_empty_image_directories(directory)
        return record
    if info["total_episodes"] != 1 or any(f["dtype"] == "video" for f in features.values()):
        raise ValueError("Image upgrade requires an OpenRSI single-episode image segment")
    numeric = [k for k in features if k not in images]
    paths = sorted((directory / "data").rglob("*.parquet"))
    before = pa.concat_tables([pq.read_table(p, columns=numeric) for p in paths])
    tasks = {
        r["task_index"]: r["task"]
        for r in pq.read_table(directory / "meta/tasks.parquet").to_pylist()
    }
    for key in DEFAULT_FEATURES:
        features.pop(key, None)
    for key in images:
        features[key]["dtype"] = "video"
    with tempfile.TemporaryDirectory(prefix=".video-upgrade-", dir=directory.parent) as temporary:
        destination = Path(temporary) / "dataset"
        writer = LeRobotDataset.create(
            "openrsi/video-upgrade",
            root=destination,
            features=features,
            fps=info["fps"],
            robot_type=info.get("robot_type"),
            use_videos=True,
            video_backend="pyav",
            rgb_encoder=video_encoder(),
        )
        try:
            for path in paths:
                for batch in pq.ParquetFile(path).iter_batches(batch_size=16):
                    for row in batch.to_pylist():
                        frame = {"task": tasks[row["task_index"]]}
                        for key, spec in features.items():
                            if key in images:
                                data = row[key].get("bytes")
                                if data is None:
                                    raise ValueError("Robot image upgrade requires embedded bytes")
                                with Image.open(io.BytesIO(data)) as image:
                                    frame[key] = np.asarray(image.convert("RGB"))
                            else:
                                frame[key] = np.asarray(row[key], dtype=spec["dtype"]).reshape(
                                    spec["shape"]
                                )
                        writer.add_frame(frame)
            writer.save_episode()
        finally:
            writer.finalize()
        after = pa.concat_tables(
            [
                pq.read_table(p, columns=numeric)
                for p in sorted((destination / "data").rglob("*.parquet"))
            ]
        )
        if not before.equals(after):
            raise ValueError("Robot numeric rows changed during video upgrade")
        restored = LeRobotDataset("openrsi/video-upgrade", root=destination, video_backend="pyav")
        validate_videos(restored)
        remove_empty_image_directories(destination)
        shutil.rmtree(directory)
        destination.rename(directory)
    return {**record, "format": ROBOT_FORMAT, "image_storage": "mp4_h264"}
