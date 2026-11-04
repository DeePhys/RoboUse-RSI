"""Command parsing for offline RoboProbe analysis in OpenRSI's analysis layer."""

from __future__ import annotations

import argparse
import dataclasses
import json
import math
from importlib.resources import files
from pathlib import Path
from typing import Any

from openrsi.analysis.roboprobe import compare, discovery, efficiency, layout_fill, scores
from openrsi.analysis.roboprobe.selection import SelectionConfig, select_attempts


def _reference(name: str) -> Path:
    return Path(str(files("openrsi.config").joinpath("references", "roboprobe", name)))


def _serializable(value: Any) -> Any:
    if dataclasses.is_dataclass(value):
        return _serializable(dataclasses.asdict(value))
    if isinstance(value, dict):
        return {key: _serializable(item) for key, item in value.items()}
    if isinstance(value, (tuple, list)):
        return [_serializable(item) for item in value]
    if isinstance(value, Path):
        return str(value)
    if isinstance(value, float) and not math.isfinite(value):
        return None
    return value


def _write_json(value: Any, output: Path | None) -> None:
    content = json.dumps(_serializable(value), ensure_ascii=False, indent=2, allow_nan=False) + "\n"
    if output is None:
        print(content, end="")
    else:
        output.parent.mkdir(parents=True, exist_ok=True)
        output.write_text(content, encoding="utf-8")
        print(f"wrote {output}")


def _selection(args: argparse.Namespace) -> tuple[dict, dict, dict, list[str]]:
    dimensions = (
        discovery.load_dimensions(args.inventory)
        if args.inventory
        else {
            task: dimension.lower()
            for dimension, tasks in scores.DIMENSION_TASKS.items()
            for task in tasks
        }
    )
    dimensions = {task: dimension.lower() for task, dimension in dimensions.items()}
    if not dimensions:
        raise ValueError("task inventory contains no DIMENSION_TASKS mapping")
    unknown = set(dimensions.values()) - set(efficiency.DIMENSION_LABELS)
    if unknown:
        raise ValueError(f"unrecognized task dimensions: {sorted(unknown)}")
    args.policy = discovery.canonical_policy_name(args.policy)
    planners = args.planner or (["astra", "gpt55"] if args.published_selection else ["astra"])
    attempts, warnings = discovery.discover_attempts(args.eval_root, args.trace_root)
    attempts = [
        attempt for attempt in attempts if attempt.policy_name.partition("@")[0] == args.policy
    ]
    if args.checkpoint:
        attempts = [
            attempt
            for attempt in attempts
            if discovery.ckpt_name_from_seed_dir(attempt.video_dir.parent.name) == args.checkpoint
        ]
    chosen_by_planner = {}
    coverage = {}
    for planner in planners:
        if args.published_selection:
            if planner not in efficiency.CKPTS:
                raise ValueError(f"no published checkpoint selection for planner {planner!r}")
            if args.policy != efficiency.ADAPTER or args.checkpoint:
                raise ValueError(
                    "published selection requires the EEF adapter and its published checkpoints"
                )
            chosen, slots, missing = efficiency.select_official_cells(
                planner, dimensions, eval_root=args.eval_root
            )
        else:
            chosen, _retries, slots, missing = select_attempts(
                attempts,
                SelectionConfig(planner=planner, official_protocol=True),
                dimensions=dimensions,
            )
        if missing and not args.allow_partial:
            raise ValueError(
                f"{planner}: selected {len(chosen)}/{slots} episodes ({missing} missing); "
                "use --allow-partial to inspect incomplete runs"
            )
        chosen_by_planner[planner] = chosen
        coverage[planner] = {
            "selected": len(chosen),
            "expected": slots,
            "missing": missing,
            "complete": missing == 0,
        }
    return chosen_by_planner, dimensions, coverage, warnings


