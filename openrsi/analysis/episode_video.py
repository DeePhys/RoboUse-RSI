"""Render a recorded LIBERO sensor stream; never reconstruct missing actions."""

from pathlib import Path

import numpy as np


def write_episode_video(trajectory, destination, *, fps=20):
    import imageio_ffmpeg

    observations = [trajectory["initial_observation"]] + [
        t["observation"] for t in trajectory["transitions"]
    ]
    first = np.asarray(observations[0]["main_images"])
    height, width = first.shape[:2]
    writer = imageio_ffmpeg.write_frames(
        str(Path(destination)),
        (width * 2, height),
        fps=fps,
        codec="libx264",
        pix_fmt_in="rgb24",
        output_params=["-crf", "20"],
    )
    writer.send(None)
    try:
        for obs in observations:
            # Native policy frames are rotated 180 degrees; display vertical-flip calibration frames.
            frame = np.concatenate(
                [np.asarray(obs[k])[:, ::-1] for k in ("main_images", "wrist_images")], axis=1
            )
            writer.send(np.ascontiguousarray(frame))
    finally:
        writer.close()
