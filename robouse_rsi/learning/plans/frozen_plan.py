"""Compile a frozen plan from recorded actions and authoritative outcomes."""

import json
from pathlib import Path

from robouse_rsi.core.decisions import Capability
from robouse_rsi.core.recording import execution_status
from robouse_rsi.learning.plans.grounded_plan import ACTIONS, generate_plan


def _successful_episode_reason(run_dir):
    path = run_dir / "result.json"
    if not path.is_file():
        raise ValueError("Cannot freeze an episode without a recorded result")
    result = json.loads(path.read_text())
    if result.get("schema_version"):
        task = result["task"]
        execution = result["execution"]
        reason = execution["reason"]
        status = execution["status"]
    else:
        task = result.get("benchmark") or {}
        reason = (result.get("agent") or {}).get("status")
        status = execution_status(reason or "completed")
    if (
        status not in {"completed", "budget_exhausted"}
        or task.get("success") is not True
        or task.get("terminal") is False
        or task.get("status") in {"running", "not_started"}
    ):
        raise ValueError("Cannot freeze an episode without a final benchmark success")
    return reason


def _load_episode_records(run_dir):
    """Resolve the selected episode and read unified or legacy interaction records."""
    unified_root = next(
        (p for p in (run_dir, *run_dir.parents) if (p / "manifest.json").exists()), None
    )
    if unified_root is not None:
        from robouse_rsi.evaluation.records.experiments import events

        episode_ids = json.loads((unified_root / "manifest.json").read_text())["episodes"]
        if run_dir == unified_root:
            if len(episode_ids) != 1:
                raise ValueError("Select an episode directory to freeze a multi-attempt run")
            run_dir = unified_root / "episodes" / episode_ids[0]
        elif run_dir.parent != unified_root / "episodes" or run_dir.name not in episode_ids:
            raise ValueError("Select an episode directory listed in the experiment manifest")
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
    return run_dir, units, capabilities


def freeze_plan(run_dir, task, output, *, refine_camera=None):
    run_dir, output = Path(run_dir).resolve(), Path(output)
    run_dir, units, capabilities = _load_episode_records(run_dir)
    reason = _successful_episode_reason(run_dir)
    trace = []
    allowed = ACTIONS | {"segment", "back_project"}
    for index, unit in enumerate(units):
        payloads = {e["kind"]: e["content"]["data"] for e in unit["events"]}
        call, feedback = payloads.get("proposal"), payloads.get("feedback")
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
            terminal_success = (
                index == len(units) - 1
                and feedback["status"] == "interrupted"
                and data.get("stop_reason") == "environment_terminal"
                and reason == "environment_terminal"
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
