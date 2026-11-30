"""Finalize method-independent previews from the benchmark recording boundary."""

import json
from pathlib import Path


def finalize_media(root):
    from robouse_rsi.evaluation.records.episode_video import write_recorded_video
    from robouse_rsi.utils.io.json import atomic_json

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
