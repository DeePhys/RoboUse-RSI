from pathlib import Path

from robouse_rsi.utils.image.png import write_png


def write_montage(
    frames, frame_steps, out_dir: Path, max_cols: int = 10, *, filename: str = "montage.png"
) -> dict:
    """Tile the per-chunk frames recorded by resume into one image: one row per camera, at most max_cols columns (first and last always kept)."""
    if max_cols < 2:
        raise ValueError("max_cols must be at least 2")
    if len(frames) != len(frame_steps):
        raise ValueError("Each frame needs a step")
    out_dir.mkdir(parents=True, exist_ok=True)
    frame_count = len(frames)
    if frame_count == 0:
        return {"montage": None, "n_frames": 0}
    if frame_count <= max_cols:
        selected_indices = list(range(frame_count))
    else:
        selected_indices = sorted(
            {round(i * (frame_count - 1) / (max_cols - 1)) for i in range(max_cols)}
        )
    preferred = ("primary", "secondary", "wrist")
    cameras = [camera for camera in preferred if camera in frames[0]]
    cameras += sorted(camera for camera in frames[0] if camera not in preferred)
    if not cameras:
        raise ValueError("Frames contain no camera images")
    rows = []
    for camera in cameras:
        strip = [frames[index][camera] for index in selected_indices]
        height = len(strip[0])
        for y in range(height):
            row = []
            for image in strip:
                row.extend(image[y])
            rows.append(row)
    montage_path = out_dir / filename
    write_png(montage_path, rows)
    return {
        "montage": str(montage_path.resolve()),
        "n_frames": frame_count,
        "shown_frame_indices": selected_indices,
        "shown_steps": [frame_steps[index] for index in selected_indices],
        "cameras": cameras,
        "layout": f"每行一个相机({'/'.join(cameras)})，从左到右按时间顺序，列对应 shown_steps",
    }


def write_camera_strip(frames, path: Path) -> dict:
    """Save one checkpoint row, including additional cameras after the preferred views."""
    preferred = ("primary", "secondary", "wrist")
    cameras = [camera for camera in preferred if camera in frames]
    cameras += sorted(camera for camera in frames if camera not in preferred)
    if not cameras:
        return {}
    heights = {len(frames[camera]) for camera in cameras}
    if len(heights) != 1 or not next(iter(heights)):
        raise ValueError("Camera images must have matching nonzero heights")
    rows = []
    for y in range(next(iter(heights))):
        row = []
        for camera in cameras:
            row.extend(frames[camera][y])
        rows.append(row)
    path.parent.mkdir(parents=True, exist_ok=True)
    write_png(path, rows)
    return {"image": str(path.resolve()), "image_layout": " | ".join(cameras)}
