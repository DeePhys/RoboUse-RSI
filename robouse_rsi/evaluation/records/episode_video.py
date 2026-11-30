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


def _observations(root, episode_id):
    """Prefer benchmark control evidence over method-dependent observation calls."""
    from robouse_rsi.evaluation.records.experiments import events, resolve_artifact

    rows = events(root, episode_id=episode_id, category="benchmark")
    controls = [row for row in rows if row["event"] == "robot.transition"]
    if controls:
        for row in controls:
            data = row["data"]
            for field in ("observation", "next_observation"):
                reference = data[field]
                # Resolve only sensor data; actions/state need not be loaded for a preview.
                observation = {
                    "step": reference["step"],
                    "images": resolve_artifact(root, reference.get("images", {})),
                }
                yield row, observation, data.get("fps"), "recorded_control_steps_not_wall_clock"
        return
    for row in rows:
        data = row.get("data", {})
        if row["event"] == "call.completed" and data.get("operation") == "observe":
            reference = data.get("output_ref")
            if reference is not None:
                yield (
                    row,
                    resolve_artifact(root, reference),
                    None,
                    "recorded_observations_not_wall_clock",
                )


def write_recorded_video(root, episode_id, destination, *, fps=20):
    """One synchronized camera montage for every method using public robot records.

    Includes the terminal observation. Frame/step mapping explicitly preserves gaps;
    observation-only logs use the supplied preview FPS, never a claimed control FPS.
    """
    from PIL import Image, ImageDraw

    destination = Path(destination)
    temporary = destination.with_name(destination.stem + ".partial.mp4")
    writer = None
    frames, seen_steps = [], set()
    cameras, timebase, actual_fps = None, None, None
    completed = False
    try:
        for row, observation, frequency, source in _observations(root, episode_id):
            step, images = observation.get("step"), observation.get("images", {})
            if step in seen_steps or not images:
                continue
            if source == "recorded_control_steps_not_wall_clock":
                if (
                    not isinstance(frequency, (int, float))
                    or not np.isfinite(frequency)
                    or frequency <= 0
                ):
                    raise ValueError("Robot video requires a recorded control frequency")
            else:
                frequency = fps
            if cameras is None:
                order = {name: i for i, name in enumerate(("overview", "left_hand", "right_hand"))}
                cameras = sorted(images, key=lambda name: (order.get(name, len(order)), name))
                actual_fps, timebase = frequency, source
            elif set(images) != set(cameras) or frequency != actual_fps:
                raise ValueError("Robot camera set or control frequency changed within an episode")
            canvas = Image.new("RGB", (320 * len(cameras), 256), "#16202c")
            draw = ImageDraw.Draw(canvas)
            for index, camera in enumerate(cameras):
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
                    fps=actual_fps,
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
            "fps": actual_fps,
            "timebase": timebase,
            "cameras": cameras,
            "frames": frames,
            "layout": "horizontal",
            "includes_terminal_observation": bool(
                frames and timebase == "recorded_control_steps_not_wall_clock"
            ),
        }
        if frames
        else None
    )
