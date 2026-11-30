"""All methods share benchmark-camera previews and actual control timing."""

import json

import imageio_ffmpeg
import numpy as np
import pytest

from robouse_rsi.evaluation.records.live import LiveExperiments
from robouse_rsi.runtime.recording import ExperimentRecorder


def observation(step):
    # Deliberately shuffled: method/dict ordering must not change the layout.
    colors = {"right_hand": (0, 0, 230), "overview": (230, 0, 0), "left_hand": (0, 230, 0)}
    return {
        "step": step,
        "images": {
            name: np.full((32, 32, 3), color, dtype=np.uint8) for name, color in colors.items()
        },
    }


def record(root, method, *, fps=25):
    run = ExperimentRecorder(root, {"benchmark": "robodojo", "task": "pickup", "method": method})
    ep = run.episode()
    ep.call("benchmark", "observe", lambda: observation(100), {})
    ep.event(
        "benchmark",
        "robot.transition",
        data={
            "observation": observation(0),
            "next_observation": observation(1),
            "action": {"joint": [0.1]},
            "fps": fps,
        },
    )
    ep.finish("completed", verdict={"success": True})
    run.finish("completed")
    run.close()
    return run


def test_methods_share_camera_order_control_frequency_and_terminal_frame(tmp_path, monkeypatch):
    monkeypatch.setenv("ROBOUSE_RSI_RECORDING_PRIMARY", "interactions")
    mappings = []
    for method in ("icl", "motion-eef", "supervised-policy"):
        run = record(tmp_path / method, method)
        mapping = json.loads((run.root / "media/episode_000/frames.json").read_text())
        assert mapping["cameras"] == ["overview", "left_hand", "right_hand"]
        assert mapping["fps"] == 25
        assert mapping["timebase"] == "recorded_control_steps_not_wall_clock"
        assert [f["control_step"] for f in mapping["frames"]] == [0, 1]
        assert mapping["includes_terminal_observation"]
        mappings.append(mapping)
        files = LiveExperiments(run.root).media(".")
        assert len(files) == 1 and files[0]["cameras"] == mapping["cameras"]
        assert files[0]["episode"] == "episode_000"
        assert files[0]["frame_map"] == "media/episode_000/frames.json"
        reader = imageio_ffmpeg.read_frames(str(run.root / files[0]["path"]), pix_fmt="rgb24")
        try:
            metadata = next(reader)
            assert metadata["size"] == (960, 256) and metadata["fps"] == 25
            decoded = list(reader)
            assert len(decoded) == 2
            frame = np.frombuffer(decoded[0], dtype=np.uint8).reshape(256, 960, 3)
            for index, color in enumerate(((230, 0, 0), (0, 230, 0), (0, 0, 230))):
                assert np.allclose(frame[30, index * 320 + 10], color, atol=12)
        finally:
            reader.close()
    assert mappings[0] == mappings[1] == mappings[2]


def test_missing_control_frequency_is_reported_without_inventing_fps(tmp_path, monkeypatch):
    monkeypatch.setenv("ROBOUSE_RSI_RECORDING_PRIMARY", "interactions")
    with pytest.warns(RuntimeWarning, match="recorded control frequency"):
        run = record(tmp_path / "run", "motion-eef", fps=None)
    manifest = json.loads((run.root / "manifest.json").read_text())
    assert manifest["recording"]["media_export"]["status"] == "error"
    assert not (run.root / "media/episode_000/trajectory.mp4").exists()
    assert json.loads((run.root / "result.json").read_text())["task"]["success"] is True


def test_montage_is_default_while_training_stream_remains_accessible(tmp_path, monkeypatch):
    monkeypatch.setenv("ROBOUSE_RSI_RECORDING_PRIMARY", "interactions")
    run = record(tmp_path / "run", "motion-eef")
    relative = (
        "robot/episode_000/segment_000/videos/observation.images.overview/chunk-000/file-000.mp4"
    )
    stream = tmp_path / "collection/sources/source" / relative
    stream.parent.mkdir(parents=True)
    stream.write_bytes(b"original-camera-stream")
    path = run.root / "manifest.json"
    manifest = json.loads(path.read_text())
    manifest["dataset_store"] = {"root": str(tmp_path / "collection"), "source": "source"}
    manifest["datasets"] = {"episode_000": {"robot": [{"path": "robot/episode_000/segment_000"}]}}
    path.write_text(json.dumps(manifest))
    store = LiveExperiments(run.root)
    assert [f["path"] for f in store.media(".")] == ["media/episode_000/trajectory.mp4"]
    assert store.attachment(".", "datasets/" + relative).read_bytes() == b"original-camera-stream"


def test_legacy_video_keeps_episode_without_camera_or_frame_metadata(tmp_path):
    run = ExperimentRecorder(tmp_path / "run", {"task": "legacy_video"})
    try:
        episode = run.episode()
        video = run.root / "media" / episode.episode_id / "trajectory.mp4"
        video.parent.mkdir(parents=True)
        video.write_bytes(b"legacy-video")
        files = LiveExperiments(run.root).media(".")
        assert files == [
            {
                "path": "media/episode_000/trajectory.mp4",
                "bytes": len(b"legacy-video"),
                "episode": "episode_000",
            }
        ]
    finally:
        run.close()
