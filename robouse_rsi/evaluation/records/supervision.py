"""Export evidence from a completed native supervised trajectory."""

from __future__ import annotations

import json
import subprocess
from pathlib import Path


def run(batch):
    import imageio_ffmpeg
    import matplotlib

    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    from PIL import Image

    root = Path(batch).resolve()
    evidence = root / "trajectory/supervision"
    unified = root if (root / "manifest.json").exists() else evidence
    if (unified / "manifest.json").exists():
        from robouse_rsi.evaluation.records.experiments import export_timeline

        export_timeline(unified, root / "visualization" / "timeline.json")
        return 0
    result = json.loads((evidence / "result.json").read_text())
    events = [json.loads(s) for s in (evidence / "events.jsonl").read_text().splitlines()]
    output = root / "visualization"
    output.mkdir(exist_ok=True)
    cameras = ("cam_left_wrist", "cam_head", "cam_right_wrist")
    videos = [next((root / "trajectory").rglob(f"*{name}_*.mp4")) for name in cameras]
    command = [imageio_ffmpeg.get_ffmpeg_exe(), "-y", "-loglevel", "error"]
    for path in videos:
        command += ["-i", str(path)]
    # Export the recorded frames at 2 fps; does not pretend they are every action.
    command += [
        "-filter_complex",
        "[0:v][1:v][2:v]hstack=inputs=3,setpts=N/(2*TB)[v]",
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
        str(output / "three-cameras.mp4"),
    ]
    subprocess.run(command, check=True)
    observations = [
        json.loads(p.read_text()) for p in sorted((evidence / "observations").glob("*.json"))
    ]
    if len(observations) > 8:
        indexes = [round(i * (len(observations) - 1) / 7) for i in range(8)]
        observations = [observations[i] for i in indexes]
    fig, axes = plt.subplots(
        max(1, len(observations)), 1, figsize=(15, 4 * max(1, len(observations))), squeeze=False
    )
    for ax, obs in zip(axes[:, 0], observations):
        ax.imshow(Image.open(obs["image"]))
        ax.axis("off")
    run_config = json.loads((root / "run.json").read_text()) if (root / "run.json").exists() else {}
    task = run_config.get("task", "task unspecified")
    fig.suptitle(f"{task} | {result['steps']} actions | success={result['success']}")
    fig.tight_layout()
    fig.savefig(output / "keyframes.jpg", dpi=130)
    plt.close(fig)
    screens = [e for e in events if e["event"] == "screen"]
    fig, ax = plt.subplots(figsize=(8, 3))
    ax.plot([x["screened_window"] for x in screens], [x["risk"] for x in screens], "o-")
    threshold = result.get("supervision", {}).get(
        "risk_threshold", run_config.get("risk_threshold")
    )
    if threshold is not None:
        ax.axhline(
            threshold, color="red", linestyle="--", label="Recorded expert trigger threshold"
        )
        ax.legend()
    ax.set(
        xlabel="Reviewed window",
        ylabel="Risk",
        ylim=(0, 10),
        title="Actual online screening scores",
    )
    fig.tight_layout()
    fig.savefig(output / "screening.png", dpi=140)
    plt.close(fig)
    summary = {
        **result,
        "online_screen_results": screens,
        "risk_threshold": threshold,
        "videos": [str(p) for p in videos],
        "video_timebase": "recorded observation frames, export 2 fps; not wall-clock",
        "posthoc_expert": str(root / "posthoc-judge/output.json")
        if (root / "posthoc-judge/output.json").exists()
        else None,
    }
    (root / "summary.json").write_text(json.dumps(summary, indent=2))
    print(output)
    return 0
