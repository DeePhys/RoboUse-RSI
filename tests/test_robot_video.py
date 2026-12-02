"""Official v3 video storage and episode offsets."""

import io
import json

import numpy as np
import pytest
from PIL import Image

from robouse_rsi.evaluation.records.training_records import dataset_cell
from robouse_rsi.runtime.datasets.robot import video_encoder


def make_dataset(directory, *, videos, episodes=1):
    from lerobot.datasets.lerobot_dataset import LeRobotDataset

    dataset = LeRobotDataset.create(
        "robouse_rsi/test-video",
        root=directory,
        fps=25,
        use_videos=videos,
        video_backend="pyav",
        rgb_encoder=video_encoder(),
        features={
            "observation.state": {"dtype": "float32", "shape": (2,), "names": ["x", "y"]},
            "action": {"dtype": "float32", "shape": (1,), "names": ["x"]},
            "robouse_rsi.control_step": {"dtype": "int64", "shape": (1,), "names": ["step"]},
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
                        "robouse_rsi.control_step": np.array([25 + i], dtype=np.int64),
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
