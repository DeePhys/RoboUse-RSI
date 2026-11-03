"""Render recorded sensor streams; never reconstruct missing actions."""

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


def write_recorded_video(root, episode_id, destination, *, fps=20):
    """Render canonical observed frames, retaining exact source events and step gaps."""
    from PIL import Image, ImageDraw

    from openrsi.analysis.experiments import events, resolve_artifact

    destination = Path(destination)
    temporary = destination.with_name(destination.stem + ".partial.mp4")
    writer = None
    frames, seen_steps, seen_refs = [], set(), set()
    cameras = None
    completed = False
    try:
        for row in events(root, episode_id=episode_id, category="benchmark"):
            data = row.get("data", {})
            if row["event"] != "call.completed" or data.get("operation") != "observe":
                continue
            reference = data.get("output_ref")
            if reference is None or (
                isinstance(reference, dict) and reference.get("sha256") in seen_refs
            ):
                continue
            if isinstance(reference, dict) and "sha256" in reference:
                seen_refs.add(reference["sha256"])
            observation = resolve_artifact(root, reference)
            step = observation.get("step")
            images = observation.get("images", {})
            if step in seen_steps or not images:
                continue
            if cameras is None:
                cameras = list(images)
            canvas = Image.new("RGB", (320 * len(cameras), 256), "#16202c")
            draw = ImageDraw.Draw(canvas)
            for index, camera in enumerate(cameras):
                if camera not in images:
                    continue
                array = np.asarray(images[camera])
                if array.dtype != np.uint8 or array.ndim != 3 or array.shape[-1] != 3:
                    raise ValueError("Video requires recorded uint8 RGB observations")
                image = Image.fromarray(array)
                image.thumbnail((320, 240))
                canvas.paste(image, (index * 320, 16))
                draw.text((index * 320 + 6, 2), f"{camera} | step {step}", fill="white")
            if writer is None:
                import imageio_ffmpeg

                destination.parent.mkdir(parents=True, exist_ok=True)
                writer = imageio_ffmpeg.write_frames(
                    str(temporary),
                    canvas.size,
                    fps=fps,
                    codec="libx264",
                    pix_fmt_in="rgb24",
                    output_params=["-crf", "20"],
                )
                writer.send(None)
            writer.send(np.ascontiguousarray(canvas))
            frames.append({"frame": len(frames), "control_step": step, "event_id": row["event_id"]})
            seen_steps.add(step)
        if writer is not None:
            writer.close()
            writer = None
            temporary.replace(destination)
        completed = True
    finally:
        if writer is not None:
            writer.close()
        if not completed:
            temporary.unlink(missing_ok=True)
    return (
        {
            "fps": fps,
            "timebase": "recorded_observations_not_wall_clock",
            "cameras": cameras,
            "frames": frames,
        }
        if frames
        else None
    )
