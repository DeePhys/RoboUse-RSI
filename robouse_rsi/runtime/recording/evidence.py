"""Persist supervision evidence; privileged labels stay outside model-visible files."""

import json
import os
from pathlib import Path

from robouse_rsi.config.context import TelemetryPresentation
from robouse_rsi.context.assembly.robocasa_telemetry import telemetry_lines as robocasa_lines
from robouse_rsi.context.assembly.telemetry import telemetry_lines as dual_arm_lines
from robouse_rsi.evaluation.detection.telemetry import (
    cartesian_telemetry_findings,
    telemetry_findings,
)
from robouse_rsi.utils.image.montage import write_montage
from robouse_rsi.utils.image.png import write_png


def save_advance(result, frames_dir, *, tag, truth_dir=None):
    public_result = dict(result)
    frames_path = Path(frames_dir).resolve()
    if truth_dir:
        truth_path = Path(truth_dir).resolve()
        if truth_path == frames_path or frames_path in truth_path.parents:
            raise ValueError(
                "--truth-dir must not be inside --frames-dir: the judge can read that directory"
            )
    if Path(tag).name != tag or tag in ("", ".", ".."):
        raise ValueError("Evidence tag must be a plain filename component")
    frames = public_result.pop("frames", []) or []
    steps = public_result.pop("frame_steps", []) or []
    # pop, not get: truth must not remain in the emitted JSON; the driver's log
    # and stdout are files the judge can read too.
    truth = public_result.pop("truth", None)
    frames_path = Path(frames_dir)
    frames_path.mkdir(parents=True, exist_ok=True)
    paths = []
    for sample_index, (camera_frames, frame_step) in enumerate(zip(frames, steps)):
        for camera_name, image in camera_frames.items():
            image_path = (
                frames_path / f"{tag}_c{sample_index:02d}_t{frame_step:04d}_{camera_name}.png"
            )
            write_png(image_path, image)
            paths.append(str(image_path.resolve()))
    # Also tile one overview image: one image costs the judge fewer tokens than dozens, and trends are easier to see
    public_result.update(write_montage(frames, steps, frames_path, filename="wam_montage.png"))
    public_result["frame_files"] = paths
    telemetry = public_result.pop("telemetry", None) or {}
    if telemetry:
        dual_arm = str(telemetry.get("schema") or "") in ("robodojo", "robotwin")
        schema = str(telemetry.get("schema")) if dual_arm else "robocasa"
        presentation = TelemetryPresentation.from_environment(schema, os.environ)
        chunks = telemetry.get("chunks", []) or []
        visible_chunks = chunks[-presentation.chunks :] if presentation.chunks > 0 else chunks
        findings = (telemetry_findings if dual_arm else cartesian_telemetry_findings)(
            visible_chunks
        )
        renderer = dual_arm_lines if dual_arm else robocasa_lines
        lines = renderer(telemetry, public_result, presentation=presentation, findings=findings)
        telemetry_path = frames_path / "telemetry.txt"
        telemetry_path.write_text("\n".join(lines) + "\n")
        public_result["telemetry_file"] = str(telemetry_path.resolve())
        public_result["grasp_attempts"] = len(
            telemetry.get("empty_closures" if dual_arm else "grasp_attempts") or []
        )
    if truth and truth_dir:
        truth_path = Path(truth_dir)
        truth_path.mkdir(parents=True, exist_ok=True)
        (truth_path / f"truth_{tag}.json").write_text(
            json.dumps({"committed": public_result.get("committed_timestep"), **truth})
        )
    return public_result


def save_resume(result, frames_dir):
    resume_record = dict(result)
    frames = resume_record.pop("frames", []) or []
    frame_steps = resume_record.pop("frame_steps", []) or []
    track = resume_record.pop("eef_track", None)
    resume_record.update(
        write_montage(frames, frame_steps, Path(frames_dir), filename="wam_montage.png")
    )
    if track:
        Path(frames_dir, "eef_track.json").write_text(json.dumps(track), encoding="utf-8")
    return resume_record


def ik_recorder(path):
    """Runtime-owned sink for simulator-side numerical guard evidence."""
    path = Path(path)

    def record(step, checks, accepted):
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open("a", encoding="utf-8") as stream:
            stream.write(
                json.dumps(
                    {"attempted_step": step, "accepted": accepted, "checks": checks},
                    allow_nan=False,
                )
                + "\n"
            )

    return record
