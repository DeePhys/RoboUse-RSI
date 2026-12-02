"""Finalize method-independent previews from the benchmark recording boundary."""

import json
import shutil
from pathlib import Path

from robouse_rsi.utils.io.json import atomic_json


def finalize_media(root):
    from robouse_rsi.evaluation.records.episode_video import write_recorded_video

    root = Path(root).resolve()
    manifest = json.loads((root / "manifest.json").read_text())
    exported = dict(manifest.get("media", {}))
    for episode in manifest["episodes"]:
        directory = (root / "media" / episode).resolve()
        if not directory.is_relative_to(root / "media"):
            raise ValueError("Episode video leaves its media directory")
        mapping = write_recorded_video(root, episode, directory / "trajectory.mp4")
        if mapping is None:
            continue
        atomic_json(directory / "frames.json", mapping)
        exported[episode] = {
            "video": (directory / "trajectory.mp4").relative_to(root).as_posix(),
            "frames": (directory / "frames.json").relative_to(root).as_posix(),
            "cameras": mapping["cameras"],
            "fps": mapping["fps"],
            "layout": mapping["layout"],
            "source": mapping["timebase"],
        }
    manifest["media"] = exported
    manifest["recording"]["media_export"] = {"status": "exported" if exported else "no_frames"}
    atomic_json(root / "manifest.json", manifest)
    return exported


def collect_native_video(episode, source):
    """Copy a finalized native preview; never invent a frame/control-step mapping."""
    source = Path(source).resolve()
    videos = [
        p
        for p in sorted(source.rglob("*.mp4"))
        if ".tmp." not in p.name and not p.is_relative_to(episode.experiment.root / "media")
    ]
    if not videos:
        return
    selected = next((p for p in videos if "cam_head" in p.name), videos[0])
    directory = episode.experiment.root / "media" / episode.episode_id
    directory.mkdir(parents=True, exist_ok=True)
    target = directory / "native-preview.mp4"
    shutil.copyfile(selected, target)
    atomic_json(
        directory / "frames.json",
        {
            "timebase": "native_video",
            "control_step_mapping": None,
            "reason": "native_writer_did_not_export_frame_step_mapping",
        },
    )
    episode.event(
        "runtime",
        "media.created",
        data={
            "video": target.relative_to(episode.experiment.root).as_posix(),
            "source_name": selected.name,
            "frame_mapping_available": False,
        },
    )
