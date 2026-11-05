"""Resolve LeRobot v3 camera frames using episode video offsets, without Torch."""

import io
import json
from pathlib import Path


def contained_file(directory, path):
    path = Path(path)
    if path.is_symlink() or not path.resolve().is_relative_to(directory):
        raise ValueError("Robot dataset file leaves its dataset")
    return path


def dataset_info(directory):
    return json.loads(contained_file(directory, directory / "meta/info.json").read_text())


def video_image(directory, info, feature, row):
    import av
    import pyarrow.parquet as pq

    matches = []
    for path in sorted((directory / "meta/episodes").rglob("*.parquet")):
        table = pq.read_table(
            contained_file(directory, path), filters=[("episode_index", "=", row["episode_index"])]
        )
        matches.extend(table.to_pylist())
    if len(matches) != 1:
        raise ValueError("Robot episode video metadata is missing or duplicated")
    episode = matches[0]
    prefix = f"videos/{feature}/"
    timestamp = float(episode[prefix + "from_timestamp"]) + float(row["timestamp"])
    end = float(episode[prefix + "to_timestamp"])
    if not 0 <= timestamp < end:
        raise ValueError("Robot frame timestamp leaves its video episode")
    relative = info["video_path"].format(
        video_key=feature,
        chunk_index=episode[prefix + "chunk_index"],
        file_index=episode[prefix + "file_index"],
    )
    path = contained_file(directory, directory / relative)
    with av.open(str(path)) as container:
        stream = container.streams.video[0]
        # Seek to the preceding keyframe, then decode in presentation order.
        container.seek(int(timestamp / stream.time_base), stream=stream, backward=True)
        tolerance = 0.5 / info["fps"]
        for frame in container.decode(stream):
            if frame.time is None or float(frame.time) < timestamp - tolerance:
                continue
            if abs(float(frame.time) - timestamp) > tolerance:
                break
            image = frame.to_image()
            buffer = io.BytesIO()
            image.save(buffer, format="PNG")
            return {"bytes": buffer.getvalue(), "path": None}
    raise ValueError("Robot video frame is missing at its control timestamp")
