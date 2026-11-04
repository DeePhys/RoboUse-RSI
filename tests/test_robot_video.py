"""Official v3 video storage, episode offsets and embedded-image upgrades."""

import io
import json

import numpy as np
import pytest
from PIL import Image

from openrsi.analysis.training_records import dataset_cell
from openrsi.runtime.datasets.robot import ROBOT_FORMAT, video_encoder
from openrsi.runtime.datasets.robot_migration import upgrade_robot


def make_dataset(directory, *, videos, episodes=1):
    from lerobot.datasets.lerobot_dataset import LeRobotDataset

    dataset = LeRobotDataset.create(
        "openrsi/test-video",
        root=directory,
        fps=25,
        use_videos=videos,
        video_backend="pyav",
        rgb_encoder=video_encoder(),
        features={
            "observation.state": {"dtype": "float32", "shape": (2,), "names": ["x", "y"]},
            "action": {"dtype": "float32", "shape": (1,), "names": ["x"]},
            "openrsi.control_step": {"dtype": "int64", "shape": (1,), "names": ["step"]},
            "observation.images.front": {
                "dtype": "video" if videos else "image",
                "shape": (8, 8, 3),
                "names": ["height", "width", "channel"],
            },
        },
    )
    try:
        for episode in range(episodes):
            for i in range(3):
                dataset.add_frame(
                    {
                        "observation.state": np.array([episode, i], dtype=np.float32),
                        "action": np.array([i / 10], dtype=np.float32),
                        "openrsi.control_step": np.array([25 + i], dtype=np.int64),
                        "observation.images.front": np.full(
                            (8, 8, 3), 20 + episode * 100 + i * 30, dtype=np.uint8
                        ),
                        "task": f"task-{episode}",
                    }
                )
            dataset.save_episode()
    finally:
        dataset.finalize()


def test_video_reader_uses_episode_offset_and_keeps_camera_alignment(tmp_path):
    directory = tmp_path / "robot/segment_000"
    make_dataset(directory, videos=True, episodes=2)
    for i in range(6):
        ref = {"robot_ref": "robot/segment_000", "frame": i, "feature": "observation.images.front"}
        value = dataset_cell(tmp_path, ref)
        pixels = np.asarray(Image.open(io.BytesIO(value["bytes"])))
        np.testing.assert_allclose(pixels, 20 + i // 3 * 100 + i % 3 * 30, atol=2)
        assert dataset_cell(tmp_path, {**ref, "feature": "timestamp"}) == pytest.approx(i % 3 / 25)
    # A metadata video path must never permit serving files outside the dataset.
    path = directory / "meta/info.json"
    info = json.loads(path.read_text())
    info["video_path"] = "../../outside.mp4"
    path.write_text(json.dumps(info))
    with pytest.raises(ValueError, match="leaves"):
        dataset_cell(tmp_path, ref)


def test_image_upgrade_preserves_all_numeric_rows_without_raw_interactions(tmp_path):
    import pyarrow.parquet as pq

    directory = tmp_path / "robot/segment_000"
    make_dataset(directory, videos=False)
    old = pq.read_table(directory / "data/chunk-000/file-000.parquet")
    numeric = [key for key in old.column_names if key != "observation.images.front"]
    record = {"path": "robot/segment_000", "frames": 3, "source_event_sequences": [10, 20, 30]}
    updated = upgrade_robot(tmp_path, record)
    assert updated["format"] == ROBOT_FORMAT and updated["image_storage"] == "mp4_h264"
    assert updated["source_event_sequences"] == [10, 20, 30]
    assert old.select(numeric).equals(pq.read_table(directory / "data/chunk-000/file-000.parquet"))
    assert not (directory / "images").exists()
    assert len(list((directory / "videos").rglob("*.mp4"))) == 1
    for i in range(3):
        value = dataset_cell(
            tmp_path,
            {"robot_ref": updated["path"], "frame": i, "feature": "observation.images.front"},
        )
        np.testing.assert_allclose(
            np.asarray(Image.open(io.BytesIO(value["bytes"]))), 20 + 30 * i, atol=2
        )
    before = {p: p.read_bytes() for p in directory.rglob("*") if p.is_file()}
    assert upgrade_robot(tmp_path, updated) == updated
    assert before == {p: p.read_bytes() for p in before}
