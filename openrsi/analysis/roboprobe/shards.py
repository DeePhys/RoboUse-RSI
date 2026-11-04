# Adapted from RoboProbe (Apache-2.0); see licenses/RoboProbe-Apache-2.0.txt.
"""Merge sharded RoboDojo layout runs back into one per-layout view.

`run_robodojo_layout_range.sh` splits one task's layout set across several
runs, so no single `_result.json` covers the whole task. This reads every
matching run directory and reports each layout once, with the official
success flag, the videos, and the trace directory that produced it.

Finished runs keep their verdicts in `_result.json`; a run still in flight has
them in `_resume_<run_id>.json` instead, and both are read so a merge during
the sweep reports live progress. `_result.json` wins when a layout appears in
both. Layouts a run skipped as unstable show up as missing coverage, since the
official loop replaces them with the next seed rather than retrying them.

Use through ``openrsi analysis roboprobe shards``.
"""

import json
import re
from pathlib import Path
from typing import Any

VIDEO_RE = re.compile(r"episode_(\d+)_cam_(.+?)_(success|fail)\.mp4")


def run_details(run_dir: Path) -> tuple[dict[int, dict[str, Any]], str]:
    """Per-layout verdicts of one run, keyed by layout id."""
    result_path = run_dir / "_result.json"
    resume_path = run_dir.parent / f"_resume_{run_dir.name}.json"
    source = "result" if result_path.is_file() else "resume"
    path = result_path if result_path.is_file() else resume_path
    if not path.is_file():
        return {}, "missing"
    details = json.loads(path.read_text(encoding="utf-8")).get("details", {})
    by_layout: dict[int, dict[str, Any]] = {}
    for episode_index, detail in details.items():
        if not isinstance(detail, dict) or detail.get("layout_id") is None:
            continue
        by_layout[int(detail["layout_id"])] = {
            "episode_index": int(episode_index),
            "success": bool(detail.get("success")),
            "score": detail.get("score"),
        }
    return by_layout, source


def episode_videos(run_dir: Path, episode_index: int) -> list[str]:
    videos = []
    for path in sorted(run_dir.glob(f"episode_{episode_index:07d}_cam_*.mp4")):
        if VIDEO_RE.fullmatch(path.name):
            videos.append(str(path))
    return videos


def episode_trace(trace_root: Path, run_id: str, episode_index: int) -> str | None:
    trace_dir = trace_root / run_id / f"episode_{episode_index:07d}"
    return str(trace_dir) if trace_dir.is_dir() else None


def merge(
    root: Path,
    *,
    trace_root: Path,
    layout_total: int,
    run_globs: list[str],
    task: str = "",
    policy: str = "",
    seed: int = 0,
) -> dict[str, Any]:
    """Merge saved shard results and in-flight resume records without launching jobs."""
    run_dirs = sorted(path for pattern in run_globs for path in root.glob(pattern) if path.is_dir())
    if not run_dirs:
        raise ValueError(f"No run directories under {root} matching {run_globs}")

    layouts: dict[int, dict[str, Any]] = {}
    runs: list[dict[str, Any]] = []
    for run_dir in run_dirs:
        by_layout, source = run_details(run_dir)
        runs.append(
            {
                "run_id": run_dir.name,
                "source": source,
                "layout_count": len(by_layout),
                "layout_ids": sorted(by_layout),
            }
        )
        for layout_id, detail in by_layout.items():
            existing = layouts.get(layout_id)
            if existing is not None and existing["source"] == "result":
                continue
            layouts[layout_id] = {
                "layout_id": layout_id,
                "success": detail["success"],
                "score": detail["score"],
                "run_id": run_dir.name,
                "source": source,
                "videos": episode_videos(run_dir, detail["episode_index"]),
                "trace_dir": episode_trace(Path(trace_root), run_dir.name, detail["episode_index"]),
            }

    evaluated = sorted(layouts)
    successes = [i for i in evaluated if layouts[i]["success"]]
    failures = [i for i in evaluated if not layouts[i]["success"]]
    missing = [i for i in range(layout_total) if i not in layouts]
    return {
        "task": task,
        "policy": policy,
        "seed": seed,
        "layout_total": layout_total,
        "evaluated": len(evaluated),
        "success_count": len(successes),
        "failure_count": len(failures),
        "success_rate": len(successes) / len(evaluated) if evaluated else None,
        "success_layout_ids": successes,
        "failure_layout_ids": failures,
        "missing_layout_ids": missing,
        "runs": runs,
        "layouts": [layouts[i] for i in evaluated],
    }


def report(summary: dict[str, Any]) -> str:
    lines = [
        f"task={summary['task']} policy={summary['policy']} seed={summary['seed']}",
        f"evaluated {summary['evaluated']}/{summary['layout_total']} layouts, "
        f"{summary['success_count']} success / {summary['failure_count']} failure"
        + (
            f", rate {summary['success_rate'] * 100:.1f}% of evaluated"
            if summary["success_rate"] is not None
            else ""
        ),
        "",
        "run                                  source   layouts",
    ]
    for run in summary["runs"]:
        lines.append(f"{run['run_id']:<36} {run['source']:<8} {run['layout_ids']}")
    lines += ["", "layout  result   run"]
    for layout in summary["layouts"]:
        verdict = "SUCCESS" if layout["success"] else "fail"
        lines.append(f"{layout['layout_id']:<7} {verdict:<8} {layout['run_id']}")
    if summary["missing_layout_ids"]:
        lines += ["", f"missing layouts: {summary['missing_layout_ids']}"]
    return "\n".join(lines)
