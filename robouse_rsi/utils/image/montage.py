"""Tile recorded camera frames without model or benchmark dependencies."""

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
    n = len(frames)
    if n == 0:
        return {"montage": None, "n_frames": 0}
    if n <= max_cols:
        idx = list(range(n))
    else:
        idx = sorted({round(i * (n - 1) / (max_cols - 1)) for i in range(max_cols)})
    preferred = ("primary", "secondary", "wrist")
    cams = [c for c in preferred if c in frames[0]]
    cams += sorted(c for c in frames[0] if c not in preferred)
    if not cams:
        raise ValueError("Frames contain no camera images")
    rows = []
    for cam in cams:
        strip = [frames[i][cam] for i in idx]
        h = len(strip[0])
        for y in range(h):
            row = []
            for img in strip:
                row.extend(img[y])
            rows.append(row)
    fp = out_dir / filename
    write_png(fp, rows)
    return {
        "montage": str(fp.resolve()),
        "n_frames": n,
        "shown_frame_indices": idx,
        "shown_steps": [frame_steps[i] for i in idx],
        "cameras": cams,
        "layout": f"每行一个相机({'/'.join(cams)})，从左到右按时间顺序，列对应 shown_steps",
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
