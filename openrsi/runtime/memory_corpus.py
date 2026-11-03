"""Explicit corpus snapshots/imports and grounded-plan artifact generation."""

import json
import shutil
from pathlib import Path

from openrsi.components.memory.management.corpus import ExperienceCorpus
from openrsi.components.memory.memory_in.grounded_plan import generate_plan
from openrsi.core.decisions import Capability


def import_corpus(source, destination):
    source = ExperienceCorpus(source)
    snapshot = source.snapshot()
    destination = Path(destination).resolve()
    if destination.exists() or destination.is_relative_to(source.root):
        raise ValueError("Import requires a new directory outside the source corpus")
    # Validate input documents before copying; preserve all published bytes.
    source.entries()
    destination.mkdir(parents=True)
    for relative in snapshot["files"]:
        target = destination / relative
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(source.path(relative), target)
    ExperienceCorpus(destination).verify(snapshot)
    return snapshot


def freeze_plan(run_dir, task, output, *, refine_camera=None):
    run_dir, output = Path(run_dir), Path(output)
    unified_root = next(
        (p for p in (run_dir, *run_dir.parents) if (p / "manifest.json").exists()), None
    )
    if unified_root is not None:
        from openrsi.analysis.experiments import events

        episode_ids = json.loads((unified_root / "manifest.json").read_text())["episodes"]
        if run_dir == unified_root:
            if len(episode_ids) != 1:
                raise ValueError("Select an episode directory to freeze a multi-attempt run")
            run_dir = unified_root / "episodes" / episode_ids[0]
        records = events(unified_root, episode_id=run_dir.name, category="runtime", resolve=True)
        units = [r["data"]["unit"] for r in records if r["event"] == "memory.appended"]
        definitions = [
            r["data"]["capabilities"] for r in records if r["event"] == "capabilities.registered"
        ]
        if not definitions:
            raise ValueError("No saved capabilities for this episode")
        capabilities = tuple(Capability(**entry) for entry in definitions[-1])
    else:
        units = json.loads((run_dir / "memory.json").read_text())
        capabilities = tuple(
            Capability(**entry) for entry in json.loads((run_dir / "capabilities.json").read_text())
        )
    trace = []
    allowed = {"segment", "back_project", "move_to", "set_gripper", "pi0_pick"}
    for index, unit in enumerate(units):
        events = {e["kind"]: e["content"]["data"] for e in unit["events"]}
        call, feedback = events.get("proposal"), events.get("feedback")
        if call is None or feedback is None:
            raise ValueError("Expected capability interaction records")
        if call["name"] not in allowed:
            if unit["execution"]["executed_steps"]:
                raise ValueError("Cannot omit an unsupported physical action from a frozen plan")
            continue
        data = feedback["data"]
        if feedback["status"] != "completed":
            # A successful benchmark can stop the final VLA chunk before its
            # requested horizon. Preserve that command; never accept cancellation,
            # an intermediate interruption, or a planner's own success claim.
            verdict_path = run_dir / "result.json"
            verdict = json.loads(verdict_path.read_text()) if verdict_path.is_file() else {}
            if verdict.get("schema_version"):
                verdict = {
                    "benchmark": verdict["task"],
                    "agent": {"status": verdict["execution"]["reason"]},
                }
            terminal_success = (
                index == len(units) - 1
                and feedback["status"] == "interrupted"
                and data.get("stop_reason") == "environment_terminal"
                and verdict.get("benchmark", {}).get("success") is True
                and verdict.get("agent", {}).get("status") == "environment_terminal"
            )
            if not terminal_success:
                raise ValueError("Cannot freeze an interrupted or failed tool call")
        trace.append(
            {
                "action": call["name"],
                "arguments": call["arguments"],
                "result": data.get("feedback", data),
            }
        )
    plan = generate_plan(trace, task, capabilities=capabilities, refine_camera=refine_camera)
    with output.open("x") as stream:
        json.dump(plan, stream, indent=2, allow_nan=False)
    return plan