def report(argv: list[str] | None = None) -> int:
    """Dispatch ``openrsi analysis roboprobe <operation>`` without running policies."""
    parser = argparse.ArgumentParser(prog="openrsi analysis roboprobe", description=__doc__)
    sub = parser.add_subparsers(dest="operation", required=True)
    for name in ("scores", "efficiency"):
        command = sub.add_parser(name, help="summarize selected official-protocol cells")
        command.add_argument(
            "--eval-root",
            type=Path,
            required=True,
            help="native batch/case directory or legacy task/policy/embodiment/seed/run result root",
        )
        command.add_argument("--trace-root", type=Path, action="append", default=[])
        command.add_argument(
            "--planner", action="append", help="planner condition; repeat for comparisons"
        )
        command.add_argument("--policy", default=efficiency.ADAPTER)
        command.add_argument("--checkpoint", help="restrict to one checkpoint name")
        command.add_argument(
            "--inventory",
            type=Path,
            help="optional RoboDojo task_inventory.py; parsed without importing",
        )
        command.add_argument(
            "--published-selection",
            action="store_true",
            help="use the exact published Astra/GPT55 checkpoints and cell overrides",
        )
        command.add_argument(
            "--allow-partial",
            action="store_true",
            help="include explicit missing-slot counts for incomplete runs",
        )
        command.add_argument("--output", type=Path)
    command = sub.add_parser("discover", help="index saved results without probing videos")
    command.add_argument("--eval-root", type=Path, required=True)
    command.add_argument("--trace-root", type=Path, action="append", default=[])
    command.add_argument("--task")
    command.add_argument("--output", type=Path)
    command = sub.add_parser(
        "compare", help="compare baseline results with published leaderboard scores"
    )
    command.add_argument(
        "--eval-root",
        type=Path,
        required=True,
        help="RoboDojo eval result directory or benchmark checkout",
    )
    command.add_argument("--bench", default="RoboDojo")
    command.add_argument("--embodiment", default="arx_x5")
    command.add_argument("--seed", type=int, default=0)
    command.add_argument("--output", type=Path)
    command = sub.add_parser(
        "layout-fill",
        help="plan missing layout assignments from saved results and a supplied worker snapshot",
    )
    command.add_argument(
        "--result-root",
        type=Path,
        required=True,
        help="directory containing run subdirectories and resume files",
    )
    command.add_argument("--layouts", type=int, default=50)
    command.add_argument("--run-glob", action="append")
    command.add_argument(
        "--workers",
        type=Path,
        help="JSON snapshot with live_shards, live_fills, occupied_gpus, gpu_ids",
    )
    command.add_argument("--gpus", default="", help="comma separated available GPU identifiers")
    command.add_argument("--output", type=Path)
    command = sub.add_parser(
        "shards", help="merge completed results and in-flight resume records by layout"
    )
    command.add_argument("--result-root", type=Path, required=True)
    command.add_argument("--trace-root", type=Path, required=True)
    command.add_argument("--layouts", type=int, required=True)
    command.add_argument("--run-glob", action="append", required=True)
    command.add_argument("--task", default="")
    command.add_argument("--policy", default="")
    command.add_argument("--seed", type=int, default=0)
    command.add_argument("--output", type=Path)
    command = sub.add_parser(
        "trace", help="write an offline HTML trace viewer; requires ffprobe for camera metadata"
    )
    command.add_argument("--trace-dir", type=Path, required=True)
    command.add_argument("--video-dir", type=Path, required=True)
    command.add_argument("--episode-index", type=int)
    command.add_argument("--output", type=Path, required=True)
    command = sub.add_parser("progress", help="render the published 42 by 50 task grid to SVG")
    command.add_argument("--input", type=Path, default=_reference("astra_task_layouts.json"))
    command.add_argument("--output", type=Path, required=True)
    command = sub.add_parser("lite", help="summarize saved RoboDojo Lite result rows")
    command.add_argument("input", type=Path)
    command.add_argument("--output", type=Path)
    args = parser.parse_args(argv)
    try:
        if args.operation in {"scores", "efficiency"}:
            chosen, dimensions, coverage, warnings = _selection(args)
            if args.operation == "scores":
                dimension_tasks = {
                    label: [
                        task for task, dimension in dimensions.items() if dimension == label.lower()
                    ]
                    for label in scores.DIMENSION_TASKS
                }
                dimension_tasks = {
                    label: tasks for label, tasks in dimension_tasks.items() if tasks
                }
                result = scores.build_score_summary(
                    chosen,
                    dimensions=dimensions,
                    dimension_tasks=dimension_tasks,
                    expected_cells=len(dimensions),
                )
                result["protocol"]["planners"] = {
                    planner: f"{args.policy}@{planner}" for planner in chosen
                }
            else:
                published = (
                    json.loads(_reference("per_task_by_dimension.json").read_text())
                    if args.published_selection
                    else None
                )
                result = efficiency.build_efficiency_summary(
                    chosen,
                    dimensions=dimensions,
                    trace_roots=args.trace_root,
                    published=published,
                    published_selection=args.published_selection,
                )
            result["coverage"] = coverage
            result["warnings"] = warnings
            _write_json(result, args.output)
        elif args.operation == "discover":
            attempts, warnings = discovery.discover_attempts(
                args.eval_root, args.trace_root, args.task
            )
            _write_json({"attempts": attempts, "warnings": warnings}, args.output)
        elif args.operation == "compare":
            collected = compare.collect(args.eval_root, args.bench, args.embodiment, args.seed)
            _write_json(
                {"seed": args.seed, "policies": compare.build_comparison(collected)}, args.output
            )
        elif args.operation == "layout-fill":
            if args.layouts <= 0:
                raise ValueError("--layouts must be positive")
            workers = json.loads(args.workers.read_text()) if args.workers else {}
            result = layout_fill.plan(
                result_root=args.result_root,
                layout_total=args.layouts,
                run_globs=args.run_glob or ["*"],
                live_shards=workers.get("live_shards", []),
                live_fills=set(workers.get("live_fills", [])),
                occupied=set(workers.get("occupied_gpus", [])),
                gpu_ids=[int(item) for item in args.gpus.split(",") if item]
                or workers.get("gpu_ids", []),
            )
            _write_json(result, args.output)
        elif args.operation == "shards":
            from openrsi.analysis.roboprobe.shards import merge

            if args.layouts <= 0:
                raise ValueError("--layouts must be positive")
            _write_json(
                merge(
                    args.result_root,
                    trace_root=args.trace_root,
                    layout_total=args.layouts,
                    run_globs=args.run_glob,
                    task=args.task,
                    policy=args.policy,
                    seed=args.seed,
                ),
                args.output,
            )
        elif args.operation == "trace":
            from openrsi.analysis.roboprobe.trace_viewer import write_html

            print(
                f"wrote {write_html(args.trace_dir, args.video_dir, args.output, episode_index=args.episode_index)}"
            )
        elif args.operation == "progress":
            from openrsi.analysis.roboprobe import progress_svg

            data = progress_svg.load(args.input)
            args.output.parent.mkdir(parents=True, exist_ok=True)
            args.output.write_text(progress_svg.render(data), encoding="utf-8")
            print(f"wrote {args.output}")
        elif args.operation == "lite":
            from openrsi.analysis.roboprobe.lite import summarize

            payload = json.loads(args.input.read_text(encoding="utf-8"))
            rows = payload.get("results") if isinstance(payload, dict) else payload
            if not isinstance(rows, list):
                raise ValueError(
                    "Lite report input must be a JSON list or an object containing results"
                )
            _write_json(summarize(rows), args.output)
    except (OSError, ValueError, KeyError) as error:
        parser.error(str(error))
    return 0
