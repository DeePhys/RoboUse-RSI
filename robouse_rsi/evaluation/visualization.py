"""Visualize saved ICL trajectories; all episodes are exported separately."""

import json
from pathlib import Path


def run(batch):
    if (Path(batch) / "manifest.json").exists():
        from robouse_rsi.evaluation.records.experiments import export_timeline

        export_timeline(batch, Path(batch) / "visualization" / "timeline.json")
        return
    summaries = json.loads((Path(batch) / "summary.json").read_text())
    if not isinstance(summaries, list) or not summaries:
        raise ValueError("visualize requires a nonempty ICL summary list; run summarize first")
    for index, summary in enumerate(summaries, 1):
        if summary.get("schema_version"):
            from robouse_rsi.evaluation.records.experiments import export_timeline

            export_timeline(
                summary["run"], Path(batch) / "visualization" / f"run-{index}-timeline.json"
            )
        else:
            _render(batch, summary, index)


def _render(batch, s, episode):
    """Export recorded camera views and observed end-effector paths, without inference."""
    import subprocess

    import matplotlib
    import numpy as np

    matplotlib.use("Agg")
    import imageio_ffmpeg
    import matplotlib.pyplot as plt

    b = Path(batch)
    out = b / "visualization"
    out.mkdir(exist_ok=True)
    from robouse_rsi.evaluation.records.records import log_rows, run_metadata

    metadata = run_metadata(s["run"])
    task = s.get("task") or metadata["task"] or "task unspecified"
    model = (
        s.get("model")
        or metadata["model"]
        or s.get("backend")
        or metadata["backend"]
        or "model unspecified"
    )
    effort = metadata["reasoning_effort"] or "effort unspecified"
    score = s.get("result", {}).get("score")
    success = s.get("result", {}).get("details", {}).get("0", {}).get("success")
    result_label = (
        "successful" if success is True else "unsuccessful" if success is False else "unscored"
    )
    step_count = s["executed_steps"]
    ffmpeg = imageio_ffmpeg.get_ffmpeg_exe()
    views = {
        name: next(p for p in s["videos"] if name in p)
        for name in ("cam_left_wrist", "cam_head", "cam_right_wrist")
    }
    cmd = [ffmpeg, "-y", "-loglevel", "error"]
    for p in views.values():
        cmd += ["-i", p]
    cmd += [
        "-filter_complex",
        "[0:v][1:v][2:v]hstack=inputs=3,setpts=4*(PTS-STARTPTS)[v]",
        "-map",
        "[v]",
        "-an",
        "-r",
        "25",
        "-c:v",
        "libx264",
        "-crf",
        "20",
        "-pix_fmt",
        "yuv420p",
        "-movflags",
        "+faststart",
        str(out / f"episode-{episode}-three-cameras-slow.mp4"),
    ]
    subprocess.run(cmd, check=True)
    reader = imageio_ffmpeg.read_frames(views["cam_head"], pix_fmt="rgb24")
    meta = next(reader)
    w, h = meta["size"]
    frame_count, _ = imageio_ffmpeg.count_frames_and_secs(views["cam_head"])
    wanted = {int(i) for i in np.linspace(0, max(0, frame_count - 1), 6, dtype=int)}
    frames = {}
    for index, frame in enumerate(reader):
        if index in wanted:
            frames[index] = np.frombuffer(frame, dtype=np.uint8).reshape(h, w, 3)
    fig, axes = plt.subplots(2, 3, figsize=(14, 7.6), layout="constrained")
    for ax in axes.flat:
        ax.axis("off")
    for ax, (step, im) in zip(axes.flat, sorted(frames.items())):
        ax.imshow(im)
        ax.set_title(f"Recorded frame {step}", fontsize=12)
        ax.axis("off")
    fig.suptitle(
        f"{model} {effort} | {task} | {step_count} steps | Score {score} ({result_label})",
        fontsize=15,
    )
    fig.savefig(out / f"episode-{episode}-keyframes.jpg", dpi=140)
    plt.close(fig)
    obs = log_rows(s["run"], "observations.jsonl")
    steps = np.array([r["step"] for r in obs])
    left = np.array([r["state"]["left_ee_pose"][:3] for r in obs])
    right = np.array([r["state"]["right_ee_pose"][:3] for r in obs])
    fig = plt.figure(figsize=(13, 5), layout="constrained")
    ax = fig.add_subplot(121, projection="3d")
    for name, points, color in [("Left arm", left, "#1976d2"), ("Right arm", right, "#e47720")]:
        ax.plot(*points.T, color=color, label=name)
        ax.scatter(*points[0], color=color, marker="o", s=40)
        ax.scatter(*points[-1], color=color, marker="X", s=70)
    ax.set(
        xlabel="World X (m)",
        ylabel="World Y (m)",
        zlabel="World Z (m)",
        title="Observed end-effector paths (circle=start, X=end)",
    )
    ax.legend()
    ax2 = fig.add_subplot(122)
    for j, label in enumerate("XYZ"):
        ax2.plot(steps, left[:, j], label=f"Left {label}")
    ax2.set(
        xlabel="Executed action step",
        ylabel="World position (m)",
        title="Measured left end-effector position",
    )
    ax2.grid(alpha=0.25)
    ax2.legend()
    fig.savefig(out / f"episode-{episode}-observed-path.png", dpi=150)
    plt.close(fig)
    (out / f"episode-{episode}-README.txt").write_text(
        f"Episode {episode}: {model} {effort} | {task}.\n"
        "Video columns: LEFT WRIST | HEAD | RIGHT WRIST. Playback slowed 4x from saved video.\n"
        f"Saved observation video has encoded frame rate {meta['fps']} fps, not wall-clock timing.\n"
        f"Keyframes sampled at recorded frame indices {sorted(wanted)}.\n"
        "Path plot uses observed EE XYZ, not planned or commanded targets.\n"
        f"Result: {step_count} executed steps, {s['decisions']} decisions, score {score}, {result_label}.\n"
    )
    print(out)
