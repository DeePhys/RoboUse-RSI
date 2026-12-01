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
    r = dict(result)
    out = Path(frames_dir).resolve()
    if truth_dir:
        tdir = Path(truth_dir).resolve()
        if tdir == out or out in tdir.parents:
            raise ValueError(
                "--truth-dir must not be inside --frames-dir: the judge can read that directory"
            )
    if Path(tag).name != tag or tag in ("", ".", ".."):
        raise ValueError("Evidence tag must be a plain filename component")
    frames = r.pop("frames", []) or []
    steps = r.pop("frame_steps", []) or []
    # pop, not get: truth must not remain in the emitted JSON; the driver's log
    # and stdout are files the judge can read too.
    truth = r.pop("truth", None)
    out = Path(frames_dir)
    out.mkdir(parents=True, exist_ok=True)
    paths = []
    for i, (per_cam, st) in enumerate(zip(frames, steps)):
        for cam, img in per_cam.items():
            fp = out / f"{tag}_c{i:02d}_t{st:04d}_{cam}.png"
            write_png(fp, img)
            paths.append(str(fp.resolve()))
    # Also tile one overview image: one image costs the judge fewer tokens than dozens, and trends are easier to see
    r.update(write_montage(frames, steps, out, filename="wam_montage.png"))
    r["frame_files"] = paths
    tel = r.pop("telemetry", None) or {}
    if tel:
        dual_arm = str(tel.get("schema") or "") in ("robodojo", "robotwin")
        schema = str(tel.get("schema")) if dual_arm else "robocasa"
        presentation = TelemetryPresentation.from_environment(schema, os.environ)
        chunks = tel.get("chunks", []) or []
        shown = chunks[-presentation.chunks :] if presentation.chunks > 0 else chunks
        findings = (telemetry_findings if dual_arm else cartesian_telemetry_findings)(shown)
        renderer = dual_arm_lines if dual_arm else robocasa_lines
        lines = renderer(tel, r, presentation=presentation, findings=findings)
        tp = out / "telemetry.txt"
        tp.write_text("\n".join(lines) + "\n")
        r["telemetry_file"] = str(tp.resolve())
        r["grasp_attempts"] = len(tel.get("empty_closures" if dual_arm else "grasp_attempts") or [])
    if truth and truth_dir:
        tdir = Path(truth_dir)
        tdir.mkdir(parents=True, exist_ok=True)
        (tdir / f"truth_{tag}.json").write_text(
            json.dumps({"committed": r.get("committed_timestep"), **truth})
        )
    return r


def save_resume(result, frames_dir):
    r = dict(result)
    frames = r.pop("frames", []) or []
    steps = r.pop("frame_steps", []) or []
    track = r.pop("eef_track", None)
    r.update(write_montage(frames, steps, Path(frames_dir), filename="wam_montage.png"))
    if track:
        Path(frames_dir, "eef_track.json").write_text(json.dumps(track), encoding="utf-8")
    return r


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
